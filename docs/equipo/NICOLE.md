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
- **20:25–20:50**: pruebas manuales (sección 8 y ronda cruzada de `docs/plan/07_PRUEBAS_MANUALES.md`).
- **20:50 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones de P0).
- **20:58**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-1.6 `/v1/dependencias` con el CB ABIERTO (buró caído) y la caché, E-1.7 blue/green (`/v1/modelos` antes y después), E-1.8 respuesta de evaluación con SHAP y firma, E-3.5 `/academia` con nivel e insignias, E-3.6 FABIO con score mejorado tras el curso

## 5. Plan B (decidido de antemano)
Si a las 20:15 T3 no está en verde: quita el rate limiter y la caché (deja solo CB + timeout) y entrega `POST /v1/evaluaciones`. Si blue/green no llega, deja solo `GET /v1/modelos` + `POST /v1/modelos/activar` cargando el JSON en caliente.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.

## 7. Nivel avanzado (OBLIGATORIO en cuanto terminen las tareas T: el kata exige complejidad media o alta)
Con Claude Code o Codex las tareas T se terminan rápido, así que **el objetivo real del paquete incluye estas tareas A**.
Orden: A1 → A2 → … Cada una con sus pruebas automáticas, commit y push. Pídele a tu agente: *"git pull; implementa la siguiente tarea A pendiente de docs/equipo/NICOLE.md con sus pruebas"*.
Si una tarea A choca con el contrato (`contracts/`), **no cambies el contrato**: implementa la parte interna y anótalo en tu archivo de estado.

| # | Tarea avanzada | Pruebas automáticas que la cierran |
|---|---|---|
| A1 | **Canary**: `POST /v1/modelos/canary {"porcentaje": 10}` → ese % de evaluaciones (determinista con `int(sha256(solicitud_id),16) % 100`) va a la ranura inactiva; `modelo.color` lo refleja; `GET /v1/modelos/comparacion` muestra conteo, puntaje medio, PD media y % de banda A/B por color | con 200 ids, ~10 % ±4 % van a GREEN |
| A2 | **Rollback automático**: durante el canary, si la ranura nueva tiene > 5 % de errores o su PD media se desvía > 0,15 de la activa (en las últimas 50) → rollback, canary 0 y `ModeloActivado` con motivo `ROLLBACK_AUTOMATICO` | modelo "malo" de prueba (`intercepto` = 9) → rollback automático |
| A3 | **Control de sesgo al desplegar** (IA no discriminatoria): el smoke test de `/desplegar` puntúa 500 documentos sintéticos (`perfil_externo` de "20000000" a "20000499") y calcula la tasa A/B por `genero` y por `zona`; si el impacto dispar (mín/máx) es < 0,8 → 422 `SESGO_DETECTADO` con el detalle | v1 y v2 pasan; un modelo con un peso artificial de zona se rechaza |
| A4 | **Monitoreo de deriva**: `GET /v1/monitoreo/psi` = PSI de la distribución de puntajes (10 cubetas de 300 a 850) entre la referencia (los 500 sintéticos) y las últimas N evaluaciones; alerta si PSI > 0,25 | PSI ≈ 0 con la misma muestra; > 0,25 con una muestra sesgada |
| A5 | **Refresh-ahead de la caché**: si la entrada tiene entre 20 y 24 h y el CB está CERRADO, se responde con la caché y se refresca en segundo plano | la respuesta no espera al buró; la caché se actualiza |
| A6 | **Métricas tipo Prometheus** `GET /metrics` (texto): `scoring_evaluaciones_total{color}`, histograma de latencia, `scoring_circuito_estado` (0, 1 o 2), `scoring_cache_aciertos_total` | el formato del texto es correcto |
| A7 | **Educación, nivel avanzado**: consume `ScoreCalculado` (ya está en `suscripciones.json`) y guarda los 3 factores de mayor riesgo por documento → `GET /v1/estudiantes/{doc}/recomendaciones` (por ejemplo, `carga_cuota_ingreso` o `buro_moras_12m` → CUR-002; `servicios_puntualidad` → CUR-001; `ecommerce_devoluciones` → CUR-003); **retos semanales** (completar 2 lecciones en la semana = +30 puntos) y **ranking por zona** | recomendaciones correctas para BRUNO; el reto suma una sola vez |

## 8. Pruebas manuales (las hace una PERSONA, no el agente)
La IA no detecta bien los problemas de experiencia de uso, de textos, de números "raros" ni de flujos entre pantallas. Haz esta lista **tú mismo** entre las 20:25 y las 20:45, con todo levantado (`python tools/run_all.py`).
Por cada fallo, crea `docs/coordinacion/bugs/<HHMM>-NICOLE-<servicio>.md` con la plantilla de `docs/plan/07_PRUEBAS_MANUALES.md` y avisa por chat al dueño.

1. `python tools/run_all.py`. Abrir **http://localhost:8002/docs** → `POST /v1/evaluaciones` con ANA → puntaje 792, banda A. Revisar con ojo humano que el SHAP **tenga sentido**: un buen historial de buró debe *reducir* el riesgo.
2. **Circuit breaker en vivo**: en **http://localhost:8009/docs** ejecutar `POST /v1/control/buro {"modo": "caido"}` → evaluar 6 documentos distintos → `GET /v1/dependencias` muestra el circuito **ABIERTO** → la respuesta sigue llegando rápido, con la fuente `NO_DISPONIBLE` o `CACHE`. Volver a `{"modo": "normal"}`, esperar 30 s, evaluar → SEMI_ABIERTO → CERRADO. **Tomar captura de cada estado.**
3. **Modo lento**: `{"modo": "lento"}` → una evaluación tarda entre 8 y 15 s, pero **menos de 60 s**; la segunda vez el mismo documento sale de la caché (estado `CACHE`, rápido).
4. **Blue/green**: `GET /v1/modelos` → desplegar v2 → activar GREEN mientras otra persona hace solicitudes en la app → nadie ve errores → rollback → v1 otra vez.
5. **Academia** **http://localhost:8007/academia**: hacer el curso CUR-001 como FABIO (10000006). Responder mal a propósito una vez (no aprueba, mensaje claro) y luego bien → aparecen puntos, nivel e insignia "Primer curso". Repetir el curso → no se vuelve a dar la bonificación.
6. Con el modelo v2 activo, evaluar FABIO antes y después del curso: el puntaje sube de 590 a 624.
7. Revisar que los textos de la academia estén bien escritos (ortografía y acentos) y que el quiz no muestre la respuesta correcta en el HTML (ver el código fuente).
