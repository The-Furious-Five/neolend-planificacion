# Jhon: paquete P1

**Tu misión:** MVP 1 (60 %): solicitud, orquestación (saga), Event Sourcing, decisión automática, revisión manual, app móvil y consola del analista.
**Tus carpetas:** `services/solicitudes` (puerto 8001) y `docs/estado/JHON.md`. No toques nada más (`AGENTS.md` §2).

## 0. Preparación (19:05–19:15)
```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git && cd neolend-planificacion
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py
```
Luego marca `[x] Preparación` en `docs/estado/JHON.md`, haz commit y push (así verificas que tienes permiso de escritura, punto H1).

## 1. Trabaja con DOS sesiones de agente en paralelo
Abre dos terminales o ventanas de tu agente (Claude Code o Codex; ambos leen `AGENTS.md`) en el mismo repo y pega un prompt en cada una.
Las dos sesiones tocan **carpetas distintas**, así que no chocan. Tú revisas, corres pruebas y haces push.

### Sesión A (backend)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Jhon, paquete P1.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/solicitudes/ y docs/estado/JHON.md).
2) Lee docs/equipo/JHON.md (sección de tareas T1 a T5 y T7), services/solicitudes/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T1 a T5 y T7 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo solicitudes` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/JHON.md y haz git add (solo mis carpetas), commit "[P1] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/JHON.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

### Sesión B (interfaces)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Jhon, paquete P1.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/solicitudes/ y docs/estado/JHON.md).
2) Lee docs/equipo/JHON.md (sección de tareas T6), services/solicitudes/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T6 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo solicitudes` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/JHON.md y haz git add (solo mis carpetas), commit "[P1] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/JHON.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
IMPORTANTE: en esta sesión SOLO toca services/solicitudes/solicitudes/static/ y la ruta que sirve los HTML. Programa contra la API descrita en la SPEC (aunque el backend aún no exista, la API es contrato).
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

## 2. Tareas, horarios y pruebas
| # | Tarea | Hora objetivo | Pruebas que la cierran |
|---|---|---|---|
| T1 **(OBLIGATORIA)** | `dominio.py`: agregado `Solicitud` (`aplicar`, `reconstruir`, `TransicionInvalida`), `decidir()` con `POL-2026-12` y `tasa_para()` | 19:40 | unitarias parametrizadas con las 8 personas de `resultados_esperados.json` |
| T2 **(OBLIGATORIA)** | `db.py` + `event_store.py`: tablas, triggers append-only, `agregar_eventos(agregado_id, version_esperada, eventos)` con cadena de hashes, `cargar(agregado_id)`, outbox | 19:55 | UPDATE falla; conflicto de versión → error; la cadena detecta alteraciones |
| T3 **(OBLIGATORIA)** | `adaptadores.py` (OCR, fraude y scoring en modo fake/http) + `saga.py` + `POST /v1/solicitudes` y `GET /v1/solicitudes/{id}` (modo síncrono) + publicación de eventos | 20:15 | ANA aprobada (53,56), BRUNO rechazado, DIEGO fraude; eventos válidos en el bus |
| T4 **(OBLIGATORIA)** | Revisión manual: `GET /v1/revisiones`, `GET /v1/revisiones/{id}` (evidencia con SHAP), `POST .../decision` | 20:25 | CARLA → revisión → aprobada MANUAL + `CreditoAprobado` |
| T5 | `POST /v1/admin/proyecciones/reconstruir`, `GET /v1/eventos-store/verificar`, `GET /v1/solicitudes/{id}/eventos`, consumidor `/v1/eventos/entrantes` | 20:35 | reconstruir da el mismo estado; consumidor idempotente |
| T6 **(OBLIGATORIA para capturas)** | `static/app.html` (app móvil con cronómetro) y `static/analista.html` (barras SHAP) | 20:40 | prueba manual con `run_all` + captura E-1.1 a E-1.4 |
| T7 | Modo asíncrono (202 + tarea en segundo plano), publicador del outbox, `GET /v1/metricas` | 20:45 | el E2E sigue en verde |

Comando de pruebas: `python tools/test_all.py --solo <servicio>` · Todo: `python tools/test_all.py` · Sistema: `python tools/run_all.py` y luego `python tools/test_all.py --e2e`.

## 3. Checkpoints (actualiza `docs/estado/JHON.md`)
- **19:50 CP1**: dominio y unitarias en verde.
- **20:25 CP2**: API, eventos e integración en verde.
- **20:25–20:50**: pruebas manuales (sección 8 y ronda cruzada de `docs/plan/07_PRUEBAS_MANUALES.md`).
- **20:50 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones de P0).
- **20:58**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-1.1 app (formulario), E-1.2 app (aprobado en menos de 90 s con cronómetro), E-1.3 consola del analista con SHAP, E-1.4 eventos del agregado (`/v1/solicitudes/{id}/eventos`), E-1.5 reconstrucción de proyecciones

## 5. Plan B (decidido de antemano)
Si a las 20:15 T3 no está en verde: deja la saga síncrona, con adaptadores fake para fraude y scoring, y prioriza T4 y T6. Si la UI no llega, las capturas se toman de `/docs` (Swagger) mostrando la respuesta JSON.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.

## 7. Nivel avanzado (OBLIGATORIO en cuanto terminen las tareas T: el kata exige complejidad media o alta)
Con Claude Code o Codex las tareas T se terminan rápido, así que **el objetivo real del paquete incluye estas tareas A**.
Orden: A1 → A2 → … Cada una con sus pruebas automáticas, commit y push. Pídele a tu agente: *"git pull; implementa la siguiente tarea A pendiente de docs/equipo/JHON.md con sus pruebas"*.
Si una tarea A choca con el contrato (`contracts/`), **no cambies el contrato**: implementa la parte interna y anótalo en tu archivo de estado.

| # | Tarea avanzada | Pruebas automáticas que la cierran |
|---|---|---|
| A1 | **Snapshots** del agregado cada 5 eventos (tabla `snapshots`); `cargar()` parte del último snapshot y aplica solo los eventos posteriores | reconstruir con y sin snapshot da el mismo estado (parametrizar con 12 eventos) |
| A2 | **Idempotencia de la API**: cabecera `Idempotency-Key` en `POST /v1/solicitudes` (misma clave → misma respuesta, sin crear un agregado nuevo; tabla `idempotencia`) + **anti-duplicado**: mismo documento con una solicitud **en curso** (estado `RECIBIDA` o `EN_EVALUACION`) → 409 `SOLICITUD_EN_CURSO` (una solicitud ya decidida **no** bloquea una nueva: las E2E repiten personas) | doble POST con la misma clave → 1 solo agregado; distinto documento → OK |
| A3 | **SSE** `GET /v1/solicitudes/{id}/stream` (un evento por cambio de estado); la app usa `EventSource` en lugar de consultar cada segundo | TestClient en streaming recibe `EN_EVALUACION` y luego `APROBADA` |
| A4 | **Saga explícita** como máquina de estados (`PASO_FRAUDE → PASO_SCORING → PASO_DECISION`), guardada en la tabla `sagas` con `intentos` y `ultimo_error`; `POST /v1/admin/sagas/reanudar` retoma las sagas interrumpidas (si el proceso se cayó a mitad); timeout total de 85 s → si se excede, `EN_REVISION` con motivo `SCORING_NO_DISPONIBLE` (cumple el SLA de 90 s) | simular una caída tras el paso de fraude y reanudar → termina bien; scoring lento (fake con sleep) → revisión antes de 90 s |
| A5 | **Comercios afiliados (punto de venta)**: `POST /v1/comercios/{comercio_id}/solicitudes` (el desembolso va a la cuenta del comercio: `canal_desembolso = {"tipo": "BANCO", "proveedor": "COMERCIO-<id>", "cuenta": <cuenta del comercio>}`); catálogo de 3 comercios en `config.py`; página `/pos` (caja del comercio: monto de la compra + documento del cliente → decisión inmediata) | ANA compra 250 en COM-001 → `CreditoAprobado` con `comercio_id` y canal al comercio |
| A6 | **Gestión de analistas**: asignación round-robin entre `ANALISTAS = ["ana.risk", "beto.risk", "caro.risk"]`, SLA de 4 h (`vence_sla_en`), prioridad = monto × (1 − puntaje/850); `GET /v1/revisiones/metricas` (pendientes, vencidas, tiempo medio) | la asignación rota; la prioridad ordena bien |
| A7 | **Trazabilidad técnica**: cabecera `X-Correlacion-Id` (= solicitud_id) propagada a fraude y scoring; logs en JSON por línea (`{"ts", "nivel", "servicio", "correlacion_id", "msg"}`) | la cabecera llega al fake (se captura en la prueba) |

## 8. Pruebas manuales (las hace una PERSONA, no el agente)
La IA no detecta bien los problemas de experiencia de uso, de textos, de números "raros" ni de flujos entre pantallas. Haz esta lista **tú mismo** entre las 20:25 y las 20:45, con todo levantado (`python tools/run_all.py`).
Por cada fallo, crea `docs/coordinacion/bugs/<HHMM>-JHON-<servicio>.md` con la plantilla de `docs/plan/07_PRUEBAS_MANUALES.md` y avisa por chat al dueño.

1. `python tools/run_all.py` y abrir **http://localhost:8001/app** en Chrome con DevTools en modo móvil (iPhone 12/13). No debe haber scroll horizontal y los botones deben poder tocarse con el dedo.
2. Elegir el documento de prueba **ANA**, 300 USD, 6 meses, billetera → **Solicitar**. Verificar: el cronómetro avanza, se ven los pasos, el resultado sale en **menos de 90 s** y muestra "Aprobado", la tasa (2 % mensual) y la cuota **USD 53,56**, con un formato de dinero claro.
3. **BRUNO**: el mensaje de rechazo es respetuoso, en español y **sin jerga interna** (no debe decir "PUNTAJE_INSUFICIENTE" tal cual).
4. **CARLA** (1500 USD): la app dice "En revisión" con un mensaje claro. Abrir **http://localhost:8001/analista** → CARLA aparece en la cola → abrir el detalle: las **barras SHAP** tienen sentido (rojo = aumenta el riesgo, verde = lo reduce) y se ven las fuentes de datos y su estado. Aprobar → volver a la app (o recargar el estado) → ahora dice "Aprobado".
5. **DIEGO**: el mensaje al usuario **NO** debe revelar "identidad robada" (buena práctica antifraude); debe decir algo neutral como "no podemos continuar con tu solicitud".
6. Subir una imagen cualquiera sin número de documento → la app no se rompe (no aparece un error 500 en pantalla) y la solicitud va a revisión.
7. Monto 49 y monto 5001 → mensaje de validación entendible **antes** de enviar.
8. Doble clic rápido en "Solicitar" → solo se crea **una** solicitud (revisar la cola o `GET /v1/solicitudes`).
9. Recargar la página a mitad del proceso → se puede ver el estado de la solicitud (el id se guarda en `localStorage` o en la URL).
10. `POST /v1/admin/proyecciones/reconstruir` desde **http://localhost:8001/docs** → la app y la consola siguen mostrando lo mismo.
11. Acentos y ñ correctos en todos los textos (por ejemplo, "Número", "Solicitud enviada").
