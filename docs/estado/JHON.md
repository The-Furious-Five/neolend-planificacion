# Estado de Jhon (P1)

> Solo Jhon (o su agente) edita este archivo. Actualízalo en cada checkpoint.
> **Intercambio de paquetes:** **Franco desarrolla P1** (este paquete) y **Jhon desarrolla P4** (el de Franco), por acuerdo entre ambos.
> Por eso este archivo lo actualiza Franco, en la rama `feature/franco-p1`. Detalle: `docs/coordinacion/cambios/1949-FRANCO-intercambio-de-paquetes.md`.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)** dominio: agregado `Solicitud`, `decidir()` POL-2026-12, `tasa_para()`, cadena de hashes
- [x] T2 **(OBLIGATORIA)** `db.py` + `event_store.py` (append-only con triggers, concurrencia optimista, cadena de hashes) + `outbox.py`
- [x] T3 **(OBLIGATORIA)** adaptadores OCR/fraude/scoring (fake/http), `saga.py`, `POST/GET /v1/solicitudes`, outbox → bus
- [x] T4 **(OBLIGATORIA)** revisión manual: cola por prioridad, paquete de evidencia con SHAP, asignar y decidir (MANUAL + `CreditoAprobado`)
- [x] T5 `POST /v1/admin/proyecciones/reconstruir`, `GET /v1/eventos-store/verificar`, `GET /v1/solicitudes/{id}/eventos`, consumidor idempotente
- [x] T6 **(OBLIGATORIA para capturas)** `/app` (cronómetro, pasos en vivo por SSE, documento de prueba), `/analista` (barras SHAP, fuentes, fraude, documento) y `/pos`
  - Rediseño de las interfaces (Franco, 08/12): paleta «Altiplano» (pino, esmeralda y oro) en `estilos.css`. `/app` pasó a un flujo guiado de 4 pasos (simulador de cuota en vivo, documento, contacto y desembolso, revisión con «Editar»), guarda un borrador si se recarga y muestra el desembolso en vivo. `/analista` pone primero el resumen y la decisión (con confirmación en línea), con búsqueda, «Solo las mías», evidencia en pestañas, historial legible del event store y paso automático a la siguiente pendiente. `/pos` va por monto, cuotas con su valor y cliente; recuerda el comercio y lista las ventas del turno. Sin cambios en la API ni en los contratos; recorrido automático en Chrome 44/44.
- [x] T7 modo asíncrono (202 + saga en segundo plano), publicador del outbox (hilo cada 0,5 s + `POST /v1/admin/outbox/publicar`), `GET /v1/metricas`

## Nivel avanzado
- [x] A1 snapshots cada 5 eventos (tabla `snapshots`, `cargar()` parte del último; probado con 12 eventos)
- [x] A2 `Idempotency-Key` (tabla `idempotencia`) + anti-duplicado 409 `SOLICITUD_EN_CURSO`
- [x] A3 SSE `GET /v1/solicitudes/{id}/stream` (`estado` + `progreso`); la app usa `EventSource` (respaldo: consulta cada 1 s)
- [x] A4 saga explícita (tabla `sagas`: paso, intentos, ultimo_error), `POST /v1/admin/sagas/reanudar` y reanudación al arrancar, presupuesto 85 s
- [x] A5 comercios afiliados: `POST /v1/comercios/{id}/solicitudes`, catálogo de 3 en `config.py`, página `/pos`
- [x] A6 analistas round-robin (`ana.risk`, `beto.risk`, `caro.risk`), SLA 4 h (`vence_sla_en`), prioridad = monto × (1 − puntaje/850), `GET /v1/revisiones/metricas`
- [x] A7 `X-Correlacion-Id` propagada a fraude, scoring y OCR; logs JSON por línea

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: __:__)
  - Pre-verificación automática del agente (19:54, `main` + esta rama, Chrome real y headless a 390 px): los 11 puntos dan lo esperado. **No reemplaza la prueba humana**: la hace Franco.
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): `solicitudes 68 passed`
- CP2 (20:25): `solicitudes 192 passed` (adelantado a las 19:54)
- E2E (20:11, rama actualizada con `main` efdb36b, checkout limpio, **todos los servicios reales**, Python 3.12 como el CI): **23/24**. Pasan todas las de MVP 1 (ANA aprobada automáticamente con el scoring real de P2), MVP 2, MVP 3 y MVP 4 salvo una. La única que falla es `test_mvp4_auditoria_independiente_de_punta_a_punta` (P5): su `ScoreCalculado` sintético está firmado con la clave de prueba y ahora el scoring real publica la suya. No es de P1; reportado en `docs/coordinacion/bugs/2009-FRANCO-auditoria.md`.
- CP3 (20:45):

## Bloqueos o diferencias con la SPEC o los diagramas
- **Rama**: el trabajo está en `feature/franco-p1` (decisión de Franco); se integra a `main` cuando él lo indique.
- **Documento ilegible**: el contrato `SolicitudRecibida` exige `documento_numero`, así que en ese caso NO se publica `SolicitudRecibida` (sí `DecisionCreditoTomada` EN_REVISION `FRAUDE_SOSPECHOSO`). El agregado y la revisión sí existen. Aprobar esa revisión → 409 `DOCUMENTO_NO_IDENTIFICADO` (solo se puede rechazar).
- **A5 / contrato**: `CreditoAprobado` no admite `comercio_id` (additionalProperties false). El comercio se identifica por `canal_desembolso = {"tipo": "BANCO", "proveedor": "COMERCIO-<id>", "cuenta": ...}`; `comercio_id` va en `SolicitudRecibida` y en `GET /v1/solicitudes/{id}`.
- **A2 "en curso"** = `RECIBIDA` o `EN_EVALUACION` (decisión de Franco, para no romper E2E que repiten personas). `ANTIDUPLICADO_VENTANA_S=0` lo desactiva (útil para el load test de P5).
- **Aprobar sin evaluación** (`SCORING_NO_DISPONIBLE`): se reintenta scoring al aprobar; si sigue caído → 409 `EVALUACION_NO_DISPONIBLE`.
- **Modelo de lectura**: `rm_revisiones.prioridad` es REAL (fórmula A6) y se agregaron `rm_revisiones.vence_sla_en` y `rm_solicitudes.comercio_id`.
- **Consistencia lectura/bus**: con publicación inmediata, el modelo de lectura se actualiza *después* de publicar el outbox (quien ve `APROBADA` por la API ya encuentra `CreditoAprobado` en el bus; lo exigen las E2E). La proyección es monótona por `version` y se pone al día al arrancar.
- **Lector tolerante**: si fraude/scoring responden fuera de contrato se registra una advertencia y se usa lo esencial (resultado / puntaje, banda y PD); si falta lo esencial → "no disponible" → revisión.
