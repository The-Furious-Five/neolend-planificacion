"""POST /v1/eventos/entrantes: el bus entrega ScoreCalculado (suscripciones.json). Idempotente por evento_id.
A7: guarda los 3 factores de mayor riesgo por documento (solo el ScoreCalculado más reciente)."""
import json

from fastapi import APIRouter, Request

from neolend_common.contratos import ContratoInvalido
from neolend_common.eventos import validar_evento
from neolend_common.tiempo import ahora_iso, desde_iso

from . import dominio as d
from .api import error

router = APIRouter()


@router.post("/v1/eventos/entrantes")
def recibir(evento: dict, request: Request):
    st = request.app.state
    try:
        validar_evento(evento)
    except (ContratoInvalido, KeyError) as e:
        return error(400, "EVENTO_INVALIDO", str(e))  # 4xx -> DLQ
    if evento["tipo"] != "ScoreCalculado":
        return {"estado": "IGNORADO"}
    x = evento["datos"]
    with st.lock, st.db as con:
        if con.execute("SELECT 1 FROM eventos_procesados WHERE evento_id=?", (evento["evento_id"],)).fetchone():
            return {"estado": "DUPLICADO"}
        con.execute("INSERT INTO eventos_procesados VALUES (?,?)", (evento["evento_id"], ahora_iso()))
        factores = d.factores_de_riesgo(x["explicacion_shap"])
        # Solo se reemplaza si este score es igual o más nuevo que el guardado (otra región o una reentrega pueden llegar
        # en otro orden). Se compara como fecha y no como texto: la fracción de segundo es opcional en el contrato.
        previo = con.execute("SELECT calculado_en FROM factores_riesgo WHERE documento_numero=?", (x["documento_numero"],)).fetchone()
        if previo and desde_iso(x["calculado_en"]) < desde_iso(previo[0]):
            return {"estado": "PROCESADO", "factores_riesgo": None, "motivo": "hay un ScoreCalculado más reciente"}
        con.execute("INSERT OR REPLACE INTO factores_riesgo (documento_numero, evaluacion_id, factores, calculado_en) VALUES (?,?,?,?)",
                    (x["documento_numero"], x["evaluacion_id"], json.dumps(factores), x["calculado_en"]))
    return {"estado": "PROCESADO", "factores_riesgo": [f["variable"] for f in factores]}
