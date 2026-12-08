# Asignación de trabajo

## Método
Se definieron 5 paquetes balanceados por esfuerzo y luego se asignaron **al azar** con:
```python
import random; n=['Nicole','Franco','Alvaro','Jhon','Juanjo']; random.seed(20261208); random.shuffle(n)  # P1..P5
```
Resultado: P1 Jhon, P2 Nicole, P3 Alvaro, P4 Franco, P5 Juanjo.

## Paquetes
| Paquete | Persona | Carpetas que puede tocar | Publica eventos | Consume eventos | Llamadas síncronas |
|---|---|---|---|---|---|
| P1 | Jhon | `services/solicitudes/` | `SolicitudRecibida`, `DecisionCreditoTomada`, `CreditoAprobado` | `CursoCompletado`, `DesembolsoRealizado`, `DesembolsoFallido` | → fraude `POST /v1/verificaciones`, → scoring `POST /v1/evaluaciones`, → simulador OCR |
| P2 | Nicole | `services/scoring/`, `services/educacion/` | `ScoreCalculado`, `ModeloActivado`, `CursoCompletado` | `CursoCompletado` (scoring) | → simulador: buró SOAP, servicios públicos, billeteras, e-commerce |
| P3 | Alvaro | `services/desembolsos/`, `services/cobranza/` | `DesembolsoRealizado`, `DesembolsoFallido`, `CronogramaGenerado`, `PagoRegistrado`, `CuotaVencida`, `RecordatorioEnviado`, `AcuerdoPagoCreado`, `CreditoReestructurado`, `ReporteBuroGenerado`, `BonificacionTasaAplicada` | `CreditoAprobado`, `DesembolsoRealizado`, `CursoCompletado` | → simulador: rieles de pago, notificaciones, buró (reporte) |
| P4 | Franco | `services/fraude/`, `services/inversionistas/` | `FraudeEvaluado` | cartera: `CreditoAprobado`, `DesembolsoRealizado`, `DesembolsoFallido`, `CronogramaGenerado`, `PagoRegistrado`, `CuotaVencida`, `CreditoReestructurado`, `AcuerdoPagoCreado` | → simulador: biometría |
| P5 | Juanjo | `services/auditoria/`, `tests/e2e/`, `docs/entregable/`, `tools/` (solo agregar) | — | **todos** (`*`) | → scoring `GET /v1/claves-publicas`, → simulador `POST /v1/regulador/reportes` |

## Cómo se evita esperar a otros
1. **Contratos congelados** (`contracts/`): todos programan contra el mismo esquema desde el minuto 0.
2. **Modo `fake`** (`MODO_EXTERNOS=fake`): cada servicio funciona solo, con datos de `neolend_common.personas`.
3. **Resultados esperados** (`contracts/datos-prueba/resultados_esperados.json`): P1 puede simular scoring y fraude sin esperar a P2 ni a P4.
4. **Bus y simulador ya implementados** por el planificador: no dependen de nadie del equipo.
5. Los eventos de ejemplo (`contracts/eventos/ejemplos/`) sirven para probar consumidores sin el productor real.

## Si falta alguien (respaldo automático)
| Si falta | Su trabajo lo absorbe | Qué se recorta |
|---|---|---|
| P1 Jhon | P2 Nicole hace solicitudes (es MVP 1); educación pasa a P4 | Consola del analista: solo API, sin HTML |
| P2 Nicole | P1 Jhon hace scoring con el modelo de referencia; educación pasa a P4 | Blue/green: solo endpoint de cambio, sin modo sombra |
| P3 Alvaro | P4 Franco hace desembolsos; cobranza mínima (cronograma + pagos + recordatorios) | Acuerdos y reestructuras |
| P4 Franco | P3 Alvaro hace fraude (reglas 1 y 2); inversionistas solo con `GET /v1/metricas` | SSE y página del portal |
| P5 Juanjo | P1 Jhon sube el documento; P4 Franco hace auditoría (cadena + firma + traza) | Reporte de sesgo |
| Dos personas | Se abandona primero MVP 3 y después MVP 2. MVP 1 y MVP 4 nunca se abandonan. | — |

## Responsabilidades transversales
- **P5 Juanjo** es el integrador: corre E2E, arbitra conflictos en menos de 2 minutos, arma el documento y lo sube.
- Cada persona toma **sus propias capturas** y revisa los diagramas de **su** servicio en `docs/arquitectura/` (si la implementación difiere, escribe la diferencia en su archivo de estado y P5 corrige el diagrama).
