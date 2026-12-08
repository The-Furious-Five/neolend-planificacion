# Nicole: paquete P2

**Tu misión:** MVP 1 (scoring explicable, circuit breaker del buró, blue/green del modelo) + MVP 3 (educación gamificada).
**Tus carpetas:** `services/scoring` (puerto 8002) y `services/educacion` (puerto 8007) y `docs/estado/NICOLE.md`. No toques nada más (`AGENTS.md` §2).

## 0. Preparación (19:05–19:15)
```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git && cd neolend-planificacion
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py
```
Luego marca `[x] Preparación` en `docs/estado/NICOLE.md`, haz commit y push (así verificas que tienes permiso de escritura, punto H1).

## 1. Trabaja con DOS sesiones de agente en paralelo
Abre dos terminales o ventanas de tu agente (Claude Code o Codex; ambos leen `AGENTS.md`) en el mismo repo y pega un prompt en cada una.
Las dos sesiones tocan **carpetas distintas**, así que no chocan. Tú revisas, corres pruebas y haces push.

### Sesión A (scoring)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Nicole, paquete P2.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/scoring/ y docs/estado/NICOLE.md).
2) Lee docs/equipo/NICOLE.md (sección de tareas T1 a T5), services/scoring/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T1 a T5 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo scoring` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/NICOLE.md y haz git add (solo mis carpetas), commit "[P2] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/NICOLE.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

### Sesión B (educacion)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Nicole, paquete P2.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/educacion/ y docs/estado/NICOLE.md).
2) Lee docs/equipo/NICOLE.md (sección de tareas T6), services/educacion/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T6 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo educacion` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/NICOLE.md y haz git add (solo mis carpetas), commit "[P2] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/NICOLE.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
IMPORTANTE: en esta sesión SOLO toca services/educacion/ (la SPEC está en services/educacion/SPEC.md).
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

## 2. Tareas, horarios y pruebas
| # | Tarea | Hora objetivo | Pruebas que la cierran |
|---|---|---|---|
| T1 **(OBLIGATORIA)** | Pruebas de `modelo_referencia.py` contra `resultados_esperados.json` (8 personas × v1/v2 × 0/1 curso) + adaptadores fake de las 4 fuentes | 19:30 | unitarias del modelo y de la propiedad SHAP |
| T2 **(OBLIGATORIA)** | `resiliencia.py`: CircuitBreaker (reloj inyectable), RateLimiter, caché 24 h/30 días con single-flight + parser y cliente SOAP del buró | 19:55 | unitarias de CB, RateLimiter, caché y SOAP |
| T3 **(OBLIGATORIA)** | `POST /v1/evaluaciones` (fuentes en paralelo, firma Ed25519, persistencia, `ScoreCalculado`) + `GET /v1/claves-publicas` + `GET /v1/dependencias` | 20:15 | ANA 792 A; GABRIELA degradada (643); contrato de respuesta |
| T4 **(OBLIGATORIA)** | Blue/green: `registro_modelos.py` + `/v1/modelos`, `/desplegar`, `/activar`, `/rollback` + `ModeloActivado` | 20:30 | smoke test; 20 evaluaciones concurrentes durante el cambio sin errores |
| T5 | Consumidor `CursoCompletado` (tabla `cursos`) → variable `cursos_educacion` | 20:35 | FABIO con v2 y 1 curso → 624 B |
| T6 **(sesión B, en paralelo desde las 19:15)** | Servicio `educacion` completo según su SPEC (catálogo, lecciones, quiz, puntos, niveles, insignias, ranking, `/academia`, `CursoCompletado`) | 20:15 | las pruebas de `services/educacion/SPEC.md` |

Comando de pruebas: `python tools/test_all.py --solo <servicio>` · Todo: `python tools/test_all.py` · Sistema: `python tools/run_all.py` y luego `python tools/test_all.py --e2e`.

## 3. Checkpoints (actualiza `docs/estado/NICOLE.md`)
- **19:50 CP1**: dominio y unitarias en verde.
- **20:25 CP2**: API, eventos e integración en verde.
- **20:45 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones).
- **21:00**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-1.6 `/v1/dependencias` con el CB ABIERTO (buró caído) y la caché, E-1.7 blue/green (`/v1/modelos` antes y después), E-1.8 respuesta de evaluación con SHAP y firma, E-3.5 `/academia` con nivel e insignias, E-3.6 FABIO con score mejorado tras el curso

## 5. Plan B (decidido de antemano)
Si a las 20:15 T3 no está en verde: quita el rate limiter y la caché (deja solo CB + timeout) y entrega `POST /v1/evaluaciones`. Si blue/green no llega, deja solo `GET /v1/modelos` + `POST /v1/modelos/activar` cargando el JSON en caliente.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.
