# Estado de Alvaro (P3)

> Solo Alvaro (o su agente) edita este archivo. Actualízalo en cada checkpoint.

- [x] Preparación (doctor en verde, primer push)
- [x] T1 **(OBLIGATORIA)**
- [x] T2 **(OBLIGATORIA)**
- [x] T3
- [x] T4 **(OBLIGATORIA, sesión B)**
- [x] T5 **(OBLIGATORIA)**
- [x] T6 **(OBLIGATORIA)**
- [x] T7
- [x] T8

## Nivel avanzado
- [x] A1
- [x] A2
- [x] A3 (desembolsos y cobranza)
- [x] A4
- [x] A5
- [x] A6
- [x] A7

## Pruebas manuales
- [ ] Mi lista de la sección 8 (hora: __:__)
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): desembolsos 50 passed · cobranza 51 passed
- CP2 (20:25): tools/test_all.py → TODO EN VERDE (desembolsos 50, cobranza 51)
- CP3 (20:45):

## Bloqueos o diferencias con la SPEC o los diagramas
- Desembolsos: el callback/consulta del banco (A1) coincide con `plataforma/simulador` (v1.3); falta probarlo con el sistema levantado.
- Desembolsos: el respaldo CORRESPONSAL emite el retiro a nombre del documento (no de la cuenta que falló) para que FALLA-1 funcione.
- Desembolsos: `intentos` suma todos los canales (FALLA-1 → 4); límite diario no reserva monto (carrera posible, marcado `ponytail:`).
- Cobranza ANA: 5 cuotas de 53,56 + la 6.ª de 53,55 (ajusta el residuo; capital 300,00).
- Cobranza en modo fake: todos los créditos salen con tasa 0,02, plazo 6, documento de ANA y banda A; en modo http consulta `GET {SOLICITUDES_URL}/v1/solicitudes/{id}` (depende de P1).
- Cobranza A7: el hash del archivo posicional no tiene campo en `ReporteBuroGenerado`; se expone en `GET /v1/reportes/buro/{id}/posicional` (cabecera `X-SHA256`).
- Cobranza: reestructuración y bonificación no recalculan cuotas con pago parcial; el reporte a buró usa el saldo actual (marcado `ponytail:`).
- E2E MVP2 (`tests/e2e/test_mvp2.py`) pendientes: requieren solicitudes (P1) implementado.
