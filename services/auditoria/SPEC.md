# SPEC: servicio `auditoria` (P5 Juanjo), puerto 8008, paquete `auditoria`

**MVP 4 (20 % de la nota):** trazabilidad auditada de **todas** las decisiones de scoring con **firma digital** para la Superintendencia.
Requisitos cubiertos: logs **inmutables** (auditables 10 años), **AES-256**, **reportes automáticos al regulador**, trazabilidad completa (**variables de entrada, pesos del modelo y decisión final**) con **firmas digitales del sistema**, y auditoría **mensual de sesgo**.

## 1. Libro mayor inmutable (consumidor de **todos** los eventos `*`)
Tabla `registros` (append-only, con triggers que impiden UPDATE y DELETE, como en solicitudes):
```sql
CREATE TABLE IF NOT EXISTS registros (
  secuencia      INTEGER PRIMARY KEY AUTOINCREMENT,
  registro_id    TEXT UNIQUE NOT NULL,       -- AUD-xxxxxxxxxxxx
  evento_id      TEXT UNIQUE NOT NULL,       -- idempotencia
  tipo           TEXT NOT NULL,
  correlacion_id TEXT NOT NULL,              -- solicitud_id
  fuente         TEXT NOT NULL,
  hash_evento    TEXT NOT NULL,              -- sha256_hex(sobre completo)
  hash_anterior  TEXT NOT NULL,              -- hash_registro del anterior ("0"*64 en el primero)
  hash_registro  TEXT NOT NULL,              -- sha256(hash_anterior + hash_evento + str(secuencia) + registrado_en)
  firma_registro TEXT NOT NULL,              -- JSON del bloque de firma de auditoría sobre {"hash_registro": ...}
  payload_cifrado TEXT NOT NULL,             -- CifradorAES.cifrar(sobre, aad=registro_id.encode())
  verificacion_origen TEXT NOT NULL,         -- "FIRMA_SCORING_VALIDA" | "FIRMA_SCORING_INVALIDA" | "NO_APLICA" | "CLAVE_NO_DISPONIBLE"
  registrado_en  TEXT NOT NULL
);
```
- Inserción **serializada** (un `threading.Lock`): leer el último hash, calcular y luego insertar.
- Si el evento es `ScoreCalculado`, verificar `datos.firma` con la clave pública de scoring (`GET {SCORING_URL}/v1/claves-publicas`, cacheada; en pruebas inyectable, por ejemplo con `contracts/firma/vector_prueba.json`, porque el ejemplo `ScoreCalculado` está firmado con esa clave).
- Claves: `Firmador.desde_archivo("data/claves/auditoria_ed25519.key", "auditoria-region-a-1")` y `CifradorAES.desde_archivo("data/claves/auditoria_aes.key")`.

## 2. API
| Ruta | Descripción |
|---|---|
| `GET /v1/trazas/{solicitud_id}` | **Traza completa** (esquema `auditoria.traza.respuesta`): registros en orden (descifrados) con hash, enlace y estado de firma, más `dictamen` = `{variables_entrada, pesos_modelo, intercepto, modelo_version, puntaje, banda, explicacion_shap, decision_final, motivos, tipo_decision, analista_id, firma_scoring_valida}`, `cadena_valida` y `firma_paquete` (firma de auditoría sobre el paquete sin `firma_paquete`). El dictamen usa la **última** `DecisionCreditoTomada` (si un analista decidió, `tipo_decision = MANUAL` y `analista_id`). `decision_final` = `decision` de ese evento. 404 si no hay registros |
| `GET /v1/verificacion/cadena` | Recalcula **toda** la cadena y todas las firmas: `{"valida", "registros", "primer_error": null\|{"secuencia", "motivo"}}` |
| `GET /v1/claves-publicas` | `{"claves": [{"clave_id", "algoritmo": "Ed25519", "clave_publica_b64"}]}` (todas las claves de auditoría, incluidas las rotadas) |
| `GET /v1/reportes/superintendencia?periodo=YYYY-MM[&formato=csv]` | Reporte mensual: totales por decisión y tipo, versiones de modelo usadas, lista de decisiones con `solicitud_id`, puntaje, decisión y `hash_registro`, `raiz_hash` (último hash del período) y `firma` (bloque de firma de auditoría sobre el reporte **sin** el campo `firma`). Con `formato=csv`, en texto CSV con encabezado `solicitud_id,decision,tipo,puntaje,banda,modelo_version,hash_registro` |
| `POST /v1/reportes/superintendencia/enviar {"periodo"}` | Genera el reporte y lo envía a `POST {SIMULADOR_URL}/v1/regulador/reportes` (**reporte automático**). Devuelve el acuse |
| `GET /v1/reportes/sesgo?periodo=YYYY-MM` | **Auditoría de sesgo**: tasa de aprobación por `genero`, `rango_edad` y `zona` (cruza `SolicitudRecibida` con el `DecisionCreditoTomada` final); `impacto_dispar = min_tasa / max_tasa` por atributo; `alerta = impacto_dispar < 0.8` (regla de los 4/5). Firmado |
| `GET /consola-regulador` | HTML: buscar `solicitud_id` → línea de tiempo de la traza, insignias ✔ o ✖ de firma y cadena, tabla de variables y pesos, SHAP y decisión; botón "Verificar cadena completa" |
| `GET /salud` | — |

Programación automática (opcional): al iniciar, con `REPORTE_AUTOMATICO=1`, una tarea que cada día 1 a las 00:05 envía el reporte del mes anterior. En la demo basta el endpoint `/enviar`.

## 3. Demostración de inmutabilidad (evidencia clave del MVP 4)
`tools/demo_manipulacion.py` (lo escribe P5): abre la SQLite de auditoría, **desactiva el trigger**, altera un byte del `payload_cifrado` o del `hash_evento` de un registro, lo vuelve a activar y llama a `GET /v1/verificacion/cadena`, que debe dar `valida: false` con la secuencia exacta. Captura E-4.3.

## Pruebas obligatorias
- [ ] Unit: cadena de 3 registros → verificación válida; alterar el registro 2 → `primer_error.secuencia == 2`.
- [ ] Unit: cifrado y descifrado del payload con AAD; con otra AAD falla.
- [ ] Unit: sesgo con datos sintéticos (F: 8/10, M: 5/10 → impacto 0,625 → alerta).
- [ ] Integración: enviar en orden los ejemplos `SolicitudRecibida`, `FraudeEvaluado`, `ScoreCalculado`, `DecisionCreditoTomada` y `CreditoAprobado` → `GET /v1/trazas/SOL-0a1b2c3d4e5f` trae 5 registros, `dictamen.pesos_modelo` con 11 pesos, `firma_scoring_valida: true`, `cadena_valida: true` y la `firma_paquete` se verifica con la clave pública.
- [ ] Integración: mismo `evento_id` dos veces → 1 solo registro.
- [ ] Integración: `UPDATE registros` falla (append-only).
- [ ] Integración: el reporte de superintendencia del período 2026-12 incluye la decisión y una firma verificable; el CSV tiene encabezado.
- [ ] Contrato: la traza pasa `validar("auditoria.traza.respuesta", ...)`.
