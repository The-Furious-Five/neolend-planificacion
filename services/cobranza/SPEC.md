# SPEC: servicio `cobranza` (P3 Alvaro), puerto 8005, paquete `cobranza`

**MVP 2 (inciso V):** ciclo de vida completo: cronograma, pagos, **recordatorios WhatsApp/SMS/email**, **acuerdos de pago**, **reestructuraciones** y **reporte a burós**.

## 1. Cronograma (al consumir `DesembolsoRealizado`)
- Datos del crédito: el evento trae `credito_id` y `monto_usd`. La tasa y el plazo **no** vienen en `DesembolsoRealizado`; obténlos con `GET {SOLICITUDES_URL}/v1/solicitudes/{solicitud_id}` (`tasa_mensual`, `plazo_meses`, `documento_numero`). En modo `fake` (pruebas), usa tasa 0,02 y plazo 6.
- Sistema **francés**: `cuota = cuota_francesa(monto, tasa, plazo)`. Para cada mes: `interes = round(saldo * tasa, 2)`, `capital = round(cuota - interes, 2)`; la **última cuota** ajusta el residuo (`capital = saldo`).
- Vencimientos: cada **30 días** desde la fecha del desembolso (`vence_en = fecha_desembolso + 30*n` días).
- Publica `CronogramaGenerado` (motivo `DESEMBOLSO`). Ejemplo de ANA: 300 USD, 2 %, 6 cuotas de 53,56 (la 6.ª ajusta el residuo).

## 2. Pagos `POST /v1/pagos`
`{"credito_id", "monto_usd", "canal_pago", "fecha"}` → aplica a las cuotas más antiguas pendientes (cubre la cuota completa; el excedente queda como abono a la siguiente). Publica `PagoRegistrado` (`cuotas_cubiertas`, `saldo_pendiente_usd`, `dias_mora_al_pagar`, `credito_cancelado`). Si el saldo llega a 0 → estado `CANCELADO`.

## 3. Motor de cobranza `POST /v1/procesos/evaluar-cartera {"fecha_corte": "YYYY-MM-DD"}`
Simula el proceso diario (la fecha se inyecta, lo que permite "viajar en el tiempo" en la demo):
- Para cada cuota pendiente calcula `dias = fecha_corte - vence_en`.
- **Recordatorios** (una sola vez por cuota y regla; tabla `recordatorios_enviados`):
  | Días respecto al vencimiento | Canal | Plantilla |
  |---|---|---|
  | -3 | WHATSAPP | `PREVENTIVO_3_DIAS` |
  | 0 | SMS | `VENCE_HOY` |
  | +1 | WHATSAPP y EMAIL | `MORA_TEMPRANA` |
  | +7 | SMS | `MORA_7_DIAS` |
  | +15 | EMAIL | `AVISO_FORMAL` |
  | +30 | EMAIL | `PRE_REPORTE_BURO` |
  La regla se dispara si `dias >= umbral` y aún no se envió (así un salto de fecha no pierde recordatorios). Se envían con `POST /v1/notificaciones/{canal}` del simulador (o fake) y se publica `RecordatorioEnviado`.
- **Mora**: si `dias > 0` → publica `CuotaVencida` una vez por cuota y **tramo** (`1-30`, `31-60`, `61-90`, `90+`); el préstamo pasa a `EN_MORA`.
- Respuesta: `{"cuotas_vencidas", "recordatorios_enviados", "prestamos_en_mora"}`.

## 4. Acuerdos y reestructuración
- `POST /v1/acuerdos-pago {"credito_id", "numero_cuotas" (1-12), "primera_fecha"}` → divide **el monto vencido** en N pagos mensuales; publica `AcuerdoPagoCreado`; préstamo `EN_ACUERDO`. 409 si no hay monto vencido.
- `POST /v1/reestructuraciones {"credito_id", "plazo_nuevo", "tasa_nueva"?, "motivo"}` → recalcula el cronograma del **saldo de capital pendiente** desde la próxima cuota; publica `CreditoReestructurado` + `CronogramaGenerado` (motivo `REESTRUCTURACION`). Máximo 1 reestructuración por crédito (si hay otra → 409).

## 5. Bonificación por educación (consumir `CursoCompletado`)
Para los créditos **activos** del documento: `tasa_nueva = max(0.015, tasa - 0.001)` (por curso, como máximo 3 en total). Recalcula las cuotas **pendientes** (mismo plazo restante), publica `BonificacionTasaAplicada` + `CronogramaGenerado` (motivo `BONIFICACION_TASA`).

## 6. Reporte a burós `POST /v1/reportes/buro {"periodo": "YYYY-MM"}`
Genera los registros `{credito_id, documento_numero, saldo, dias_mora_max, estado}`, calcula el hash SHA-256 del JSON canónico, lo envía a `POST /v1/buro/reportes` del simulador y publica `ReporteBuroGenerado` (con `acuse_buro`).

## 7. API de consulta
`GET /v1/prestamos/{credito_id}` → `{"credito_id", "documento_numero", "estado", "tasa_mensual", "saldo_capital_usd", "cuotas": [{"numero", "vence_en", "capital", "interes", "cuota", "saldo_despues", "pagada", "dias_mora"}]}` (404 si no existe) · `GET /v1/prestamos?estado=EN_MORA` · `GET /v1/recordatorios?credito_id=` · `GET /salud`.

## Pruebas obligatorias
- [ ] Unit: el cronograma de ANA suma un capital de 300,00 y las 6 cuotas valen 53,56 (la última ajusta); los intereses son decrecientes.
- [ ] Unit: reglas de recordatorio para días -3, 0, 1, 7, 15 y 30; un salto de -5 a +8 envía -3, 0, +1 y +7, y ninguno dos veces.
- [ ] Unit: tramos de mora; la división del acuerdo suma exactamente el vencido; la bonificación respeta el mínimo de 0,015.
- [ ] Integración: `DesembolsoRealizado` (ejemplo) → `CronogramaGenerado` válido; pagar 53,56 → cuota 1 cubierta.
- [ ] Integración: `evaluar-cartera` con una fecha 10 días después del vencimiento → `CuotaVencida` y recordatorios publicados; volver a correrlo no duplica.
- [ ] Integración: reestructurar → nuevo cronograma; segunda vez → 409.
- [ ] Integración: reporte de buró → evento con un hash de 64 caracteres hexadecimales.
- [ ] Contrato: todos los eventos son válidos.
