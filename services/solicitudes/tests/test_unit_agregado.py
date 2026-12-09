"""T1: agregado Solicitud (aplicar / reconstruir / TransicionInvalida), cadena de hashes y reglas A6."""
import pytest

from fabricas import T0, aprobada_automatica, doce_eventos, eventos_hasta_evaluacion, numerar
from solicitudes import dominio as d


def test_reconstruir_cinco_eventos_da_aprobada_version_5():
    estado = d.reconstruir(numerar(eventos_hasta_evaluacion("ANA") + [aprobada_automatica()]))
    assert estado.estado == "APROBADA"
    assert estado.version == 5
    assert estado.decision == "APROBADA" and estado.tipo_decision == "AUTOMATICA"
    assert estado.cuota_mensual == 53.56 and estado.credito_id == "CRE-0a1b2c3d4e5f"
    assert estado.documento_numero == "10000001"
    assert estado.segundos_hasta_decision == 1.5


def test_reconstruir_no_depende_del_orden_de_entrada():
    eventos = numerar(eventos_hasta_evaluacion("ANA") + [aprobada_automatica()])
    assert d.reconstruir(list(reversed(eventos))) == d.reconstruir(eventos)


def test_aprobar_manual_algo_que_no_esta_en_revision_es_invalido():
    estado = d.reconstruir(numerar(eventos_hasta_evaluacion("ANA")))
    with pytest.raises(d.TransicionInvalida):
        d.preparar_eventos(estado, [(d.SOLICITUD_APROBADA, {"tipo": d.MANUAL, "motivos": [d.DECISION_ANALISTA]})], T0)


def test_decidir_una_solicitud_rechazada_es_invalido():
    rechazo = (d.SOLICITUD_RECHAZADA, {"tipo": d.AUTOMATICA, "motivos": [d.PUNTAJE_INSUFICIENTE]})
    estado = d.reconstruir(numerar(eventos_hasta_evaluacion("BRUNO") + [rechazo]))
    assert estado.estado == "RECHAZADA"
    for evento in (aprobada_automatica(), rechazo, (d.REVISION_ASIGNADA, {"analista_id": "ana.risk"})):
        with pytest.raises(d.TransicionInvalida):
            d.preparar_eventos(estado, [evento], T0)


def test_no_se_puede_recibir_dos_veces():
    estado = d.reconstruir(numerar(eventos_hasta_evaluacion("ANA")[:1]))
    with pytest.raises(d.TransicionInvalida):
        d.preparar_eventos(estado, [eventos_hasta_evaluacion("ANA")[0]], T0)


def test_evento_desconocido_es_invalido():
    with pytest.raises(d.TransicionInvalida):
        d.aplicar(d.Solicitud(), d.EventoDominio("Inventado", {}, 1, T0))


def test_preparar_eventos_numera_y_no_muta_el_estado_original():
    estado = d.reconstruir(numerar(eventos_hasta_evaluacion("ANA")))
    eventos, nuevo = d.preparar_eventos(estado, [aprobada_automatica()], T0)
    assert [e.version for e in eventos] == [5]
    assert estado.estado == "EN_EVALUACION" and nuevo.estado == "APROBADA"


def test_flujo_de_revision_manual_y_desembolso():
    estado = d.reconstruir(doce_eventos())
    assert estado.version == 12
    assert estado.estado == "DESEMBOLSADA"
    assert estado.tipo_decision == "MANUAL" and estado.motivos == ["DECISION_ANALISTA"]
    assert estado.revision["estado"] == "RESUELTA" and estado.revision["analista_id"] == "ana.risk"
    assert estado.segundos_hasta_decision == 2.0  # el SLA mide la decisión automática, no la manual


def test_fraude_no_disponible_se_guarda_como_none():
    pares = eventos_hasta_evaluacion("ANA")[:2] + [(d.VERIFICACION_FRAUDE_REGISTRADA, {"resultado": None})]
    estado = d.reconstruir(numerar(pares))
    assert estado.fraude_registrado and estado.fraude is None


def test_estado_roundtrip_dict():
    estado = d.reconstruir(doce_eventos())
    assert d.Solicitud.desde_dict(estado.a_dict()) == estado


# --- Cadena de hashes ----------------------------------------------------------------------------
def _encadenar(eventos):
    filas, anterior = [], d.HASH_INICIAL
    for e in eventos:
        h = d.calcular_hash(anterior, e.tipo, e.datos, e.version)
        filas.append({"tipo": e.tipo, "datos": e.datos, "version": e.version, "hash_anterior": anterior, "hash": h})
        anterior = h
    return filas


def test_hash_es_determinista_y_cambia_si_se_altera_el_evento():
    datos = {"monto_usd": 300.0, "plazo_meses": 6}
    h = d.calcular_hash(d.HASH_INICIAL, "SolicitudRecibida", datos, 1)
    assert len(h) == 64 and h == d.calcular_hash(d.HASH_INICIAL, "SolicitudRecibida", dict(reversed(list(datos.items()))), 1)
    assert h != d.calcular_hash(d.HASH_INICIAL, "SolicitudRecibida", {**datos, "monto_usd": 3000.0}, 1)
    assert h != d.calcular_hash(d.HASH_INICIAL, "SolicitudRecibida", datos, 2)
    assert h != d.calcular_hash("1" * 64, "SolicitudRecibida", datos, 1)


def test_cadena_valida_y_alteracion_detectada():
    filas = _encadenar(doce_eventos())
    assert d.errores_cadena(filas) == []
    filas[3]["datos"] = {**filas[3]["datos"], "puntaje": 850}
    errores = d.errores_cadena(filas)
    assert errores and errores[0]["version"] == 4


# --- Revisión manual (A6) y métricas --------------------------------------------------------------
def test_prioridad_revision():
    assert d.prioridad_revision(1500, 816) == 60.0
    assert d.prioridad_revision(450, 586) == 139.76
    assert d.prioridad_revision(1000, None) == 1000.0
    assert d.prioridad_revision(450, 586) > d.prioridad_revision(1500, 816)  # más riesgo pesa más que el monto


def test_round_robin_rota():
    analistas = ["ana.risk", "beto.risk", "caro.risk"]
    assert [d.analista_round_robin(analistas, i) for i in range(5)] == ["ana.risk", "beto.risk", "caro.risk", "ana.risk", "beto.risk"]


def test_vence_sla_cuatro_horas():
    assert d.vence_sla(T0, 4) == "2026-12-09T03:30:00.000Z"


def test_percentil_95():
    assert d.percentil([], 95) is None
    assert d.percentil(list(range(1, 101)), 95) == 95
    assert d.percentil([3.0], 95) == 3.0
