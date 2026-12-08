# API del simulador de servicios externos (`plataforma/simulador`, puerto 8009). YA IMPLEMENTADO.

Representa los sistemas de terceros del país (buró en mainframe, empresas de servicios, billeteras, e-commerce, registro de identidad, rieles de pago, mensajería y regulador).
Los datos salen de `contracts/datos-prueba/personas.json` (o de un perfil sintético determinista para otros documentos), igual que en el modo `fake` de `neolend_common.personas.perfil_externo`.

| Método y ruta | Entrada | Salida | Notas |
|---|---|---|---|
| `POST /v1/buro/consulta` | **XML SOAP** (ver abajo), `Content-Type: text/xml` | XML SOAP | Límite de **10 consultas/s** (si se supera, SOAP Fault `LIMITE_CONSULTAS_EXCEDIDO`, HTTP 500). Latencia según el modo. Persona con `comportamiento=FALLA`: Fault `SERVICIO_NO_DISPONIBLE` |
| `GET /v1/servicios-publicos/{doc}` | — | `{"documento_numero", "meses_historial", "pagos_12m", "pagos_puntuales_12m", "servicios": [..]}` | 20–80 ms |
| `GET /v1/billeteras/{doc}/resumen` | — | `{"documento_numero", "ingreso_mensual_promedio_usd", "recargas_moviles_mes", "transacciones_mes", "antiguedad_meses"}` | 20–80 ms |
| `GET /v1/ecommerce/{doc}/resumen` | — | `{"documento_numero", "compras_12m", "monto_promedio_usd", "devoluciones_ratio", "antiguedad_cuenta_meses"}` | 20–80 ms |
| `POST /v1/identidad/ocr` | `{"imagen_base64"}` | `{"legible", "documento_numero", "nombre_completo", "fecha_nacimiento"}` | Si es ilegible: `legible=false` y los demás campos en null |
| `POST /v1/identidad/biometria` | `{"documento_numero", "imagen_base64"?}` | `{"documento_numero", "plantilla_biometrica": [8 floats], "calidad": 0.97}` | Registro nacional (dentro del país) |
| `POST /v1/rieles/billetera/transferencias` | `{"idempotency_key", "proveedor", "cuenta", "monto_usd"}` | `{"referencia": "BIL-..", "estado": "COMPLETADA"}` | Si la cuenta contiene `FALLA`: 502 `{"error":{"codigo":"RIEL_NO_DISPONIBLE"}}`. Misma `idempotency_key`: misma respuesta |
| `POST /v1/rieles/banco/transferencias` | ídem | `{"referencia": "ACH-..", "estado": "COMPLETADA"}` | ídem |
| `POST /v1/rieles/corresponsal/ordenes-retiro` | ídem | `{"referencia": "COR-..", "codigo_retiro": "6 dígitos", "vence_en": ts}` | Retiro en efectivo |
| `POST /v1/notificaciones/{canal}` | `{"destino", "plantilla", "mensaje"}` (canal: `whatsapp`, `sms`, `email`) | `{"notificacion_id", "estado": "ENVIADO"}` | `GET /v1/notificaciones` lista lo enviado (sirve de evidencia) |
| `POST /v1/buro/reportes` | `{"periodo", "registros": [...]}` | `{"acuse": "BURO-ACK-..", "recibidos": n}` | Reporte de cartera al buró |
| `POST /v1/regulador/reportes` | `{"periodo", "tipo", "contenido", "firma"}` | `{"acuse": "SUP-ACK-..", "recibido_en"}` | Reporte automático a la Superintendencia |
| `POST /v1/control/buro` | `{"modo": "normal"\|"lento"\|"caido", "latencia_min_s"?, "latencia_max_s"?}` | estado | **Para la demo del circuit breaker** |
| `GET /v1/control/estado` | — | modo del buró, contadores | — |
| `GET /salud` | — | `{"servicio": "simulador", "estado": "ok"}` | — |

## Modos de latencia del buró
- Variable `SIM_BURO_MODO`: `rapido` (por defecto; 50–150 ms, para pruebas y E2E), `realista` (8–15 s, como el mainframe real), `caido` (siempre Fault).
- En caliente: `POST /v1/control/buro {"modo": "lento"}` (8–15 s) o `{"modo": "caido"}`.

## SOAP del buró
Petición:
```xml
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:bur="http://buro.example/consulta">
  <soapenv:Body><bur:ConsultarHistorial><bur:documento>10000001</bur:documento></bur:ConsultarHistorial></soapenv:Body>
</soapenv:Envelope>
```
Respuesta correcta:
```xml
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:bur="http://buro.example/consulta">
  <soapenv:Body><bur:ConsultarHistorialResponse>
    <bur:documento>10000001</bur:documento><bur:encontrado>true</bur:encontrado><bur:puntaje>720</bur:puntaje>
    <bur:morasUltimos12Meses>0</bur:morasUltimos12Meses><bur:deudaTotalUsd>350.00</bur:deudaTotalUsd>
  </bur:ConsultarHistorialResponse></soapenv:Body>
</soapenv:Envelope>
```
Si `encontrado=false`, no vienen `puntaje` ni `morasUltimos12Meses` (persona sin historial: ELENA).
Fault (HTTP 500): `<soapenv:Fault><faultcode>soapenv:Server</faultcode><faultstring>SERVICIO_NO_DISPONIBLE</faultstring></soapenv:Fault>`.
