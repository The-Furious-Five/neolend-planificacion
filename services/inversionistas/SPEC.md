# SPEC: servicio `inversionistas` (P4 Franco), puerto 8006, paquete `inversionistas`

**MVP 3 (inciso VI):** portal **en tiempo real** para ~50 fondos (5 en la demo, `contracts/datos-prueba/fondos.json`) con **TIR, morosidad por segmento, flujo de caja proyectado y exposición al riesgo**.
Es un **modelo de lectura** (CQRS) alimentado **solo por eventos**: no llama a otros servicios.

## 1. Proyección (consumidor `POST /v1/eventos/entrantes`, idempotente)
Tablas: `creditos` (credito_id, documento, segmento JSON, banda, puntaje, pd, monto, tasa, plazo, estado, fondo_id, desembolsado_en), `cuotas` (credito_id, numero, vence_en, cuota, capital, interes, pagada, dias_mora), `pagos`, `eventos_procesados`.
| Evento | Efecto |
|---|---|
| `CreditoAprobado` | crea el crédito (`APROBADO`) y **asigna un fondo**: entre los fondos cuyo `apetito` incluye la banda, el de **menor exposición actual**; si hay empate, el de menor `fondo_id` |
| `DesembolsoRealizado` / `DesembolsoFallido` | estado `VIGENTE` (con fecha) / `NO_DESEMBOLSADO` |
| `CronogramaGenerado` | reemplaza las cuotas pendientes del crédito |
| `PagoRegistrado` | marca las cuotas cubiertas y registra el flujo real |
| `CuotaVencida` | `dias_mora` de la cuota y estado `EN_MORA` |
| `CreditoReestructurado` / `AcuerdoPagoCreado` | estado `REESTRUCTURADO` / `EN_ACUERDO` |
Tras cada evento procesado se **notifica a los clientes SSE**.

## 2. Métricas (`dominio.py`, funciones puras)
- `cartera_vigente_usd` = capital pendiente de los créditos `VIGENTE`, `EN_MORA`, `REESTRUCTURADO` y `EN_ACUERDO`.
- **TIR proyectada** (`tir_proyectada_anual`): flujos mensuales agregados de la cartera = −desembolsos (mes 0 de cada crédito) + cuotas programadas. TIR mensual por **bisección** en [−0,99, 1,0] con tolerancia 1e-7; anual = `(1+m)^12 − 1`. Para un solo crédito de 300 a 2 % en 6 cuotas de 53,56, la TIR mensual es ≈ 0,0200 y la anual ≈ 0,2682.
- **TIR ajustada por mora**: igual, pero las cuotas de créditos con mora > 90 días cuentan como 0.
- **Morosidad**: `PAR30 = capital de créditos con alguna cuota con mora > 30 días / cartera vigente`; además, por segmento: `banda`, `zona`, `genero`, `rango_edad` y `canal`. Devuelve `{segmento: {valor: {"cartera_usd", "par30", "creditos"}}}`.
- **Flujo de caja proyectado**: los próximos 12 meses (`YYYY-MM`) con la suma de cuotas pendientes × `(1 − pd)` del crédito.
- **Exposición**: capital por banda; `perdida_esperada_usd = Σ capital × pd × LGD` con **LGD = 0,60**; `concentracion_top10` = capital de los 10 mayores deudores / cartera.
- Por fondo: las mismas métricas filtradas por `fondo_id`.

## 3. API
| Ruta | Descripción |
|---|---|
| `GET /v1/metricas` | esquema `inversionistas.metricas.respuesta` (cartera completa) |
| `GET /v1/fondos` | fondos con su exposición y capital disponible |
| `GET /v1/fondos/{fondo_id}/metricas` | métricas del fondo |
| `GET /v1/stream` | **Server-Sent Events**: `event: metricas` + `data: <json>` en cada cambio (y un latido cada 15 s) |
| `GET /portal` | página HTML: tarjetas KPI (cartera, TIR, PAR30, pérdida esperada), tabla de mora por segmento, barras del flujo proyectado (divs o `<canvas>` sin librerías) y selector de fondo; se actualiza con `EventSource('/v1/stream')` |

## Pruebas obligatorias
- [ ] Unit: TIR de un crédito simple (≈ 0,02 mensual, ±1e-4); la TIR con flujos todos positivos devuelve `None`.
- [ ] Unit: PAR30 con 2 créditos (uno con mora de 40 días) = su participación en la cartera.
- [ ] Unit: asignación de fondo por apetito y menor exposición (banda C → solo FON-03 o FON-04).
- [ ] Unit: pérdida esperada = capital × pd × 0,6.
- [ ] Integración: reproducir en orden los ejemplos `CreditoAprobado` → `DesembolsoRealizado` → `CronogramaGenerado` → `PagoRegistrado` y verificar las métricas; reenviar un evento no duplica nada.
- [ ] Integración: `GET /v1/stream` emite al menos un `event: metricas` (usar el cliente de streaming de TestClient con timeout).
- [ ] Contrato: `GET /v1/metricas` pasa `validar("inversionistas.metricas.respuesta", ...)`.
