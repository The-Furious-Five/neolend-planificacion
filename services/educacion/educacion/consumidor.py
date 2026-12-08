"""POST /v1/eventos/entrantes: el bus entrega ScoreCalculado (suscripciones.json). Idempotente por evento_id.
A7: guarda los 3 factores de mayor riesgo por documento (solo el ScoreCalculado más reciente)."""
import json

from fastapi import APIRouter, Request

from neolend_common.contratos import ContratoInvalido
from neolend_common.eventos import validar_evento
from neolend_common.tiempo import ahora_iso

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
        # upsert solo si este score es igual o más nuevo que el guardado (el bus puede reentregar en otro orden tras un fallo)
        con.execute("""INSERT INTO factores_riesgo (documento_numero, evaluacion_id, factores, calculado_en) VALUES (?,?,?,?)
                       ON CONFLICT(documento_numero) DO UPDATE SET evaluacion_id=excluded.evaluacion_id, factores=excluded.factores,
                       calculado_en=excluded.calculado_en WHERE excluded.calculado_en >= factores_riesgo.calculado_en""",
                    (x["documento_numero"], x["evaluacion_id"], json.dumps(factores), x["calculado_en"]))
    return {"estado": "PROCESADO", "factores_riesgo": [f["variable"] for f in factores]}
