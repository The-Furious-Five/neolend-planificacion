# Franco: paquete P4

**Tu misión:** MVP 3 (detección de fraude biométrico y portal de inversionistas en tiempo real).
**Tus carpetas:** `services/fraude` (puerto 8003) y `services/inversionistas` (puerto 8006) y `docs/estado/FRANCO.md`. No toques nada más (`AGENTS.md` §2).

## 0. Preparación (19:05–19:15)
```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git && cd neolend-planificacion
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py
```
Luego marca `[x] Preparación` en `docs/estado/FRANCO.md`, haz commit y push (así verificas que tienes permiso de escritura, punto H1).

## 1. Trabaja con DOS sesiones de agente en paralelo
Abre dos terminales o ventanas de tu agente (Claude Code o Codex; ambos leen `AGENTS.md`) en el mismo repo y pega un prompt en cada una.
Las dos sesiones tocan **carpetas distintas**, así que no chocan. Tú revisas, corres pruebas y haces push.

### Sesión A (fraude)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Franco, paquete P4.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/fraude/ y docs/estado/FRANCO.md).
2) Lee docs/equipo/FRANCO.md (sección de tareas T1 a T3), services/fraude/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T1 a T3 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo fraude` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/FRANCO.md y haz git add (solo mis carpetas), commit "[P4] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/FRANCO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

### Sesión B (inversionistas)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Franco, paquete P4.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/inversionistas/ y docs/estado/FRANCO.md).
2) Lee docs/equipo/FRANCO.md (sección de tareas T4 a T7), services/inversionistas/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T4 a T7 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo inversionistas` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/FRANCO.md y haz git add (solo mis carpetas), commit "[P4] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/FRANCO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
IMPORTANTE: en esta sesión SOLO toca services/inversionistas/ (la SPEC está en services/inversionistas/SPEC.md).
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

## 2. Tareas, horarios y pruebas
| # | Tarea | Hora objetivo | Pruebas que la cierran |
|---|---|---|---|
| T1 **(OBLIGATORIA)** | fraude: dominio (similitud coseno, reglas, puntaje de riesgo) + carga cifrada de identidades robadas | 19:45 | unitarias + cifrado |
| T2 **(OBLIGATORIA)** | fraude: `POST /v1/verificaciones` (fake/http) + `FraudeEvaluado` + `GET` | 20:05 | las 8 personas coinciden con lo esperado; sin biometría en respuesta ni evento |
| T3 | fraude: velocidad, ilegible, `/v1/identidades-robadas`, `/v1/estadisticas` | 20:20 | unitarias e integración |
| T4 **(OBLIGATORIA, sesión B)** | inversionistas: proyección por eventos (idempotente) + asignación de fondo | 19:55 | integración con los eventos de ejemplo |
| T5 **(OBLIGATORIA)** | inversionistas: métricas (TIR por bisección, PAR30 por segmento, flujo proyectado, exposición y pérdida esperada) + `GET /v1/metricas` | 20:20 | unitarias + contrato |
| T6 **(OBLIGATORIA para capturas)** | inversionistas: SSE `/v1/stream` + página `/portal` | 20:35 | SSE emite métricas |
| T7 | inversionistas: métricas por fondo `/v1/fondos/{id}/metricas` | 20:45 | integración |

Comando de pruebas: `python tools/test_all.py --solo <servicio>` · Todo: `python tools/test_all.py` · Sistema: `python tools/run_all.py` y luego `python tools/test_all.py --e2e`.

## 3. Checkpoints (actualiza `docs/estado/FRANCO.md`)
- **19:50 CP1**: dominio y unitarias en verde.
- **20:25 CP2**: API, eventos e integración en verde.
- **20:45 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones).
- **21:00**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-3.1 DIEGO bloqueado por fraude, E-3.2 HUGO sospechoso → revisión, E-3.3 portal con KPIs, E-3.4 portal actualizándose en vivo tras un pago o desembolso

## 5. Plan B (decidido de antemano)
Si a las 20:20 el portal no está: `GET /v1/metricas` con TIR y PAR30 es el mínimo; la captura se toma del JSON. Si fraude se atrasa: reglas 1 y 2 (documento robado y biometría) son el mínimo.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.
