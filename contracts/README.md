# Contratos (CONGELADOS)

Estos archivos son la **fuente de verdad** entre servicios. Nadie los modifica durante el hackathon (ver `AGENTS.md` §2).
La validación automática está en `python tools/check_contracts.py` y en `neolend_common.eventos.validar_evento`.

## 1. Sobre de evento (`eventos/sobre.schema.json`)
```json
{
  "evento_id": "uuid4",
  "tipo": "SolicitudRecibida",
  "version": 1,
  "fuente": "solicitudes",
  "ocurrido_en": "2026-12-08T23:30:00.000Z",
  "correlacion_id": "SOL-0a1b2c3d4e5f",
  "agregado_id": "SOL-0a1b2c3d4e5f",
  "region": "region-a",
  "datos": { "...": "según eventos/<tipo>.schema.json" }
}
```
`correlacion_id` = `solicitud_id` siempre que exista (si no, `credito_id`; si tampoco, `documento_numero`). Así auditoría reconstruye la traza completa.

## 2. Catálogo de eventos
| Evento | Productor | Consumidores (suscripciones) | Para qué |
|---|---|---|---|
| `SolicitudRecibida` | solicitudes | auditoria | Inicio de la traza, segmento demográfico (sesgo) |
| `FraudeEvaluado` | fraude | auditoria | Resultado antifraude (sin biometría) |
| `ScoreCalculado` | scoring | auditoria | **Variables de entrada, pesos, SHAP, versión del modelo y firma Ed25519** |
| `DecisionCreditoTomada` | solicitudes | auditoria | Decisión y motivos (automática o manual) |
| `CreditoAprobado` | solicitudes | desembolsos, inversionistas, auditoria | Dispara el desembolso; alimenta la cartera |
| `DesembolsoRealizado` | desembolsos | cobranza, inversionistas, solicitudes, auditoria | Cobranza genera el cronograma |
| `DesembolsoFallido` | desembolsos | inversionistas, solicitudes, auditoria | Estado del crédito |
| `CronogramaGenerado` | cobranza | inversionistas, auditoria | Flujos de caja (TIR, flujo proyectado) |
| `PagoRegistrado` | cobranza | inversionistas, auditoria | Flujos reales |
| `CuotaVencida` | cobranza | inversionistas, auditoria | Mora por segmento |
| `RecordatorioEnviado` | cobranza | auditoria | Evidencia de cobranza |
| `AcuerdoPagoCreado` | cobranza | inversionistas, auditoria | — |
| `CreditoReestructurado` | cobranza | inversionistas, auditoria | — |
| `ReporteBuroGenerado` | cobranza | auditoria | Reporte a burós |
| `CursoCompletado` | educacion | scoring, cobranza, solicitudes, auditoria | Mejora el score (variable `cursos_educacion`) y bonifica la tasa |
| `BonificacionTasaAplicada` | cobranza | auditoria | — |
| `ModeloActivado` | scoring | auditoria | Trazabilidad de cambios de modelo (blue/green) |

Ejemplos válidos de cada uno: `eventos/ejemplos/<Tipo>.json` (en Python: `neolend_common.eventos.ejemplo("CreditoAprobado")`).

## 3. Entrega de eventos (bus, `plataforma/bus`, puerto 8000)
- Publicar: `POST http://localhost:8000/v1/eventos` con el sobre. Responde `201 {"secuencia": n}` (o `200` si el `evento_id` ya existía) y `400` si no cumple el contrato.
- El bus entrega a `POST <url_suscriptor>/v1/eventos/entrantes`, **en orden** y por suscriptor. Ante 5xx, 404/405/501 (consumidor aún no implementado) o error de red reintenta con espera creciente (máximo 10 s) **para siempre**; ante otros 4xx (400 o 422: contrato) lo manda a la DLQ.
- Consultas: `GET /v1/eventos?desde=0&tipo=X&correlacion_id=Y&limite=100`, `GET /v1/entregas?estado=FALLIDA`, `POST /v1/entregas/reintentar`.
- Suscripciones: `eventos/suscripciones.json`.

## 4. APIs síncronas (contrato estricto)
| Llamada | Esquema de petición | Esquema de respuesta | Documento |
|---|---|---|---|
| solicitudes → scoring `POST /v1/evaluaciones` | `apis/schemas/scoring.evaluacion.solicitud.json` | `apis/schemas/scoring.evaluacion.respuesta.json` | `services/scoring/SPEC.md` |
| solicitudes → fraude `POST /v1/verificaciones` | `apis/schemas/fraude.verificacion.solicitud.json` | `apis/schemas/fraude.verificacion.respuesta.json` | `services/fraude/SPEC.md` |
| app → solicitudes `POST /v1/solicitudes` | `apis/schemas/solicitudes.creacion.solicitud.json` | `apis/schemas/solicitudes.estado.respuesta.json` | `services/solicitudes/SPEC.md` |
| portal → inversionistas `GET /v1/metricas` | — | `apis/schemas/inversionistas.metricas.respuesta.json` | `services/inversionistas/SPEC.md` |
| regulador → auditoria `GET /v1/trazas/{id}` | — | `apis/schemas/auditoria.traza.respuesta.json` | `services/auditoria/SPEC.md` |
| servicios → simulador (APIs externas) | ver `apis/simulador.md` | ver `apis/simulador.md` | `apis/simulador.md` |

Validación en pruebas: `neolend_common.contratos.validar("scoring.evaluacion.respuesta", datos)`.

## 5. Datos de prueba (`datos-prueba/`)
- `personas.json`: 8 personas con datos externos completos (buró, servicios, billetera, e-commerce, biometría).
- `resultados_esperados.json`: fraude, scoring (v1, v2, con y sin un curso) y decisión **exactos** por persona.
- `identidades_robadas.json`: base local de la que parte fraude.
- `documentos/*.svg`: "fotos" de cédulas. El OCR simulado extrae el número de 8 dígitos del archivo.
- `cursos.json` (educación) y `fondos.json` (inversionistas).

| Persona | Doc | Solicitud demo | Fraude | Score v1 | Decisión esperada |
|---|---|---|---|---|---|
| ANA | 10000001 | 300 USD / 6 m / billetera | LIMPIO | 792 A | **APROBADA automática**, 2 %, cuota 53,56 |
| BRUNO | 10000002 | 400 / 12 / billetera | LIMPIO | 344 D | **RECHAZADA** `PUNTAJE_INSUFICIENTE` |
| CARLA | 10000003 | 1500 / 12 / banco | LIMPIO | 816 A | **EN_REVISION** `MONTO_SUPERA_LIMITE_AUTOMATICO` |
| DIEGO | 10000004 | 300 / 6 / billetera | **FRAUDE** | 770 A | **RECHAZADA** `FRAUDE_IDENTIDAD` |
| ELENA | 10000005 | 250 / 6 / corresponsal | LIMPIO | 743 A (sin buró) | **APROBADA automática** (inclusión), cuota 44,63 |
| FABIO | 10000006 | 450 / 9 / billetera | LIMPIO | 586 C | **EN_REVISION** `ZONA_GRIS`; con 1 curso y modelo v2: 624 B |
| GABRIELA | 10000007 | 200 / 3 / billetera | LIMPIO | 643 B, datos degradados (buró caído) | **EN_REVISION** `DATOS_DEGRADADOS` |
| HUGO | 10000008 | 300 / 6 / billetera | **SOSPECHOSO** (0,88) | 790 A | **EN_REVISION** `FRAUDE_SOSPECHOSO` |

## 6. Firma digital y cifrado
`firma/ESPECIFICACION_FIRMA.md` + `firma/vector_prueba.json` (Ed25519 sobre SHA-256 del JSON canónico; AES-256-GCM).
