# Diseño del esquema de Event Sourcing (servicio de solicitudes/créditos)

**Por qué (ADR-005):** la Superintendencia exige la trazabilidad completa de cada decisión. Con Event Sourcing el estado **es** la secuencia de hechos: nada se sobrescribe, cada cambio tiene autor, hora, causa y hash, y cualquier estado pasado se puede reconstruir.

## Agregado `Solicitud`: máquina de estados
```mermaid
stateDiagram-v2
  [*] --> RECIBIDA: SolicitudRecibida
  RECIBIDA --> EN_EVALUACION: DocumentoProcesado
  EN_EVALUACION --> EN_EVALUACION: VerificacionFraudeRegistrada / EvaluacionRegistrada
  EN_EVALUACION --> APROBADA: SolicitudAprobada (AUTOMATICA)
  EN_EVALUACION --> RECHAZADA: SolicitudRechazada (AUTOMATICA)
  EN_EVALUACION --> EN_REVISION: SolicitudEscaladaARevision
  EN_REVISION --> EN_REVISION: RevisionAsignada
  EN_REVISION --> APROBADA: SolicitudAprobada (MANUAL)
  EN_REVISION --> RECHAZADA: SolicitudRechazada (MANUAL)
  APROBADA --> DESEMBOLSADA: DesembolsoConfirmado
  APROBADA --> DESEMBOLSO_FALLIDO: DesembolsoNoRealizado
  RECHAZADA --> [*]
  DESEMBOLSADA --> [*]
```

## Esquema físico
```mermaid
erDiagram
  EVENTOS {
    int secuencia PK "posición global (orden total)"
    text agregado_id "SOL-xxxxxxxxxxxx"
    text agregado_tipo "Solicitud"
    int version "por agregado: concurrencia optimista"
    text evento_id UK "uuid4 (idempotencia)"
    text tipo "SolicitudRecibida, ..."
    text datos "JSON canónico"
    text metadatos "correlacion_id, causacion_id, usuario, region"
    text hash_anterior "cadena por agregado"
    text hash "sha256(hash_anterior+tipo+datos+version)"
    text ocurrido_en "UTC ISO-8601"
  }
  SNAPSHOTS {
    text agregado_id PK
    int version
    text estado "JSON"
  }
  OUTBOX {
    int id PK
    text evento_id UK
    text sobre "evento de integración"
    int publicado
  }
  RM_SOLICITUDES {
    text solicitud_id PK
    text estado
    int puntaje
    text banda
    real tasa_mensual
    real segundos_hasta_decision
  }
  RM_REVISIONES {
    text solicitud_id PK
    text evidencia "JSON con SHAP"
    text analista_id
  }
  EVENTOS ||--o{ OUTBOX : "misma transacción"
  EVENTOS ||--o| SNAPSHOTS : "cada 5 eventos"
  EVENTOS ||--|| RM_SOLICITUDES : "proyección"
  EVENTOS ||--o| RM_REVISIONES : "proyección"
```
Garantías: `UNIQUE(agregado_id, version)` (dos escrituras concurrentes → una falla con 409), **triggers** que impiden UPDATE y DELETE (append-only), hash encadenado por agregado (detecta alteraciones) y outbox en la misma transacción (no se pierden eventos de integración).

## Catálogo de eventos del agregado
| Evento (dominio) | Datos clave | Se publica como integración |
|---|---|---|
| `SolicitudRecibida` | solicitante, segmento, monto, plazo, canal | `SolicitudRecibida` |
| `DocumentoProcesado` | documento, nombre, legible | — |
| `VerificacionFraudeRegistrada` | resultado, riesgo, reglas | — (fraude publica `FraudeEvaluado`) |
| `EvaluacionRegistrada` | evaluacion_id, puntaje, banda, PD, modelo, SHAP, fuentes | — (scoring publica `ScoreCalculado`) |
| `SolicitudAprobada` | tipo, tasa, cuota, credito_id, analista | `DecisionCreditoTomada` + `CreditoAprobado` |
| `SolicitudRechazada` | tipo, motivos, analista | `DecisionCreditoTomada` |
| `SolicitudEscaladaARevision` | motivos, prioridad | `DecisionCreditoTomada` (EN_REVISION) |
| `RevisionAsignada` | analista_id | — |
| `DesembolsoConfirmado` / `DesembolsoNoRealizado` | desembolso_id / motivo | — |

## Ejemplo de stream (ANA)
| v | tipo | hash_anterior → hash |
|---|---|---|
| 1 | SolicitudRecibida | 000…000 → a91f… |
| 2 | DocumentoProcesado | a91f… → 4c02… |
| 3 | VerificacionFraudeRegistrada (LIMPIO) | 4c02… → 77de… |
| 4 | EvaluacionRegistrada (792 A, v1 BLUE) | 77de… → 0b3a… |
| 5 | SolicitudAprobada (AUTOMATICA, 2 %, 53,56) | 0b3a… → e5c9… |
| 6 | DesembolsoConfirmado (BILLETERA) | e5c9… → 19f0… |

## Operaciones que lo demuestran (evidencias)
- `GET /v1/solicitudes/{id}/eventos` → el stream del agregado (E-1.4).
- `POST /v1/admin/proyecciones/reconstruir` → se borran los modelos de lectura y se rehacen desde los eventos (E-1.5).
- `GET /v1/eventos-store/verificar` → valida la cadena de hashes.

## Producción
PostgreSQL por servicio con una tabla `eventos` particionada por mes, o EventStoreDB; outbox leído por Debezium (CDC) hacia Kafka; snapshots en la misma base; modelos de lectura en PostgreSQL y Redis.
