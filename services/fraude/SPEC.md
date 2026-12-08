# SPEC: servicio `fraude` (P4 Franco), puerto 8003, paquete `fraude`

**MVP 3 (inciso VII):** detección de fraude **en tiempo real durante la solicitud**, comparando los **patrones biométricos del documento** con una **base de identidades robadas**.
Restricción regulatoria: **la biometría nunca sale del país** (ADR-009). Por eso el motor es **local**: no se usa ningún servicio cloud extranjero, las plantillas se guardan **cifradas con AES-256-GCM** y **nunca** viajan en eventos ni en respuestas.

## 1. Base local de identidades robadas
Al iniciar, carga `contracts/datos-prueba/identidades_robadas.json` en SQLite (tabla `identidades_robadas`: documento_numero, fuente, reportado_en, `plantilla_cifrada`). Debe ser idempotente.

## 2. `POST /v1/verificaciones` (síncrono, lo llama solicitudes; objetivo menor a 1 s)
Entrada: esquema `fraude.verificacion.solicitud`. Pasos:
1. Obtener la plantilla biométrica del solicitante: en modo fake, `perfil_externo(doc)["externo"]["identidad"]["plantilla_biometrica"]`; en modo http, `POST {SIMULADOR_URL}/v1/identidad/biometria`.
2. Calcular la **similitud coseno** contra **todas** las plantillas robadas (descifradas en memoria). `similitud_maxima` se redondea a 4 decimales.
3. Reglas:
   | Regla | Condición | Efecto |
   |---|---|---|
   | `DOCUMENTO_REPORTADO_ROBADO` | el documento está en la base | FRAUDE, riesgo 1,0 |
   | `BIOMETRIA_COINCIDE_IDENTIDAD_ROBADA` | similitud ≥ **0,92** | FRAUDE, riesgo 1,0 |
   | `BIOMETRIA_SIMILAR_IDENTIDAD_ROBADA` | 0,85 ≤ similitud < 0,92 | SOSPECHOSO, riesgo ≥ 0,7 |
   | `VELOCIDAD_SOLICITUDES` | ≥ 20 verificaciones del **mismo documento** en los últimos 10 min (bots) | SOSPECHOSO, riesgo ≥ 0,6 |
   | `RED_DE_FRAUDE` | el mismo `telefono` o `dispositivo_id` aparece con ≥ 3 **documentos distintos** en 24 h (versión simple; el grafo completo es la tarea A1) | SOSPECHOSO, riesgo ≥ 0,65 |
   | `DOCUMENTO_ILEGIBLE` | viene una imagen y el OCR no encuentra un número | SOSPECHOSO, riesgo ≥ 0,5 |
   - `puntaje_riesgo` = 1,0 si es FRAUDE; si no, el máximo entre `max(0, similitud_maxima) * 0.5` (redondeado a 4 decimales) y los mínimos de las reglas activadas.
   - `resultado` = FRAUDE > SOSPECHOSO > LIMPIO.
   - Los valores esperados por persona están en `resultados_esperados.json` → `fraude` (DIEGO: FRAUDE, HUGO: SOSPECHOSO con 0,88, el resto LIMPIO).
4. Guardar la verificación (sin plantilla) y publicar `FraudeEvaluado`. Responder con el esquema `fraude.verificacion.respuesta`.

## 3. Otros endpoints
| Ruta | Descripción |
|---|---|
| `GET /v1/verificaciones/{id}` | detalle |
| `GET /v1/identidades-robadas/resumen` | `{"total", "por_fuente"}` (**nunca** devuelve plantillas) |
| `POST /v1/identidades-robadas` | `{"documento_numero", "fuente", "plantilla_biometrica"}` → la guarda cifrada (201) |
| `GET /v1/estadisticas` | conteo por resultado y por regla, y latencia p95 (evidencia) |
| `GET /salud` | — |

## Pruebas obligatorias
- [ ] Unit: `similitud_coseno` (vectores iguales → 1, ortogonales → 0); la tabla de reglas con similitudes 0,95, 0,88, 0,5 y un documento robado.
- [ ] Unit: 3 documentos distintos con el mismo teléfono → `RED_DE_FRAUDE` (SOSPECHOSO); el mismo documento repetido 5 veces **no** activa nada (las pruebas E2E repiten personas).
- [ ] Unit: el texto guardado de la plantilla está cifrado (`v1:` y no contiene números en claro) y se descifra igual.
- [ ] Integración: las 8 personas coinciden con `resultados_esperados.json` (resultado, similitud ±0,001 y reglas).
- [ ] Integración: la respuesta y el evento **no** contienen `plantilla` (buscar la cadena en el JSON).
- [ ] Contrato: la respuesta pasa `validar("fraude.verificacion.respuesta", ...)` y el evento pasa `validar_evento`.
