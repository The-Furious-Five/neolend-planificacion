# Estado de Jhon (P1)

> Solo Jhon (o su agente) edita este archivo. Actualízalo en cada checkpoint.
> **Paquete P1 desarrollado por Franco** (intercambio acordado con Jhon), en la rama `feature/franco-p1`.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)** dominio: agregado `Solicitud`, `decidir()` POL-2026-12, `tasa_para()`, cadena de hashes
- [x] T2 **(OBLIGATORIA)** `db.py` + `event_store.py` (append-only con triggers, concurrencia optimista, cadena de hashes) + `outbox.py`
- [x] T3 **(OBLIGATORIA)** adaptadores OCR/fraude/scoring (fake/http), `saga.py`, `POST/GET /v1/solicitudes`, outbox → bus
- [ ] T4 **(OBLIGATORIA)**
- [ ] T5
- [ ] T6 **(OBLIGATORIA para capturas)**
- [ ] T7

## Nivel avanzado
- [x] A1 snapshots cada 5 eventos (tabla `snapshots`, `cargar()` parte del último; probado con 12 eventos)
- [ ] A2
- [ ] A3
- [ ] A4
- [ ] A5
- [ ] A6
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
