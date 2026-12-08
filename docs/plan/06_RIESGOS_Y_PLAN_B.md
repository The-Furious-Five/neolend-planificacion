# Riesgos y plan B (ya decidido)

| Riesgo | Señal | Plan B automático |
|---|---|---|
| Alguien no puede hacer `pip install` | `doctor.py` en rojo | Usar Python 3.12 (`py -3.12 -m venv .venv` en Windows). Si sigue fallando, trabajar en GitHub Codespaces del repo (botón *Code → Codespaces*) |
| Un servicio no llega a CP2 | estado sin `[x]` a las 20:25 | El dueño reduce el alcance a las tareas marcadas **(OBLIGATORIA)** de su archivo y deja las demás |
| scoring no está listo a las 20:25 | E2E de MVP 1 en rojo | solicitudes usa `SCORING_MODO=fake` (lee `resultados_esperados.json`). En el documento se declara "scoring integrado parcial" |
| fraude no está listo | — | solicitudes usa `FRAUDE_MODO=fake` |
| El bus falla | eventos sin entregar | Cada servicio sigue funcionando (la publicación falla sin romper la petición); la integración se demuestra con `GET /v1/eventos` del bus |
| Conflictos de git | `pull --rebase` con conflicto | Solo puedes tener conflicto en tus carpetas. En carpetas ajenas: `git checkout --theirs` |
| El agente de IA se desvía o cambia contratos | diff fuera de tu carpeta | `git checkout -- <ruta ajena>` y recordarle al agente la sección 2 de `AGENTS.md` |
| No da el tiempo para el documento | 21:00 sin ensamblar | El informe se genera solo (`python tools/generar_informe.py`): ya trae arquitectura, diagramas, ADR, tareas, dailys y capturas. Sin LaTeX: Overleaf (plan B) o `tools/armar_documento.py` (plan C), ver `docs/entregable/PLANTILLA_DOCUMENTO.md` |
| Puertos ocupados | `doctor.py` lo indica | `python tools/run_all.py --puerto-base 9000` (desplaza todos los puertos) |
