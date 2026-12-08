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
- **20:45 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones).
- **21:00**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-1.1 app (formulario), E-1.2 app (aprobado en menos de 90 s con cronómetro), E-1.3 consola del analista con SHAP, E-1.4 eventos del agregado (`/v1/solicitudes/{id}/eventos`), E-1.5 reconstrucción de proyecciones

## 5. Plan B (decidido de antemano)
Si a las 20:15 T3 no está en verde: deja la saga síncrona, con adaptadores fake para fraude y scoring, y prioriza T4 y T6. Si la UI no llega, las capturas se toman de `/docs` (Swagger) mostrando la respuesta JSON.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.
