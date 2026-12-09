# Estado de Franco (P4)

> **Cambio de paquetes:** Jhon ejecuta P4 (este archivo) y Franco ejecuta P1 (`JHON.md`).

> Solo Franco (o su agente) edita este archivo. Actualízalo en cada checkpoint.

- [x] Preparación (entorno y primer push; `doctor.py` no corre en Python 3.10, ver abajo)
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
- [x] Mi lista de la sección 8 (hora: 20:44, hecha por Jhon): sin bugs
  - Red de fraude probada con ELENA, CARLA y ANA con el mismo celular (la tercera queda en revisión). La app rellena el celular al elegir la persona: hay que cambiarlo después.
  - La mora del punto 6 se generó por API (`evaluar-cartera`, fecha de corte 2027-02-12); Jhon revisó el resultado en el portal.
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): fraude 47 passed · inversionistas 35 passed (E2E pendientes: falta `solicitudes` en main)
- CP2 (20:25): E2E del MVP 3 **5/5** con todos los servicios reales. Total en el PC de Jhon (Windows): 21/24; fallan 2 del MVP 2 por `ReadTimeout` (en el CI no fallan) y `test_mvp4_auditoria_independiente_de_punta_a_punta` (P5, ya reportada)
- Capturas (20:24): E-3.1 a E-3.4 y E-6.2, tomadas sobre `main` con scoring real. Casos creados por API; la mora de E-3.3 sale de `evaluar-cartera` con fecha de corte 2027-02-12
- CP3 (20:45):

## Bloqueos o diferencias con la SPEC o los diagramas
- Entorno: `tools/doctor.py` da SyntaxError en Python 3.10 (línea 34) y pytest 9.2.0 falla con 3.10.0; se usó `pytest==8.3.4`.
- fraude: si el registro de identidad no responde, `POST /v1/verificaciones` devuelve **503** (nunca LIMPIO). P1 debe manejarlo.
- fraude A2: el índice usa una cota exacta además de las cubetas vecinas, para no perder coincidencias. Demo con `FRAUDE_SINTETICAS=0`.
- inversionistas A6: los límites (25 % banda C, 5 % por deudor) se miden sobre el capital comprometido del fondo; sobre la cartera sería imposible asignar el primer crédito.
- inversionistas: entre `DesembolsoRealizado` y `CronogramaGenerado` se usa un cronograma provisional.
- inversionistas: los abonos parciales no bajan la cartera hasta cubrir una cuota completa.
