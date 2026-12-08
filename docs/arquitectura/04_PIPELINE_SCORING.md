# Diagrama de flujo del pipeline de scoring

Objetivo de rendimiento: **95 % de las solicitudes con scoring de punta a punta en menos de 60 s**, y aprobación automática (≤ 500 USD) en **menos de 90 s**.

```mermaid
flowchart TD
  A([Solicitante sube la foto del documento en la app]) --> B[solicitudes: validar entrada<br/>guardar SolicitudRecibida]
  B --> C[OCR en el registro de identidad<br/>extraer número y nombre]
  C -->|ilegible| R1[[EN_REVISION<br/>documento ilegible]]
  C --> D[fraude: plantilla biométrica vs.<br/>identidades robadas en base LOCAL]
  D -->|FRAUDE| X[[RECHAZADA<br/>FRAUDE_IDENTIDAD]]
  D -->|LIMPIO o SOSPECHOSO| E[scoring: consultar 4 fuentes EN PARALELO]
  subgraph Fuentes["Fuentes alternativas (en paralelo, timeouts independientes)"]
    E1[Buró SOAP<br/>rate limit + circuit breaker + caché]
    E2[Servicios públicos<br/>luz, agua, telefonía]
    E3[Billeteras<br/>ingresos y recargas]
    E4[E-commerce<br/>compras y devoluciones]
  end
  E --> E1 & E2 & E3 & E4
  E1 & E2 & E3 & E4 --> F[Ingeniería de 11 variables<br/>imputación por media si una fuente falla<br/>datos_degradados = true]
  F --> G[Modelo activo BLUE o GREEN<br/>regresión logística → PD]
  G --> H[Puntaje = 850 − 550·PD · banda A/B/C/D]
  H --> I[SHAP exacto por variable<br/>base + Σφ = logit]
  I --> J[Firma Ed25519 de la evaluación<br/>ScoreCalculado → auditoría]
  J --> K{Política POL-2026-12}
  K -->|monto > 500| R2[[EN_REVISION<br/>evidencia precargada + SHAP]]
  K -->|SOSPECHOSO| R2
  K -->|banda D| X2[[RECHAZADA<br/>PUNTAJE_INSUFICIENTE]]
  K -->|banda C| R2
  K -->|degradado y puntaje < 680| R2
  K -->|banda A/B| OK[[APROBADA AUTOMÁTICA<br/>tasa por banda − bonificación educación]]
  OK --> L[CreditoAprobado → desembolso multicanal]
  R2 --> M[Consola del analista: aprobar o rechazar → MANUAL]
```

## Presupuesto de tiempo (peor caso con el buró en 15 s)
| Paso | p95 objetivo | Mecanismo |
|---|---|---|
| Validación + OCR | 1 s | servicio local del país |
| Fraude | 1 s | índice vectorial local |
| Fuentes en paralelo | **≤ 20 s** (timeout del buró) | `asyncio.gather`; servicios, billeteras y e-commerce en menos de 1 s |
| Variables + modelo + SHAP + firma | < 50 ms | cálculo en memoria |
| Decisión + persistencia + eventos | < 200 ms | outbox |
| **Total** | **≈ 22 s** (≪ 60 s) | Si el CB está abierto o hay caché: menos de 3 s |
El timeout total de la saga es de **85 s**: si se excede, la solicitud va a revisión con `SCORING_NO_DISPONIBLE`, así que **nunca** se viola el SLA de 90 s.

## Variables del modelo (11)
| Variable | Fuente | Transformación |
|---|---|---|
| `buro_puntaje_norm` | buró | (puntaje − 300)/550; sin historial → media 0,55 |
| `sin_historial_buro` | buró | 1 si no hay historial (thin-file) |
| `buro_moras_12m` | buró | mín(moras, 6) |
| `servicios_puntualidad` | servicios públicos | pagos puntuales / pagos (12 m) |
| `servicios_antiguedad_anios` | servicios públicos | mín(meses, 60)/12 |
| `billetera_ingreso_k` | billeteras | mín(ingreso, 3000)/1000 |
| `billetera_recargas` | billeteras | mín(recargas, 20)/10 |
| `ecommerce_compras` | e-commerce | mín(compras, 40)/10 |
| `ecommerce_devoluciones` | e-commerce | ratio 0..1 |
| `carga_cuota_ingreso` | solicitud + billetera | cuota estimada al 3 % / ingreso (máx. 2) |
| `cursos_educacion` | educación (evento) | mín(cursos, 3); solo pondera en v2 |
