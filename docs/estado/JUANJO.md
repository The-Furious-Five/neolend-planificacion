# Estado de Juanjo (P5)

> Solo Juanjo (o su agente) edita este archivo. Actualízalo en cada checkpoint.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)** — libro mayor append-only, cadena de hashes, firma Ed25519 por registro y payload AES-256-GCM con AAD
- [x] T2 **(OBLIGATORIA)** — consumidor `*` idempotente + verificación de la firma de `ScoreCalculado`
- [x] T3 **(OBLIGATORIA)** — `GET /v1/trazas/{id}`, `GET /v1/verificacion/cadena`, `GET /v1/claves-publicas`
- [x] T4 **(OBLIGATORIA)** — reporte de superintendencia JSON/CSV firmado, envío al regulador y reporte de sesgo
- [x] T5 — `/consola-regulador` + `tools/demo_manipulacion.py` (captura E-4.3 generada)
- [x] T6 **(OBLIGATORIA, sesión B)** — `docs/entregable/caratula.md`, `EVIDENCIAS.md`, `PLANTILLA_DOCUMENTO.md` y documento final; pruebas de todos los servicios disponibles en verde
- [x] T7 **(OBLIGATORIA)** — `tools/load_test.py` ejecutado con el sistema completo (n=50: p95 76,31 s, SLA de 60 s no cumplido, evidencia E-5.1 honesta) y `tools/split_repos.sh` listo
- [x] T8 **(OBLIGATORIA)** — documento final ensamblado en `docs/entregable/Documento_NeoLend.md`; exportación a PDF y subida al LMS son acciones humanas (H6/H9)

## Nivel avanzado
- [x] A1 — Merkle por período (`/v1/anclajes`, `/v1/pruebas-inclusion/{registro_id}`) firmado
- [x] A2 — verificador offline `tools/verificar_traza.py` (paquete, cadena, scoring y Merkle)
- [x] A3 — rotación de claves (`POST /v1/admin/claves/rotar`) conservando firmas antiguas
- [x] A4 — retención de 10 años + export WORM diario 0444 con manifiesto firmado
- [x] A5 — sesgo con regla 4/5 + prueba z de dos proporciones (`n`, tasas, z, p_valor, alerta)
- [x] A6 — `tools/caos.py` implementado (requiere MVP 1/2 levantado para el informe real)
- [x] A7 — `tools/demo_activo_activo.py`; validado con dos regiones reales y `--eventos-demo` (5 eventos idénticos en la auditoría de A y de B, ambas cadenas válidas)

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: __:__) — pendiente de revisión humana (H7/H8)
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): `[OK] auditoria 30 passed`
- CP2 (20:25): `RESUMEN: TODO EN VERDE` — lib 29, bus 8, simulador 7, desembolsos 50, cobranza 51 y auditoria 30
- CP3 (20:45): `tests/e2e/test_mvp4_auditoria.py .. 2 passed` (E2E de P5 contra bus+simulador+auditoría reales)
- Cierre (20:15): `RESUMEN: TODO EN VERDE` - lib 29, bus 8, simulador 7, solicitudes 1, scoring 168, fraude 47, desembolsos 50, cobranza 52, inversionistas 35, educacion 63, auditoria 30

## Evidencias generadas
- **Capturas de pantalla reales (PNG)** tomadas del sistema levantado (`bus`, `simulador`, `auditoria`):
  - `E-4.1_traza_y_firmas.png` — consola del regulador con la traza, SHAP, dictamen y firmas
  - `E-4.2_cadena_valida.png` — `GET /v1/verificacion/cadena` con `valida: true` y 40 registros
  - `E-4.3_manipulacion_detectada.png` — consola con `Cadena inválida · primer error en #21`
  - `E-4.4_reporte_firmado.png` y `E-4.4b_acuse_superintendencia.png` — reporte con firma Ed25519 y acuse `SUP-ACK-A7F7FEB3`
  - `E-4.5_reporte_sesgo.png` — reporte de sesgo (regla 4/5 + z)
  - `E-5.1_carga.png` — `tools/load_test.py --n 50` (p95 76,31 s; SLA de 60 s **no cumplido**, 38/50 rechazos 409)
  - `E-5.2_pruebas.png` — componentes en verde + E2E de aceptación/MVP 4 (22/24)
  - `E-5.3_ci.png` — workflow `CI NeoLend` en verde
  - `E-6.1_region_b.png` — los 5 eventos de la región A visibles en la auditoría de la región B (`:9008`)
- Los SVG de `tools/generar_capturas.py` se conservan como respaldo generado automáticamente.

## Bloqueos o diferencias con la SPEC o los diagramas
- E2E de MVP 1–3 y load test real (E-5.1) **bloqueados**: al cierre de P5 solo `solicitudes` (P1)
  sigue como esqueleto. Los demás servicios ya están implementados y en verde (`scoring` 168,
  `fraude` 47, `inversionistas` 35, `educacion` 63, `desembolsos` 50, `cobranza` 52), pero sus E2E
  de aceptación llaman a `POST /v1/solicitudes`. Se implementó un E2E propio del MVP 4
  (`tests/e2e/test_mvp4_auditoria.py`) que no depende de ellos y pasa con el bus real.
- Con `scoring` levantado, la auditoría valida `ScoreCalculado` contra la clave pública real de
  `scoring`; los eventos de ejemplo firmados con la semilla de `contracts/firma` solo validan en
  modo fake. Es el comportamiento correcto, no un fallo.
- `docs/arquitectura/` llegó en el commit `0c8c343` (C4, pipeline, Event Sourcing, circuit breaker,
  activo-activo y 14 ADRs). El documento final resume esos diagramas y enlaza la fuente; no se
  duplican los ADRs completos para no desincronizarlos.
- En `MODO_EXTERNOS=fake`, el acuse del regulador es sintético (`SUP-ACK-…`); con `http` llama al
  simulador (`POST /v1/regulador/reportes`).
- La verificación de la firma de `ScoreCalculado` usa la clave pública de
  `contracts/firma/vector_prueba.json` en modo fake y `GET /v1/claves-publicas` del scoring en modo http.
