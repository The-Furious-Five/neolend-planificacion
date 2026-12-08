from ayudas import desembolsar, enviar, evento
from neolend_common.contratos import validar


def test_metricas_cumplen_el_contrato_vacias_y_con_mora(cliente):
    validar("inversionistas.metricas.respuesta", cliente.get("/v1/metricas").json())
    cid = desembolsar(cliente)
    enviar(cliente, evento("CuotaVencida", cid, dias_mora=95, tramo_mora="90+"))
    validar("inversionistas.metricas.respuesta", cliente.get("/v1/metricas").json())
    validar("inversionistas.metricas.respuesta", cliente.get("/v1/fondos/FON-01/metricas").json())
