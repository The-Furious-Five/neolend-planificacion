# SPEC: servicio `educacion` (P2 Nicole), puerto 8007, paquete `educacion`

**MVP 3 (inciso VIII):** educación financiera **gamificada** que mejora el score y bonifica la tasa.
El catálogo está en `contracts/datos-prueba/cursos.json` (3 cursos, con 3 lecciones y 3 preguntas cada uno). Cárgalo al iniciar (seed idempotente).

## Reglas (`dominio.py`)
- Puntos: **10 por lección** completada (una sola vez por lección) y **50 al aprobar** la evaluación. Aprueba si `nota = correctas / preguntas >= nota_minima_aprobacion` (0,70 en el JSON). Con 3 preguntas, 2/3 = 0,67 **no** aprueba: hacen falta 3/3.
- Para rendir la evaluación hay que completar las 3 lecciones; si no → 409 `LECCIONES_PENDIENTES`.
- Niveles por puntos totales: BRONCE ≥ 0, PLATA ≥ 150, ORO ≥ 300.
- Insignias: `PRIMER_CURSO` (1 curso), `CONSTANTE` (2 cursos), `EXPERTO_FINANCIERO` (3 cursos), `RACHA_3_DIAS` (actividad en 3 días distintos; el día se inyecta con el parámetro `fecha`).
- Al **aprobar un curso por primera vez** se publica `CursoCompletado` con `bonificacion_tasa_pp = 0.1`, `cursos_completados_total` y `nivel_alcanzado`. Repetir el curso no publica de nuevo.
- Beneficio máximo: 3 cursos (0,3 pp). Scoring y cobranza aplican el efecto.

## API
| Método y ruta | Entrada | Salida |
|---|---|---|
| `GET /v1/cursos` | — | lista sin las respuestas correctas |
| `GET /v1/cursos/{curso_id}` | — | detalle (lecciones y preguntas sin `correcta`) |
| `POST /v1/cursos/{curso_id}/lecciones/{n}/completar` | `{"documento_numero", "fecha"?}` | `{"puntos_totales", "nivel", "lecciones_completadas"}` |
| `POST /v1/cursos/{curso_id}/evaluacion` | `{"documento_numero", "respuestas": [int, int, int], "fecha"?}` | `{"aprobado", "nota", "puntos_totales", "nivel", "insignias", "evento_publicado"}` |
| `GET /v1/estudiantes/{doc}/progreso` | — | puntos, nivel, insignias, cursos completados, bonificación acumulada |
| `GET /v1/ranking?limite=10` | — | tabla de líderes (gamificación) |
| `GET /academia` | — | página HTML: catálogo, lecciones, quiz con feedback, barra de progreso, nivel e insignias |

## Pruebas obligatorias
- [ ] Unit: puntos (3 lecciones + aprobar = 80); nivel con 150 → PLATA; 2/3 no aprueba; 3/3 aprueba; insignias.
- [ ] Unit: no se puede rendir sin completar las lecciones.
- [ ] Integración: FABIO completa CUR-001 (3 lecciones + respuestas `[2, 1, 0]`) → se publica 1 `CursoCompletado` válido con `cursos_completados_total = 1`; repetir no publica otro.
- [ ] Integración: `GET /v1/ranking` ordena por puntos.
- [ ] Contrato: el evento pasa `validar_evento`.
