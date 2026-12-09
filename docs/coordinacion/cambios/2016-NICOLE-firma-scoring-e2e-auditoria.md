# Firma de scoring en la E2E independiente de auditoría (de Nicole, P2, para P4 Auditoría y P5 Integración)

## Problema
`tests/e2e/test_mvp4_auditoria.py::test_mvp4_auditoria_independiente_de_punta_a_punta` falla con el sistema completo
(`python tools/test_all.py --e2e`: 23 passed, 1 failed) en `assert traza["dictamen"]["firma_scoring_valida"] is True`.

Causa: la prueba re-firma el `ScoreCalculado` con la **semilla pública** de `contracts/firma/vector_prueba.json`
(`clave_id = scoring-prueba-1`). Auditoría (`services/auditoria/auditoria/adaptadores.py`, `ClienteClavesScoring.obtener`)
solo usa esa clave de prueba como respaldo **cuando scoring no responde**. Ahora que scoring está levantado, auditoría toma
únicamente las claves de `GET :8002/v1/claves-publicas` (`scoring-region-a-1`) y la firma de prueba queda inválida.
Antes pasaba solo porque scoring todavía no existía.

El flujo real sí funciona: `tests/e2e/test_mvp4.py` (firma real de scoring verificada por auditoría) pasa.

## Lo que NO se debe hacer
Que scoring publique también `scoring-prueba-1` en `/v1/claves-publicas`: su semilla privada es pública, así que cualquiera
podría falsificar evaluaciones "firmadas por scoring" y auditoría las aceptaría (lo prohíbe `vector_prueba.json`).

## Propuestas (elegir una)
1. **P5 (recomendada, sin tocar servicios):** en `_refirmar_scoring`, si existe la clave real de scoring
   `services/scoring/data/claves/scoring_ed25519.key`, firmar con
   `Firmador.desde_archivo(ruta, "scoring-region-a-1")` (con `REGION` distinta, `scoring-<region>-1`); si no existe,
   seguir con el vector de prueba.
2. **P4:** aceptar además la clave del vector de prueba solo si una variable explícita lo permite
   (p. ej. `AUDITORIA_ACEPTAR_CLAVE_PRUEBA=true`, apagada por defecto y nunca en producción), y activarla en la E2E.
