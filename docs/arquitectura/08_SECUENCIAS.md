# Diagramas de secuencia por MVP

## MVP 1: solicitud con aprobación automática (ANA)
```mermaid
sequenceDiagram
  autonumber
  actor C as Cliente (app)
  participant S as solicitudes
  participant F as fraude
  participant SC as scoring
  participant B as bus
  participant A as auditoria
  C->>S: POST /v1/solicitudes (foto del documento, 300 USD, 6 m)
  S->>S: OCR → SolicitudRecibida, DocumentoProcesado (event store)
  S-->>C: 202 {solicitud_id, EN_EVALUACION}
  S->>B: SolicitudRecibida (outbox)
  S->>F: POST /v1/verificaciones
  F-->>S: LIMPIO (0,0145)
  F->>B: FraudeEvaluado
  S->>SC: POST /v1/evaluaciones
  par fuentes en paralelo
    SC->>SC: buró (CB + caché)
    SC->>SC: servicios / billetera / e-commerce
  end
  SC->>SC: variables → PD 0,1056 → 792 A → SHAP → firma Ed25519
  SC->>B: ScoreCalculado (firmado)
  SC-->>S: evaluación
  S->>S: POL-2026-12 → APROBADA, 2 %, cuota 53,56
  S->>B: DecisionCreditoTomada + CreditoAprobado
  B->>A: todos los eventos → ledger encadenado y firmado
  C->>S: GET /v1/solicitudes/{id} (o SSE)
  S-->>C: APROBADA en ~2 s (< 90 s)
```

## MVP 1: revisión manual (CARLA, 1500 USD)
```mermaid
sequenceDiagram
  actor C as Cliente
  participant S as solicitudes
  actor AN as Analista
  participant B as bus
  C->>S: solicitud de 1500 USD
  S->>S: fraude + scoring (816 A) → EN_REVISION (MONTO_SUPERA_LIMITE_AUTOMATICO)
  S->>S: evidencia precargada: SHAP, fuentes, fraude, datos
  AN->>S: GET /v1/revisiones → cola priorizada
  AN->>S: POST /v1/revisiones/{id}/decision APROBAR
  S->>B: DecisionCreditoTomada (MANUAL, analista) + CreditoAprobado
```

## MVP 2: desembolso y cobranza
```mermaid
sequenceDiagram
  participant B as bus
  participant D as desembolsos
  participant R as rieles (simulador)
  participant CO as cobranza
  participant M as mensajería
  B->>D: CreditoAprobado
  D->>R: transferencia billetera (idempotency_key = credito_id)
  alt falla 3 veces
    D->>R: respaldo: orden de retiro en corresponsal (código de 6 dígitos)
  end
  D->>B: DesembolsoRealizado
  B->>CO: DesembolsoRealizado
  CO->>CO: cronograma francés (6 × 53,56)
  CO->>B: CronogramaGenerado
  loop proceso diario (fecha_corte)
    CO->>M: WhatsApp -3 d · SMS 0 d · WhatsApp+email +1 d · ...
    CO->>B: RecordatorioEnviado / CuotaVencida
  end
  CO->>B: PagoRegistrado / AcuerdoPagoCreado / CreditoReestructurado / ReporteBuroGenerado
```

## MVP 3: fraude, portal y educación
```mermaid
sequenceDiagram
  participant S as solicitudes
  participant F as fraude
  participant B as bus
  participant I as inversionistas
  actor IN as Inversionista
  participant E as educacion
  participant SC as scoring
  participant CO as cobranza
  S->>F: verificación de DIEGO
  F->>F: coseno vs. identidades robadas (local, cifrado) = 1,0
  F-->>S: FRAUDE → RECHAZADA
  B->>I: CreditoAprobado / Desembolso / Cronograma / Pago / CuotaVencida
  I->>I: TIR, PAR30 por segmento, flujo, exposición
  I-->>IN: SSE event: metricas (tiempo real)
  E->>B: CursoCompletado (FABIO, +0,1 pp)
  B->>SC: CursoCompletado → variable cursos_educacion (v2: 590 → 624)
  B->>CO: CursoCompletado → tasa −0,001 en créditos activos
```

## MVP 4: trazabilidad para la Superintendencia
```mermaid
sequenceDiagram
  participant B as bus
  participant A as auditoria
  participant SC as scoring
  actor SUP as Superintendencia
  B->>A: evento (cualquiera)
  A->>A: hash_evento → hash_registro = sha256(anterior + evento + secuencia + ts)
  A->>A: firma Ed25519 del registro + payload AES-256-GCM
  A->>SC: GET /v1/claves-publicas (verifica la firma de ScoreCalculado)
  SUP->>A: GET /v1/trazas/{solicitud_id}
  A-->>SUP: variables de entrada, pesos, SHAP, decisión, firmas ✔, cadena ✔, firma_paquete
  SUP->>A: GET /v1/verificacion/cadena → válida
  A->>SUP: reporte mensual firmado (JSON/CSV) + sesgo (regla 4/5)
```
