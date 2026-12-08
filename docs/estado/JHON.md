# Estado de Jhon (P1)

> Solo Jhon (o su agente) edita este archivo. Actualízalo en cada checkpoint.
> **Paquete P1 desarrollado por Franco** (intercambio acordado con Jhon), en la rama `feature/franco-p1`.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)** dominio: agregado `Solicitud`, `decidir()` POL-2026-12, `tasa_para()`, cadena de hashes
- [x] T2 **(OBLIGATORIA)** `db.py` + `event_store.py` (append-only con triggers, concurrencia optimista, cadena de hashes) + `outbox.py`
- [x] T3 **(OBLIGATORIA)** adaptadores OCR/fraude/scoring (fake/http), `saga.py`, `POST/GET /v1/solicitudes`, outbox → bus
- [x] T4 **(OBLIGATORIA)** revisión manual: cola por prioridad, paquete de evidencia con SHAP, asignar y decidir (MANUAL + `CreditoAprobado`)
- [x] T5 `POST /v1/admin/proyecciones/reconstruir`, `GET /v1/eventos-store/verificar`, `GET /v1/solicitudes/{id}/eventos`, consumidor idempotente
- [x] T6 **(OBLIGATORIA para capturas)** `/app` (cronómetro, pasos en vivo por SSE, documento de prueba), `/analista` (barras SHAP, fuentes, fraude, documento) y `/pos`
- [ ] T7

## Nivel avanzado
- [x] A1 snapshots cada 5 eventos (tabla `snapshots`, `cargar()` parte del último; probado con 12 eventos)
- [ ] A2
- [ ] A3
- [ ] A4
- [ ] A5
- [x] A6 analistas round-robin (`ana.risk`, `beto.risk`, `caro.risk`), SLA 4 h (`vence_sla_en`), prioridad = monto × (1 − puntaje/850), `GET /v1/revisiones/metricas`
- [ ] A7

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: __:__)
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): `solicitudes 68 passed`
- CP2 (20:25):
- CP3 (20:45):

## Bloqueos o diferencias con la SPEC o los diagramas
- (ninguno)
