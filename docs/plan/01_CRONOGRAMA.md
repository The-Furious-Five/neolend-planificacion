# Cronograma del hackathon (hoy, 08/12/2026)

Todos trabajan con agentes avanzados (Claude Code o Codex), **dos sesiones en paralelo por persona**. El alcance está dimensionado para eso: las tareas **T** (obligatorias) más las tareas **A** (nivel avanzado) forman el objetivo real.

| Hora | Fase | Qué se hace | Salida verificable |
|---|---|---|---|
| 18:30–19:05 | Planificación | El planificador crea el repo: contratos, librería, SPECs, bus, simulador y herramientas | v1 en GitHub (19:04) |
| 19:05–19:15 | **Arranque** | Clonar, `.venv`, `pip install -r requirements.txt`, `python tools/doctor.py`, leer el archivo personal y pegar los 2 prompts | `doctor.py` en verde; primer push del archivo de estado |
| 19:15–19:50 | **Sprint 1: tareas T** | Dominio + API + eventos con pruebas, en 2 sesiones paralelas | **CP1 19:50**: la mayoría de las T en verde |
| 19:50–20:25 | **Sprint 2: tareas T restantes + tareas A** | Nivel avanzado con sus pruebas. **Desde las 20:00, P5 levanta `run_all` y corre los E2E cada 15 min** | **CP2 20:25**: todas las T en verde; E2E MVP 1 en verde |
| 20:25–20:40 | **Pruebas manuales, ronda 1** (propias) + E2E de todos los MVP | Lista de la sección 8 de cada archivo personal | bugs en `docs/coordinacion/bugs/` |
| 20:40–20:50 | **Pruebas manuales, ronda 2** (cruzadas) + corrección de P0/P1 | Rotación de `docs/plan/07_PRUEBAS_MANUALES.md` | bugs P0/P1 corregidos |
| **20:50** | **CP3 y congelamiento** | No se agregan funciones; solo se corrigen P0 | `python tools/test_all.py --e2e` en verde |
| 20:50–20:58 | **Ronda 3: guion de demo** + capturas | P5 maneja; cada persona captura lo suyo | `docs/entregable/capturas/` completo |
| 20:58–21:07 | Ensamblado | P5 completa `datos.tex` (H8) y corre `python tools/generar_informe.py --pruebas --e2e` (el informe LaTeX ya trae arquitectura, ADR, tareas, dailys y capturas) | PDF |
| 21:07–21:20 | **Entrega** (el docente dio 10 min más) | Subir al LMS (H9) | acuse del LMS |
| 21:10–21:20 | Margen | Consultas del docente | — |

## Reglas de tiempo
- Las horas de cada tarea en los archivos personales son el **límite** ("a más tardar"). Si terminas antes, pasa a la siguiente tarea o a las tareas A.
- Si una tarea lleva más del doble del tiempo previsto → Plan B de tu archivo personal.
- En CP1, CP2 y CP3 cada persona actualiza `docs/estado/<NOMBRE>.md` (no hay reuniones).
- Chat del grupo con una línea por mensaje: `[P#] CP1 ok: 34 passed` / `[P#] BLOQUEADO: ...` / `[P#] BUG P0 en <servicio>: docs/coordinacion/bugs/...`.
- Prioridad si sobra gente: MVP 1, luego MVP 4, luego MVP 2 y MVP 3.
