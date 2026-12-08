# Estado de Alvaro (P3)

> Solo Alvaro (o su agente) edita este archivo. Actualízalo en cada checkpoint.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)**
- [x] T2 **(OBLIGATORIA)**
- [x] T3
- [ ] T4 **(OBLIGATORIA, sesión B)**
- [ ] T5 **(OBLIGATORIA)**
- [ ] T6 **(OBLIGATORIA)**
- [ ] T7
- [ ] T8

## Nivel avanzado
- [x] A1
- [x] A2
- [ ] A3 (desembolsos hecho; cobranza en curso)
- [ ] A4
- [ ] A5
- [ ] A6
- [ ] A7

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: __:__)
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): desembolsos 50 passed
- CP2 (20:25):
- CP3 (20:45):

## Bloqueos o diferencias con la SPEC o los diagramas
- Desembolsos: `plataforma/simulador` no existe en el repo; el modo http (y el callback/consulta de A1) sigue `contracts/apis/simulador.md` con supuestos, sin probar contra el simulador real.
- Desembolsos: el respaldo CORRESPONSAL emite el retiro a nombre del documento (no de la cuenta que falló) para que FALLA-1 funcione.
- Desembolsos: `intentos` suma todos los canales (FALLA-1 → 4); límite diario no reserva monto (carrera posible, marcado `ponytail:`).
