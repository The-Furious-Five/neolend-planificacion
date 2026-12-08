"""T2: parser y cliente SOAP del buró (formato de contracts/apis/simulador.md)."""
import pytest

from scoring.adaptadores import ErrorBuro, construir_peticion_soap, parsear_respuesta_soap

NS = 'xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:bur="http://buro.example/consulta"'

XML_ANA = f"""<soapenv:Envelope {NS}>
  <soapenv:Body><bur:ConsultarHistorialResponse>
    <bur:documento>10000001</bur:documento><bur:encontrado>true</bur:encontrado><bur:puntaje>720</bur:puntaje>
    <bur:morasUltimos12Meses>0</bur:morasUltimos12Meses><bur:deudaTotalUsd>350.00</bur:deudaTotalUsd>
  </bur:ConsultarHistorialResponse></soapenv:Body>
</soapenv:Envelope>"""

XML_ELENA = f"""<soapenv:Envelope {NS}>
  <soapenv:Body><bur:ConsultarHistorialResponse>
    <bur:documento>10000005</bur:documento><bur:encontrado>false</bur:encontrado><bur:deudaTotalUsd>0.00</bur:deudaTotalUsd>
  </bur:ConsultarHistorialResponse></soapenv:Body>
</soapenv:Envelope>"""

XML_FAULT = f"""<soapenv:Envelope {NS}><soapenv:Body>
  <soapenv:Fault><faultcode>soapenv:Server</faultcode><faultstring>SERVICIO_NO_DISPONIBLE</faultstring></soapenv:Fault>
</soapenv:Body></soapenv:Envelope>"""


def test_parser_ana():
    r = parsear_respuesta_soap(XML_ANA)
    assert {"encontrado": r["encontrado"], "puntaje": r["puntaje"], "moras_12m": r["moras_12m"]} == \
        {"encontrado": True, "puntaje": 720, "moras_12m": 0}
    assert r["deuda_total_usd"] == 350.0


def test_parser_elena_sin_historial():
    r = parsear_respuesta_soap(XML_ELENA)
    assert r["encontrado"] is False and "puntaje" not in r


def test_parser_fault_lanza_error_buro():
    with pytest.raises(ErrorBuro, match="SERVICIO_NO_DISPONIBLE"):
        parsear_respuesta_soap(XML_FAULT)


def test_parser_xml_invalido():
    with pytest.raises(ErrorBuro):
        parsear_respuesta_soap("<no es xml")


def test_peticion_soap_contiene_documento():
    xml = construir_peticion_soap("10000001")
    assert "<bur:ConsultarHistorial>" in xml and "<bur:documento>10000001</bur:documento>" in xml
