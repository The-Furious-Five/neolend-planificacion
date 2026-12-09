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
- [x] Mi lista de la sección 8 (hora: 19:47) — ejecutada con Claude en Chrome a pedido de Alvaro, contra `run_all` (cobranza en modo fake porque P1 aún no está en main; `CreditoAprobado` inyectados en el bus)
  1. ANA → `COMPLETADO` por BILLETERA, cuenta `****0001` ✓ (la app de 8001 queda pendiente de P1)
  2. ELENA → código de 6 dígitos; código equivocado 404 `CODIGO_NO_ENCONTRADO`, correcto `RETIRADO`, repetido 409 ✓
  3. `FALLA-1` → CORRESPONSAL con código, `uso_canal_respaldo`, 4 intentos, un solo desembolso ✓
  4. ANA: 6 cuotas (5 × 53,56 + 53,55), capital 300,00, cada 30 días desde 2027-01-07 ✓
  5. Viaje en el tiempo −3/0/+1/+7/+15/+30 sin duplicados ✓ (mensajes leídos en `GET /v1/recordatorios`; en fake no llegan al simulador)
  6. Pago de la cuota 1 con moratorio (55,17 = 1,61 + 6,00 + 47,56) → saldo 252,44 y sin nuevos recordatorios de la cuota 1 ✓
  7. Acuerdo 17,85 + 17,85 + 17,86 = 53,56 ✓; reestructura a 9 cuotas de 30,93 (capital 252,44) ✓; segunda → 409 ✓
  8. Buró 2026-12 con acuse y solo `{credito_id, documento_numero, saldo, dias_mora_max, estado}` ✓
  Bugs encontrados y corregidos: faltaban `pagada`/`dias_mora` en `GET /v1/prestamos/{id}` (SPEC v1.4); `POST` de pagos/reestructuraciones/buró devolvían 201 y la E2E exige 200; montos "53.56 USD" → "USD 53,56"; "¡Gracias por tu confianza!" en avisos de mora; el reporte a buró exponía la ruta absoluta del archivo en el servidor.
- [ ] Prueba cruzada recibida y bugs resueltos

## Resultado de pruebas (pega la última línea)
- CP1 (19:50): desembolsos 50 passed · cobranza 51 passed
- CP2 (20:25): tools/test_all.py → TODO EN VERDE (desembolsos 50, cobranza 51)
- CP3 (21:10): desembolsos 50 passed · cobranza 53 passed (TODO EN VERDE). E2E 20:56: MVP2 2/4 (desembolso billetera/cronograma y corresponsal OK; pago-recordatorios-reestructura y buró con ReadTimeout) → causa corregida en 37e16af (cliente HTTP reutilizado en cobranza: ~0,7 s → ~1,4 ms por llamada; evaluar-cartera con toda la cartera en 2,7 s sin red). E2E no se volvió a correr por tiempo.

## Bloqueos o diferencias con la SPEC o los diagramas
- Desembolsos: el callback/consulta del banco (A1) coincide con `plataforma/simulador` (v1.3); falta probarlo con el sistema levantado.
- Desembolsos: el respaldo CORRESPONSAL emite el retiro a nombre del documento (no de la cuenta que falló) para que FALLA-1 funcione.
- Desembolsos: `intentos` suma todos los canales (FALLA-1 → 4); límite diario no reserva monto (carrera posible, marcado `ponytail:`).
- Cobranza ANA: 5 cuotas de 53,56 + la 6.ª de 53,55 (ajusta el residuo; capital 300,00).
- Cobranza en modo fake: todos los créditos salen con tasa 0,02, plazo 6, documento de ANA y banda A; en modo http consulta `GET {SOLICITUDES_URL}/v1/solicitudes/{id}` (depende de P1).
- Cobranza A7: el hash del archivo posicional no tiene campo en `ReporteBuroGenerado`; se expone en `GET /v1/reportes/buro/{id}/posicional` (cabecera `X-SHA256`).
- Cobranza: reestructuración y bonificación no recalculan cuotas con pago parcial; el reporte a buró usa el saldo actual (marcado `ponytail:`).
- E2E MVP2 (`tests/e2e/test_mvp2.py`) pendientes: requieren solicitudes (P1) implementado.
- Cobranza publica el outbox dentro del lock y cada publicación al bus tarda unos 2,5 s en esta máquina (`localhost` resuelve primero IPv6): una evaluación con muchos eventos tarda más de 20 s. Mitigación: usar `127.0.0.1` en las URLs.
- Reestructuración: las cuotas nuevas siguen la numeración (6 → 7..15); un acuerdo previo queda sobre cuotas reemplazadas.
- Buró: `estado` es el actual y `dias_mora_max` es del período (puede salir `EN_MORA` con 0 días).
- Evidencias: E-2.1 y E-2.2 en `docs/entregable/capturas/` (sistema real, Claude en Chrome). E-2.3 a E-2.6 pendientes por tiempo (los flujos se verificaron a mano en las pruebas manuales 4–8).
- Cobranza: un `DesembolsoRealizado` cuya solicitud no existe (404) ahora responde 422 → DLQ; antes 503 eterno bloqueaba la cola en orden del bus.
