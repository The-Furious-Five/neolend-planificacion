# Juanjo: paquete P5

**Tu misión:** MVP 4 (20 %): trazabilidad auditada y firmada para la Superintendencia + integración E2E + documento final.
**Tus carpetas:** `services/auditoria` (puerto 8008) + `tests/e2e/` + `docs/entregable/` + `tools/` (solo agregar) y `docs/estado/JUANJO.md`. No toques nada más (`AGENTS.md` §2).

## 0. Preparación (19:05–19:15)
```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git && cd neolend-planificacion
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py
```
Luego marca `[x] Preparación` en `docs/estado/JUANJO.md`, haz commit y push (así verificas que tienes permiso de escritura, punto H1).

## 1. Trabaja con DOS sesiones de agente en paralelo
Abre dos terminales o ventanas de tu agente (Claude Code o Codex; ambos leen `AGENTS.md`) en el mismo repo y pega un prompt en cada una.
Las dos sesiones tocan **carpetas distintas**, así que no chocan. Tú revisas, corres pruebas y haces push.

### Sesión A (auditoria)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Juanjo, paquete P5.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/auditoria/ y docs/estado/JUANJO.md).
2) Lee docs/equipo/JUANJO.md (sección de tareas T1 a T5), services/auditoria/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T1 a T5 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo auditoria` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/JUANJO.md y haz git add (solo mis carpetas), commit "[P5] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/JUANJO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

### Sesión B (integración)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Juanjo, paquete P5.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar tests/e2e/, tools/ (solo archivos nuevos), docs/entregable/ y docs/estado/JUANJO.md).
2) Lee docs/equipo/JUANJO.md (sección de tareas T6 a T8), tests/e2e/, docs/entregable/, docs/plan/04_ESTRATEGIA_PRUEBAS.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T6 a T8 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/JUANJO.md y haz git add (solo mis carpetas), commit "[P5] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/JUANJO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
IMPORTANTE: en esta sesión NO toques services/; trabaja en tests/e2e/, tools/ (solo archivos nuevos) y docs/entregable/.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

## 2. Tareas, horarios y pruebas
| # | Tarea | Hora objetivo | Pruebas que la cierran |
|---|---|---|---|
| T1 **(OBLIGATORIA)** | auditoria: libro mayor (tabla, triggers, cadena de hashes, firma por registro, payload AES-256-GCM con AAD) | 19:45 | unitarias de cadena y alteración |
| T2 **(OBLIGATORIA)** | auditoria: consumidor `*` idempotente + verificación de la firma de `ScoreCalculado` | 20:00 | integración con los 5 ejemplos |
| T3 **(OBLIGATORIA)** | auditoria: `GET /v1/trazas/{id}` (dictamen + `firma_paquete`) + `GET /v1/verificacion/cadena` + claves públicas | 20:15 | contrato de traza + firma verificable |
| T4 **(OBLIGATORIA)** | auditoria: reporte de superintendencia (JSON/CSV firmado) + envío al regulador (simulador) + reporte de sesgo | 20:30 | integración |
| T5 | auditoria: `/consola-regulador` (HTML) + `tools/demo_manipulacion.py` | 20:40 | captura E-4.3 |
| T6 **(OBLIGATORIA, sesión B desde las 19:15)** | Integración: correr `python tools/test_all.py` cada 20 min, revisar `docs/estado/*` y avisar al responsable de lo que esté en rojo; completar `docs/entregable/caratula.md` (H3) | continuo | CI en verde |
| T7 **(OBLIGATORIA)** | `tools/load_test.py` (N solicitudes concurrentes, p50/p95, porcentaje bajo 60 s) y `tools/split_repos.sh` (por si aplica H4) | 20:30 | salida del load test para la captura E-5.1 |
| T8 **(OBLIGATORIA)** | 20:25–20:45 correr E2E por MVP; 20:45–21:07 armar el documento con `docs/entregable/PLANTILLA_DOCUMENTO.md` y exportar a PDF; **21:08 subir al LMS** (H9) | 21:08 | PDF subido |

Comando de pruebas: `python tools/test_all.py --solo <servicio>` · Todo: `python tools/test_all.py` · Sistema: `python tools/run_all.py` y luego `python tools/test_all.py --e2e`.

## 3. Checkpoints (actualiza `docs/estado/JUANJO.md`)
- **19:50 CP1**: dominio y unitarias en verde.
- **20:25 CP2**: API, eventos e integración en verde.
- **20:45 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones).
- **21:00**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-4.1 traza completa de una solicitud (variables, pesos, decisión y firmas ✔), E-4.2 verificación de cadena válida, E-4.3 manipulación detectada, E-4.4 reporte a la Superintendencia firmado + acuse, E-4.5 reporte de sesgo, E-5.1 load test p95, E-5.2 E2E en verde, E-5.3 CI de GitHub en verde

## 5. Plan B (decidido de antemano)
Si a las 20:30 auditoría está atrasada: cadena + firma + `GET /v1/trazas/{id}` es el mínimo del MVP 4 (sin sesgo ni CSV). El documento NUNCA se retrasa: a las 21:00 se ensambla con lo que haya.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.
