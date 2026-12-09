"""T2 (+A1): event store append-only con SQLite real (temporal), concurrencia optimista, cadena de hashes,
outbox en la misma transacción y snapshots."""
import sqlite3

import pytest

from fabricas import SOL_ID, T0, doce_eventos, eventos_hasta_evaluacion, numerar
from neolend_common.bus import BusEnMemoria
from neolend_common.eventos import ejemplo
from solicitudes import dominio as d
from solicitudes.db import inicializar
from solicitudes.event_store import ConflictoConcurrencia, EventStore
from solicitudes.outbox import PublicadorOutbox, encolar

META = {"correlacion_id": SOL_ID, "causacion_id": None, "usuario": "pruebas", "region": "region-a"}


@pytest.fixture
def db(tmp_path):
    base = inicializar(str(tmp_path / "es.db"))
    yield base
    base.cerrar()


@pytest.fixture
def store(db):
    return EventStore(db)


def _guardar(store, eventos, version_esperada=0):
    estado = d.reconstruir(eventos) if eventos[0].version == 1 else None  # un fragmento suelto no es reconstruible
    with store.db.transaccion() as con:
        store.agregar_eventos(con, SOL_ID, version_esperada, eventos, META, estado_resultante=estado)
    return estado


def test_esquema_es_idempotente(tmp_path):
    ruta = str(tmp_path / "x.db")
    inicializar(ruta).cerrar()
    inicializar(ruta).cerrar()  # no falla la segunda vez


def test_update_y_delete_de_eventos_fallan(db, store):
    _guardar(store, numerar(eventos_hasta_evaluacion("ANA")))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.con.execute("UPDATE eventos SET tipo = 'X' WHERE version = 1")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.con.execute("DELETE FROM eventos")
    assert store.contar_eventos() == 4


def test_cargar_reconstruye_el_estado(store):
    eventos = numerar(eventos_hasta_evaluacion("ANA"))
    esperado = _guardar(store, eventos)
    assert store.cargar(SOL_ID) == esperado
    assert store.cargar("SOL-ffffffffffff") is None


def test_conflicto_de_version(store):
    eventos = numerar(eventos_hasta_evaluacion("ANA"))
    _guardar(store, eventos[:2])
    with pytest.raises(ConflictoConcurrencia):
        _guardar(store, eventos[1:2], version_esperada=1)  # otro proceso ya escribió la versión 2
    with pytest.raises(ConflictoConcurrencia):
        _guardar(store, eventos[2:3], version_esperada=0)
    assert [e["version"] for e in store.eventos_de(SOL_ID)] == [1, 2]


def test_conflicto_hace_rollback_de_toda_la_unidad_de_trabajo(store, db):
    eventos = numerar(eventos_hasta_evaluacion("ANA"))
    _guardar(store, eventos[:2])
    with pytest.raises(ConflictoConcurrencia):
        with db.transaccion() as con:
            encolar(con, [ejemplo("SolicitudRecibida")])
            store.agregar_eventos(con, SOL_ID, 0, eventos[:1], META)
    assert db.consultar_uno("SELECT COUNT(*) FROM outbox")[0] == 0


def test_cadena_de_hashes_valida_y_enlazada(store):
    _guardar(store, numerar(eventos_hasta_evaluacion("ANA")))
    filas = store.eventos_de(SOL_ID)
    assert filas[0]["hash_anterior"] == "0" * 64
    assert all(filas[i]["hash_anterior"] == filas[i - 1]["hash"] for i in range(1, len(filas)))
    assert store.verificar() == {"valida": True, "eventos": 4, "agregados": 1, "errores": []}


def test_la_cadena_detecta_alteraciones(store, db):
    _guardar(store, numerar(eventos_hasta_evaluacion("ANA")))
    db.con.execute("DROP TRIGGER eventos_sin_update")  # un atacante con acceso directo a la base
    db.con.execute("UPDATE eventos SET datos = replace(datos, '792', '850') WHERE version = 4")
    resultado = store.verificar()
    assert resultado["valida"] is False
    assert resultado["errores"][0]["agregado_id"] == SOL_ID and resultado["errores"][0]["version"] == 4


def test_outbox_publica_en_orden_y_una_sola_vez(db):
    bus = BusEnMemoria()
    sobres = [ejemplo("SolicitudRecibida"), ejemplo("DecisionCreditoTomada"), ejemplo("CreditoAprobado")]
    with db.transaccion() as con:
        encolar(con, sobres)
    publicador = PublicadorOutbox(db, bus)
    assert publicador.publicar_pendientes() == 3
    assert publicador.publicar_pendientes() == 0
    assert [e["tipo"] for e in bus.eventos] == ["SolicitudRecibida", "DecisionCreditoTomada", "CreditoAprobado"]
    assert publicador.estado() == {"total": 3, "publicados": 3, "pendientes": 0}


def test_outbox_reintenta_si_el_bus_falla_sin_perder_el_orden(db):
    class BusCaido(BusEnMemoria):
        caido = True

        def publicar(self, evento):
            return False if self.caido else super().publicar(evento)

    bus = BusCaido()
    with db.transaccion() as con:
        encolar(con, [ejemplo("SolicitudRecibida"), ejemplo("CreditoAprobado")])
    publicador = PublicadorOutbox(db, bus)
    assert publicador.publicar_pendientes() == 0
    assert db.consultar_uno("SELECT intentos FROM outbox ORDER BY id LIMIT 1")[0] == 1
    bus.caido = False
    assert publicador.publicar_pendientes() == 2
    assert [e["tipo"] for e in bus.eventos] == ["SolicitudRecibida", "CreditoAprobado"]


def test_outbox_rechaza_sobres_que_no_cumplen_el_contrato(db):
    from neolend_common.contratos import ContratoInvalido
    malo = ejemplo("CreditoAprobado")
    malo["datos"]["tasa_mensual"] = 0.5
    with pytest.raises(ContratoInvalido):
        with db.transaccion() as con:
            encolar(con, [malo])


# --- A1: snapshots ------------------------------------------------------------------------------
@pytest.mark.parametrize("n", range(1, 13))
def test_cargar_con_y_sin_snapshot_da_el_mismo_estado(store, n):
    eventos = doce_eventos()[:n]
    estado = d.reconstruir(eventos)
    version = 0
    for evento in eventos:  # uno por uno, como ocurre en producción
        parcial = d.reconstruir(eventos[:evento.version])
        with store.db.transaccion() as con:
            store.agregar_eventos(con, SOL_ID, version, [evento], META, estado_resultante=parcial)
        version = evento.version
    assert store.cargar(SOL_ID, usar_snapshot=True) == estado
    assert store.cargar(SOL_ID, usar_snapshot=False) == estado


def test_snapshot_cada_cinco_eventos_incluso_en_lotes(store, db):
    eventos = doce_eventos()
    _guardar(store, eventos[:4])
    parcial = d.reconstruir(eventos[:7])
    with db.transaccion() as con:  # el lote 5..7 cruza el múltiplo 5
        store.agregar_eventos(con, SOL_ID, 4, eventos[4:7], META, estado_resultante=parcial)
    for i in range(7, 12):
        with db.transaccion() as con:
            store.agregar_eventos(con, SOL_ID, i, eventos[i:i + 1], META, estado_resultante=d.reconstruir(eventos[:i + 1]))
    versiones = [f[0] for f in db.consultar("SELECT version FROM snapshots ORDER BY version")]
    assert versiones == [7, 10]
    assert store.cargar(SOL_ID) == d.reconstruir(eventos)


def test_snapshot_de_otro_esquema_se_ignora(store, db):
    eventos = doce_eventos()[:6]
    _guardar(store, eventos)
    db.con.execute("UPDATE snapshots SET esquema = 999, estado = '{}'")
    assert store.cargar(SOL_ID) == d.reconstruir(eventos)
