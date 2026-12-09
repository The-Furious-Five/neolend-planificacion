# Estado de Nicole (P2)

> Solo Nicole (o su agente) edita este archivo. Actualízalo en cada checkpoint.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)**: modelo de referencia vs resultados_esperados (8×v1/v2×0/1 curso) + propiedad SHAP + adaptadores fake (74 passed)
- [x] T2 **(OBLIGATORIA)**: resiliencia.py (CB con reloj inyectable, RateLimiter 9/s, caché 24 h/30 d con single-flight, bulkhead, timeout) + parser/cliente SOAP (97 passed)
- [x] T3 **(OBLIGATORIA)**: POST /v1/evaluaciones (fuentes en paralelo, firma Ed25519, SQLite, ScoreCalculado), GET /v1/evaluaciones/{id}, /v1/claves-publicas, /v1/dependencias. ANA 792 A, GABRIELA 643 degradada, contrato OK (120 passed)
- [x] T4 **(OBLIGATORIA)**: blue/green (registro_modelos.py con smoke test de 8 personas, /v1/modelos, /desplegar, /activar, /rollback, ModeloActivado). 20 evaluaciones concurrentes durante el cambio: 0 errores (132 passed)
- [x] T5: consumidor CursoCompletado (tabla cursos, idempotente por evento_id, total no retrocede) -> cursos_educacion. FABIO v2: 590 C -> 624 B con 1 curso (138 passed)
- [x] T6 **(sesión B, en paralelo desde las 19:15)**: educacion completo (catálogo, lecciones, quiz, puntos, niveles, insignias, ranking, /academia, CursoCompletado con outbox) `25 passed`

## Nivel avanzado
- [x] A1: canary determinista (sha256(solicitud_id) % 100) con POST /v1/modelos/canary y GET /v1/modelos/comparacion; 200 ids -> 27 a GREEN (13,5 %) (144 passed)
- [x] A2: rollback automático del canary (> 5 % errores o desvío de PD media > 0,15 en las últimas 50, mínimo 10 muestras) + ModeloActivado ROLLBACK_AUTOMATICO; modelo intercepto=9 revertido (147 passed)
- [x] A3: control de sesgo en /desplegar (500 sintéticos, tasa A/B por genero y zona, impacto dispar ≥ 0,8 o 422 SESGO_DETECTADO). v1 y v2 pasan (≈0,93); modelo con peso artificial de zona rechazado (152 passed)
- [x] A4: GET /v1/monitoreo/psi?n=N (10 cubetas 300–850, referencia = 500 sintéticos con el modelo activo; alerta si PSI > 0,25). Misma población PSI ≈ 0; BRUNO ×30 dispara alerta (159 passed)
- [x] A5: refresh-ahead (entrada de 20–24 h con CB CERRADO: responde CACHE y refresca en segundo plano, una vez por documento; si el refresco falla se conserva la caché) (164 passed)
- [x] A6: GET /metrics (texto Prometheus 0.0.4): scoring_evaluaciones_total{color}, histograma scoring_evaluacion_duracion_segundos, scoring_circuito_estado (0/1/2), scoring_cache_aciertos_total, extra cache_fallos y modelo_activo (168 passed)
- [x] A7: educacion consume `ScoreCalculado` → `GET /v1/estudiantes/{doc}/recomendaciones` (BRUNO → CUR-002, CUR-001), reto semanal (2 lecciones en la semana ISO = +30, una vez), `GET /v1/ranking?zona=` y `GET /v1/ranking/zonas` `37 passed`

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: 21:03). Pruebas 2–6 ejecutadas por el agente en el Chrome de Nicole (falta que Nicole revise las capturas y haga la 1 y la 7):
  - 2 CB en vivo: 5 fallos → ABIERTO (el simulador recibió 5 llamadas, la 6.ª la cortó el circuito), respuestas de 137–298 ms con `NO_DISPONIBLE`; ANA desde `CACHE`; 30 s → SEMI_ABIERTO; 3 OK → CERRADO con `fallos_ventana` 0. ✔
  - 3 Modo lento: 1.ª evaluación 14,6 s (`BURO: OK`), 2.ª del mismo documento 169 ms desde `CACHE`. ✔
  - 4 Blue/green: desplegar v2 (smoke + sesgo OK) → activar GREEN → rollback, con 4 hilos evaluando: **1037 evaluaciones, 0 errores**; `ModeloActivado` publicado en cada cambio. ✔
  - 5 Academia: hecha con BRUNO porque FABIO ya tenía CUR-001 por el E2E (bug `2103-NICOLE-e2e.md`): 2/3 no aprueba con mensaje claro, 3/3 aprueba (110 pts, BRONCE, "Primer curso", 0,1 pp), repetir no suma; 1 solo `CursoCompletado`; consola sin errores. ✔
  - 6 Score con curso (v2): BRUNO 347 D → 359 D; FABIO 624 B (el "antes" 590 C no se puede capturar, ver bug). ✔ con observación
  - Bugs: `2103-NICOLE-e2e.md` (P1, Juanjo), `2103-NICOLE-scoring.md` (P2, Nicole), `2103-NICOLE-simulador.md` (P2, congelado).
  - Capturas: E-1.6 (+b, c, d), E-1.7 (+b, c), E-1.8, E-3.5, E-3.6 (+b, c). Falta E-6.3 (canary/rollback automático).
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): T1+T2 scoring `97 passed`
- CP2 (20:25): T1–T5 scoring `138 passed`
- CP3 (20:45):

- Revisión final (sesión A): scoring `169 passed`, educacion `63 passed`; E2E de scoring (3) en verde

## Bloqueos o diferencias con la SPEC o los diagramas
- educacion (A7): el reto semanal suma +30 a quien complete 2 lecciones en la misma semana, así que el total al terminar un curso en un día es 110 (80 de la SPEC + 30 del reto). Ajusté los valores esperados de 4 pruebas de T6 (sumando el reto de forma explícita); no se borró ni saltó ninguna. El evento `CursoCompletado` sigue con `puntos_obtenidos = 80`. La zona del ranking sale de `neolend_common.personas` (mismos datos que el simulador).
- educacion (revisión de T6 y A7): corregí 6 errores, cada uno con su prueba de regresión: (1) una fecha imposible (`2026-13-45`) daba 500; (2) se aceptaban fechas con texto extra; (3) se aceptaban opciones de respuesta inexistentes y contaban como intento; (4) una fecha imposible en la evaluación contaba como día para `RACHA_3_DIAS`; (5) `/progreso` y `/recomendaciones` aceptaban documentos inválidos; (6) 404/405 no usaban el formato de error de AGENTS.md §3. Además: el consumidor compara `calculado_en` como fecha (no como texto), el outbox publica en orden de inserción, `/progreso` incluye el reto de la semana y la página lo muestra al entrar y conserva las respuestas del quiz. Flujo de la prueba manual 5 recorrido en Chrome sin errores de consola. `63 passed`

## Traspaso (para continuar con otra IA o en otra sesión) — actualizado 2026-12-08
**Qué está hecho (servicio `scoring`, sesión A):** T1–T5 y A1–A6 completas, con commit y push por tarea.
`python tools/test_all.py --solo scoring` → ver la última línea de "Resultado de pruebas". Las E2E de scoring de
`tests/e2e/test_mvp1.py` (contrato/SHAP/firma, circuit breaker, blue/green) pasan con
`python tools/run_all.py --solo bus,simulador,scoring` (modo `http`, SOAP real contra el simulador).
Educación (T6 y A7) la hizo la sesión B (commits `a77ffba`, `2159e4b`, `a698398`).

**Mapa del código (`services/scoring/scoring/`):** `adaptadores.py` (buró SOAP + fuentes REST, modos fake/http) ·
`resiliencia.py` (CircuitBreaker, RateLimiter, CacheBuro, ProtectorBuro con single-flight y refresh-ahead) ·
`servicio.py` (pipeline de evaluación, firma, persistencia, eventos, canary/rollback automático, PSI, métricas) ·
`registro_modelos.py` (blue/green, smoke test, canary) · `sesgo.py` (A3) · `monitoreo.py` (estadísticas por color, PSI, Prometheus) ·
`api.py` (endpoints) · `consumidor.py` (CursoCompletado) · `modelo_referencia.py` (NO cambiar números).

**Revisión final (hecha):** se corrigieron 2 defectos: (1) la caché del buró usaba un lock distinto sobre la misma conexión
SQLite que el resto del servicio → ahora comparten `db_lock`; (2) un error al publicar un evento podía devolver error en
`POST /v1/evaluaciones` → ahora `publicar` nunca tumba la petición (se registra en el log). Prueba nueva:
`test_falla_del_bus_no_tumba_la_evaluacion`.

**Pendiente (lo hace una PERSONA o la siguiente sesión):**
- [ ] Pruebas manuales de la sección 8 de `docs/equipo/NICOLE.md` (CB en vivo, modo lento, blue/green, academia, FABIO 590→624).
- [ ] Capturas E-1.6, E-1.7, E-1.8, E-3.5, E-3.6 en `docs/entregable/capturas/` (nombres en `docs/entregable/EVIDENCIAS.md`).
- [ ] CP3: `python tools/test_all.py --e2e` con TODO el sistema dio **23 passed, 1 failed**. La falla es
  `test_mvp4_auditoria_independiente_de_punta_a_punta` (firma de prueba vs. clave real de scoring); no es de scoring.
  Ver la nota en `docs/coordinacion/cambios/*-NICOLE-firma-scoring-e2e-auditoria.md` y avisar a P4 y P5.

**Limitaciones conocidas (no bloquean; mejoras posibles):**
- Sin *outbox* (ADR-006): si el bus está caído, el `ScoreCalculado` se pierde (queda en el log). Mejora: tabla outbox + reintento.
- La publicación al bus (httpx síncrono, timeout 3 s) se hace en un hilo para la evaluación, pero `ModeloActivado` del
  rollback automático (A2) se publica dentro del event loop: con el bus lento puede frenar unos segundos esa petición.
- Estadísticas del canary, métricas y contadores de caché viven en memoria (se pierden al reiniciar; normal en Prometheus).
- A3 usa el campo opcional `pesos_segmento` solo para simular un modelo discriminatorio (ver "Bloqueos").

**Cómo continuar:** `git pull --rebase`, leer `AGENTS.md`, este archivo y `services/scoring/SPEC.md`; correr
`python tools/test_all.py --solo scoring` (debe estar en verde) y seguir con la lista "Pendiente".
