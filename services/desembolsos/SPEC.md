# SPEC: servicio `desembolsos` (P3 Alvaro), puerto 8004, paquete `desembolsos`

**MVP 2 (inciso IV):** desembolso **multicanal** (billeteras, cuentas bancarias y corresponsales con retiro en efectivo).

## Flujo
1. Consumidor `POST /v1/eventos/entrantes` recibe `CreditoAprobado` (idempotente por `evento_id` **y** por `credito_id`: **nunca** se desembolsa dos veces el mismo crédito).
2. Crea `Desembolso` (`DES-...`, estado `PENDIENTE`) con el canal de `canal_desembolso`. El número de cuenta se guarda **cifrado** con `CifradorAES` (AES-256-GCM).
3. Ejecuta el riel según el canal (adaptadores `fake` y `http`, ver `contracts/apis/simulador.md`):
   - `BILLETERA` → `POST /v1/rieles/billetera/transferencias`
   - `BANCO` → `POST /v1/rieles/banco/transferencias`
   - `CORRESPONSAL` → `POST /v1/rieles/corresponsal/ordenes-retiro` (devuelve `codigo_retiro` de 6 dígitos, válido 72 h)
   - `idempotency_key = credito_id` en todas las llamadas.
4. Reintentos: **3 intentos** por canal con espera de 0,5 s, 1 s y 2 s (inyectable; 0 en pruebas). Si el canal principal falla 3 veces → **canal de respaldo**: BILLETERA → CORRESPONSAL; BANCO → BILLETERA (con la misma cuenta) → CORRESPONSAL; CORRESPONSAL → sin respaldo.
5. Éxito → estado `COMPLETADO` y se publica `DesembolsoRealizado` (`uso_canal_respaldo` true/false, `intentos` totales). Fallo total → `FALLIDO` y se publica `DesembolsoFallido`.
6. Fake: una cuenta que contiene `FALLA` siempre falla (para probar el respaldo).

## API
| Método y ruta | Descripción |
|---|---|
| `GET /v1/desembolsos/{id}` | detalle (la cuenta se muestra enmascarada, `****0001`) |
| `GET /v1/desembolsos?credito_id=&estado=` | lista `[{"desembolso_id", "credito_id", "canal", "proveedor", "estado", "monto_usd", "codigo_retiro", "intentos", "uso_canal_respaldo"}]` (estados: `PENDIENTE`, `PROCESANDO`, `COMPLETADO`, `FALLIDO`, `RETIRADO`) |
| `POST /v1/desembolsos/{id}/reintentar` | reintenta un `FALLIDO` (409 si ya está `COMPLETADO`) |
| `POST /v1/corresponsales/retiros/confirmar` | `{"codigo_retiro", "corresponsal_id"}` → marca `RETIRADO` (404 si el código no existe, 409 si ya fue retirado o venció) |
| `GET /v1/canales` | estado por canal: intentos, éxitos y fallos (evidencia) |
| `GET /salud` | — |

## Pruebas obligatorias
- [ ] Unit: selección de canal y de canal de respaldo; política de reintentos (3 por canal); enmascarado de cuenta.
- [ ] Integración: `ejemplo("CreditoAprobado")` → 1 `DesembolsoRealizado` por BILLETERA; reenviar el mismo evento → no hay segundo desembolso.
- [ ] Integración: cuenta `FALLA-1` en BILLETERA → respaldo CORRESPONSAL con `codigo_retiro` y `uso_canal_respaldo: true`.
- [ ] Integración: CORRESPONSAL con cuenta `FALLA` → `DesembolsoFallido`.
- [ ] Integración: confirmar el retiro con el código correcto → `RETIRADO`; repetir → 409.
- [ ] Contrato: eventos válidos.
