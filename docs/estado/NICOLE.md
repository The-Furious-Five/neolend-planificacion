# Estado de Nicole (P2)

> Solo Nicole (o su agente) edita este archivo. Actualízalo en cada checkpoint.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)**: modelo de referencia vs resultados_esperados (8×v1/v2×0/1 curso) + propiedad SHAP + adaptadores fake (74 passed)
- [x] T2 **(OBLIGATORIA)**: resiliencia.py (CB con reloj inyectable, RateLimiter 9/s, caché 24 h/30 d con single-flight, bulkhead, timeout) + parser/cliente SOAP (97 passed)
- [x] T3 **(OBLIGATORIA)**: POST /v1/evaluaciones (fuentes en paralelo, firma Ed25519, SQLite, ScoreCalculado), GET /v1/evaluaciones/{id}, /v1/claves-publicas, /v1/dependencias. ANA 792 A, GABRIELA 643 degradada, contrato OK (120 passed)
- [x] T4 **(OBLIGATORIA)**: blue/green (registro_modelos.py con smoke test de 8 personas, /v1/modelos, /desplegar, /activar, /rollback, ModeloActivado). 20 evaluaciones concurrentes durante el cambio: 0 errores (132 passed)
- [x] T5: consumidor CursoCompletado (tabla cursos, idempotente por evento_id, total no retrocede) -> cursos_educacion. FABIO v2: 590 C -> 624 B con 1 curso (138 passed)
- [x] T6 **(sesión B, en paralelo desde las 19:15)**: educacion completo (catálogo, lecciones, quiz, puntos, niveles, insignias, ranking, /academia, CursoCompletado con outbox) `25 passed`

## Nivel avanzado
- [ ] A1
- [ ] A2
- [ ] A3
- [ ] A4
- [ ] A5
- [ ] A6
- [ ] A7

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: __:__)
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): T1+T2 scoring `97 passed`
- CP2 (20:25): T1–T5 scoring `138 passed`
- CP3 (20:45):

## Bloqueos o diferencias con la SPEC o los diagramas
- (ninguno)
