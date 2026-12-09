# [P0] E2E de auditoría: la firma de scoring del ScoreCalculado sintético ya no es válida con el scoring real
- Servicio: auditoria (E2E `tests/e2e/test_mvp4_auditoria.py`)   Dueño: Juanjo (P5)   Reporta: Franco (desarrolla P1)   Hora: 20:09
- Pasos para reproducir:
  1. Checkout limpio de `main` (a partir de `d123823`, que trae `POST /v1/evaluaciones` y `GET /v1/claves-publicas` de scoring) y `python tools/test_all.py --e2e`.
  2. O bien: `python tools/run_all.py` y `pytest tests/e2e/test_mvp4_auditoria.py -k punta`.
- Esperado: `traza["dictamen"]["firma_scoring_valida"] is True` (línea 77).
- Obtenido: `assert False is True`. Antes de que existiera la API de scoring la prueba pasaba.
- Causa: la prueba re-firma el `ScoreCalculado` sintético con la semilla de `contracts/firma/vector_prueba.json` (`clave_id = scoring-prueba-1`).
  Auditoría (`adaptadores.py`, `obtener()`) usa la clave del vector **solo si scoring no responde**. Ahora scoring responde y publica
  únicamente `scoring-region-a-1`, así que esa firma no se puede verificar. El comportamiento de auditoría es correcto (no debe confiar en la clave
  de prueba si existe la real); lo que quedó desactualizado es la prueba.
- Propuesta (sin debilitar la verificación): si scoring está disponible, obtener una evaluación firmada de verdad con
  `POST /v1/evaluaciones` (documento `10000001`, la misma `solicitud_id` de la correlación) y usar esa respuesta como `datos` del
  `ScoreCalculado` sintético; re-firmar con el vector solo cuando scoring no esté levantado.
- Resultado con todo real (rama `feature/franco-p1` = `main` + P1, Python 3.12): **23/24 E2E**; esta es la única que falla.
- Estado: **RESUELTO (20:40, P5).** `tests/e2e/test_mvp4_auditoria.py` ahora pide una evaluación firmada
  a `POST /v1/evaluaciones` cuando scoring responde y omite el `ScoreCalculado` sintético; solo re-firma con
  `contracts/firma/vector_prueba.json` si scoring no está levantado. Verificado con todo el sistema real:
  `tests/e2e/test_mvp4_auditoria.py .. 2 passed`.
