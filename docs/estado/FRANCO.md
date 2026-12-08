# Estado de Franco (P4)

> **Cambio de paquetes:** Jhon ejecuta P4 (este archivo) y Franco ejecuta P1 (`JHON.md`).

> Solo Franco (o su agente) edita este archivo. Actualízalo en cada checkpoint.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)**
- [x] T2 **(OBLIGATORIA)**
- [x] T3
- [x] T4 **(OBLIGATORIA, sesión B)**
- [x] T5 **(OBLIGATORIA)**
- [x] T6 **(OBLIGATORIA para capturas)**
- [x] T7

## Nivel avanzado
- [x] A1
- [x] A2
- [x] A3
- [x] A4
- [x] A5
- [x] A6
- [x] A7

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: __:__)
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): fraude 47 passed · inversionistas 35 passed (E2E pendientes: falta `solicitudes` en main)
- CP2 (20:25):
- CP3 (20:45):

## Bloqueos o diferencias con la SPEC o los diagramas
- Entorno: `tools/doctor.py` da SyntaxError en Python 3.10 (línea 34) y pytest 9.2.0 falla con 3.10.0; se usó `pytest==8.3.4`.
- fraude: si el registro de identidad no responde, `POST /v1/verificaciones` devuelve **503** (nunca LIMPIO). P1 debe manejarlo.
- fraude A2: el índice usa una cota exacta además de las cubetas vecinas, para no perder coincidencias. Demo con `FRAUDE_SINTETICAS=0`.
- inversionistas A6: los límites (25 % banda C, 5 % por deudor) se miden sobre el capital comprometido del fondo; sobre la cartera sería imposible asignar el primer crédito.
- inversionistas: entre `DesembolsoRealizado` y `CronogramaGenerado` se usa un cronograma provisional.
- inversionistas: los abonos parciales no bajan la cartera hasta cubrir una cuota completa.
