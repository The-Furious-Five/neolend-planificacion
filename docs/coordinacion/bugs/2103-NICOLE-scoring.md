# [P2] Swagger de /v1/modelos/desplegar, /activar y /rollback no muestra el formato del cuerpo
- Servicio: scoring   Dueño: Nicole   Reporta: Nicole   Hora: 21:03
- Pasos para reproducir:
  1. Abrir http://localhost:8002/docs.
  2. Abrir `POST /v1/modelos/desplegar` (o `/activar`, o `/rollback`) y pulsar **Try it out**.
- Esperado: un ejemplo listo para usar, como ya tiene `POST /v1/evaluaciones`: `{"version": "v2"}` para desplegar, `{"color": "GREEN", "activado_por": "...", "motivo": "..."}` para activar y `{}` para rollback, y la lista de valores válidos.
- Obtenido: el cuerpo de ejemplo es `{"additionalProp1": {}}`. Quien hace la prueba manual 4 o la demo blue/green (E-1.7) no sabe qué enviar sin leer `services/scoring/SPEC.md`. No rompe nada: si se envía el JSON correcto, todo funciona (prueba manual 4: 1037 evaluaciones con 0 errores durante la activación y el rollback).
- Propuesta: `Body(..., openapi_examples=...)` en esos tres endpoints, igual que en `POST /v1/evaluaciones`.
- Estado: ABIERTO
