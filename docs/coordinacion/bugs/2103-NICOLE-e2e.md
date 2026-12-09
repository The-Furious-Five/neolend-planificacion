# [P1] El E2E del MVP 3 deja a FABIO con el curso aprobado y ya no se puede mostrar "590 C → 624 B" en la demo ni en E-3.6
- Servicio: tests/e2e (MVP 3)   Dueño: Juanjo (P5)   Reporta: Nicole   Hora: 21:03
- Pasos para reproducir:
  1. `python tools/run_all.py` y `python tools/test_all.py --e2e --mvp 3` (en esta sesión corrió a las 00:16 UTC: `ModeloActivado` con `activado_por: "e2e"`).
  2. `test_mvp3_curso_completado_mejora_score_con_modelo_v2` completa CUR-001 como FABIO (10000006) con `[2, 1, 0]` y lo deja guardado en `services/educacion/data/region-a/educacion.db` y en la tabla `cursos` de scoring.
  3. Hacer la prueba manual 5 de `docs/equipo/NICOLE.md` (academia como FABIO) o el paso "FABIO hace un curso → con v2 su score pasa de C a B" del guion de demo (`07_PRUEBAS_MANUALES.md` §4, **E-3.6**).
- Esperado: FABIO sin cursos: la academia le da por primera vez puntos, nivel e insignia "Primer curso", y con v2 su puntaje pasa de **590 C** (sin curso) a **624 B** (con curso).
- Obtenido: FABIO ya tiene CUR-001 aprobado (110 pts, `PRIMER_CURSO`). Al rendir el curso sale "Ya habías aprobado este curso; no se suman puntos de nuevo" y con v2 sale directo **624 B**: el "antes" (590 C) ya no se puede capturar.
  ```
  GET :8007/v1/estudiantes/10000006/progreso → "cursos_completados": ["CUR-001"], "puntos_totales": 110
  scoring.cursos → ('10000006', 1, '2026-12-09T00:16:00.952Z')
  ```
- Propuesta: que el E2E use un documento propio (por ejemplo uno sintético, o restaurar el estado al final), o que el guion de demo corra el E2E **después** de la demo / con datos limpios (`services/*/data/region-a/` borrados antes de `run_all.py`).
- Mitigación usada en la prueba manual: se repitió el flujo con BRUNO (10000002), que no tenía cursos: con v2 pasó de **347 D a 359 D** (igual que `resultados_esperados.json`), y FABIO con v2 dio 624 B. Capturas: `E-3.6.png`, `E-3.6b_bruno_antes_347D.png`, `E-3.6c_bruno_despues_359D.png`.
- Estado: **RESUELTO (21:12, P5).** La prueba ya no usa a FABIO: genera un documento sintético
  (`9` + 7 dígitos aleatorios; `neolend_common.personas` le da perfil determinista) y verifica la
  invariante "el curso sube el puntaje con v2" comparando el mismo documento antes y después.
  Verificado con todo el sistema real: `test_mvp3_curso_completado_mejora_score_con_modelo_v2` pasa
  y `GET /v1/estudiantes/10000006/progreso` queda intacto. Para una demo desde cero, borrar
  `services/*/data/region-a/` antes de `run_all.py`.
