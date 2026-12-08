# Resumen del kata y trazabilidad requisito → servicio → prueba

Fuente: *KATA ARQUITECTÓNICO – HACKATON FINAL (08/12/2026)*, NeoLend Financial Corp.

## Contexto
Una plataforma FinTech de crédito digital para personas sin historial bancario: evalúa el riesgo con datos alternativos (pagos de luz, agua y telefonía, e-commerce y recargas móviles), otorga créditos en minutos y gestiona la cartera en tiempo real.
Usuarios: más de 2 M de solicitantes el primer año (con crecimiento del 300 % anual), ~1.200 analistas y gestores, ~50 fondos inversionistas, el regulador (Superintendencia) y comercios afiliados.

## Reglas obligatorias del kata
- Arquitectura de **microservicios**; **cada microservicio con su propia base de datos**.
- El **scoring** es un microservicio independiente, con **actualización del modelo sin downtime (blue/green del modelo ML)**.
- Se recomienda **CQRS + Event Sourcing** en el servicio de créditos (lo aplicamos en `solicitudes`).
- Los MVPs **no pueden ser básicos** (complejidad media).
- Documentación: **C4**, **flujo del pipeline de scoring**, **ADRs**, **esquema de Event Sourcing**, **despliegue activo-activo**, **estrategia de circuit breaker del buró**, **carátula** con asistentes, **capturas** como evidencia y **enlaces a GitHub**.

## MVPs y ponderación (acumulativa)
| MVP | Incisos | Nota si se logra | Paquete |
|---|---|---|---|
| 1 | I. Solicitud, II. Scoring con fuentes alternativas, III. Aprobación automática | 60 % | P1 + P2 |
| 2 | IV. Desembolso multicanal, V. Cobranza | 70 % | P3 |
| 3 | VI. Portal de inversionistas, VII. Fraude, VIII. Educación gamificada | 80 % | P4 + P2 |
| 4 | b) Trazabilidad auditada con firma digital para la Superintendencia | 100 % | P5 |

## Trazabilidad de requisitos
| Id | Requisito | Servicio | Cómo se cumple en el MVP | Prueba E2E |
|---|---|---|---|---|
| RF-I | Solicitud desde la app en menos de 3 min, solo subiendo el documento | solicitudes | App web móvil `/app`: sube la imagen del documento; OCR en el simulador; todo lo demás es automático | `test_mvp1.py::test_ana_aprobada_automaticamente` |
| RF-II | Score en tiempo real con buró, servicios públicos, billeteras y e-commerce, explicable con SHAP | scoring | 4 adaptadores en paralelo, regresión logística, SHAP exacto para modelos lineales | `test_mvp1.py::test_shap_visible_para_analista` |
| RF-III | Hasta USD 500 sin humanos en menos de 90 s; más se escala con la evidencia precargada | solicitudes | Política `POL-2026-12` + cola de revisión con el paquete de evidencia | `test_mvp1.py::test_carla_escalada_con_evidencia` |
| RF-IV | Desembolso a billeteras, bancos y corresponsales | desembolsos | 3 rieles + respaldo + idempotencia | `test_mvp2.py` |
| RF-V | Cobranza: recordatorios, acuerdos, reestructuras, reporte al buró | cobranza | Motor de recordatorios por días de mora + endpoints | `test_mvp2.py` |
| RF-VI | Portal de inversionistas en tiempo real: TIR, mora por segmento, flujo proyectado, exposición | inversionistas | Proyección por eventos + SSE + `/portal` | `test_mvp3.py` |
| RF-VII | Fraude en tiempo real: biometría del documento vs. identidades robadas | fraude | Similitud coseno contra una base local cifrada + reglas | `test_mvp3.py::test_diego_bloqueado_por_fraude` |
| RF-VIII | Educación gamificada que mejora el score y bonifica la tasa | educacion (+ scoring, cobranza, solicitudes) | Evento `CursoCompletado` | `test_mvp3.py::test_curso_mejora_score_y_tasa` |
| RNF-1 | El 95 % de solicitudes con scoring en menos de 60 s | scoring + solicitudes | Fuentes en paralelo, timeouts, caché, circuit breaker | `tools/load_test.py` (P5) |
| RNF-2 | AES-256, logs inmutables por 10 años, reportes automáticos al regulador | auditoria | AES-256-GCM, cadena de hashes, triggers append-only, reporte firmado | `test_mvp4.py` |
| RNF-3 | Activo-activo en 2 regiones | todos | Diseño en `07_DESPLIEGUE_ACTIVO_ACTIVO.md` + campo `region` en cada evento | documento |
| RNF-4 | IA explicable y no discriminatoria (sesgo mensual) | scoring + auditoria | SHAP + `GET /v1/reportes/sesgo` (regla de los 4/5) | `test_mvp4.py::test_reporte_sesgo` |
| CTX-a | Buró SOAP, 10 consultas/s, 8–15 s de latencia | scoring | Rate limiter + circuit breaker + caché inteligente | `test_mvp1.py::test_circuit_breaker_buro` |
| CTX-b | Trazabilidad completa firmada para la Superintendencia | auditoria | Traza por solicitud: variables, pesos, decisión y firmas Ed25519 | `test_mvp4.py` |
| CTX-c | La biometría nunca sale del país | fraude | Motor biométrico local; la biometría no viaja en eventos | revisión de contrato |
