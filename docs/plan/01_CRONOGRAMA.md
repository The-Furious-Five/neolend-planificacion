# Cronograma del hackathon (hoy, 08/12/2026)

| Hora | Fase | Qué se hace | Salida verificable |
|---|---|---|---|
| 18:30–19:05 | Planificación | El planificador crea este repo (contratos, librería, bus, simulador, SPECs) | Repo en GitHub |
| 19:05–19:15 | **Arranque** | Clonar, crear `.venv`, `pip install -r requirements.txt`, `python tools/doctor.py`, leer el archivo personal y pegar el prompt en el agente | `doctor.py` en verde; primer commit en `docs/estado/<NOMBRE>.md` |
| 19:15–19:50 | **Sprint 1: dominio** | Lógica pura de cada servicio (políticas, cálculos) + pruebas unitarias | **CP1 19:50**: unitarias en verde y el servicio arranca |
| 19:50–20:25 | **Sprint 2: API + eventos** | Endpoints, persistencia, publicar y consumir eventos, pruebas de integración y contrato | **CP2 20:25**: `python tools/test_all.py --solo <svc>` en verde |
| 20:25–20:45 | **Integración** | `python tools/run_all.py` + E2E por MVP; arreglar solo lo que rompe el E2E | **CP3 20:45**: E2E de MVP 1 en verde (mínimo) |
| **20:45** | **Congelamiento** | Ya no se agregan funciones, solo correcciones | — |
| 20:45–21:00 | Evidencias | Capturas según `docs/entregable/EVIDENCIAS.md` y secciones del documento | Capturas en `docs/entregable/capturas/` |
| 21:00–21:07 | Ensamblado | P5 arma el documento (carátula, diagramas, ADRs, capturas, enlaces) y exporta a PDF | PDF final |
| 21:07–21:10 | **Entrega** | Subir al LMS (H9) | Acuse del LMS |
| 21:10–21:20 | Margen | Responder consultas del docente | — |

## Reglas de tiempo
- Si una tarea lleva más del doble de su tiempo estimado, se pasa al **Plan B** de tu archivo personal.
- En CP1, CP2 y CP3 cada persona actualiza `docs/estado/<NOMBRE>.md` (eso es todo el "reporte": no hay reuniones).
- Comunicación por chat del grupo, con una línea por mensaje: `[P#] CP1 ok: 14 passed` o `[P#] BLOQUEADO: ...`.
- Prioridad si sobra gente: MVP 1, luego MVP 4, luego MVP 2 y MVP 3.
