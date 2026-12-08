# Plantilla del documento final — NeoLend Financial Corp.

> **Cómo usar esta plantilla:** copiar el contenido a `Documento_NeoLend.md`, pegar la carátula
> de `caratula.md`, insertar las capturas de `EVIDENCIAS.md` y exportar a **PDF** (H6).
> El documento nunca se retrasa: si falta un MVP, se declara **parcial** con su evidencia.

---

## 1. Carátula

Ver [`caratula.md`](caratula.md). Debe incluir universidad, carrera, materia, docente, paralelo,
integrantes asistentes, fecha (08/12/2026) y enlaces al repositorio.

## 2. Resumen ejecutivo

NeoLend es una plataforma FinTech de crédito digital para personas sin historial bancario.
Este documento describe la arquitectura de microservicios, el pipeline de scoring con datos
alternativos, la trazabilidad auditada con firma digital para la Superintendencia y las
evidencias de funcionamiento.

| MVP | Incisos | Peso | Estado | Evidencias |
|---|---|---|---|---|
| MVP 1 | Solicitud, scoring, aprobación automática | 60 % | [[COMPLETO / PARCIAL]] | E-1.1 … E-1.8 |
| MVP 2 | Desembolso multicanal y cobranza | 10 % | [[COMPLETO / PARCIAL]] | E-2.1 … E-2.6 |
| MVP 3 | Inversionistas, fraude y educación | 10 % | [[COMPLETO / PARCIAL]] | E-3.1 … E-3.6 |
| MVP 4 | Trazabilidad auditada para la Superintendencia | 20 % | [[COMPLETO / PARCIAL]] | E-4.1 … E-4.5 |
| Transversal | Calidad, carga y CI | — | [[COMPLETO / PARCIAL]] | E-5.1 … E-5.3 |

## 3. Contexto y requisitos

- **Usuarios:** > 2 M de solicitantes el primer año (crecimiento 300 % anual), ~1.200 analistas,
  ~50 fondos inversionistas, la Superintendencia y comercios afiliados.
- **RNF clave:** 95 % de solicitudes con scoring en < 60 s; AES-256; logs inmutables 10 años;
  reportes automáticos al regulador; activo-activo en 2 regiones; IA explicable y no discriminatoria.
- Trazabilidad requisito → servicio → prueba en `docs/plan/00_RESUMEN_KATA.md`.

### Requisitos y dónde se cumplen

| Id | Requisito | Servicio | Prueba |
|---|---|---|---|
| RF-I | Solicitud en < 3 min solo con el documento | `solicitudes` | `tests/e2e/test_mvp1.py` |
| RF-II | Score en tiempo real, explicable con SHAP | `scoring` | `tests/e2e/test_mvp1.py` |
| RF-III | Hasta USD 500 sin humanos en < 90 s | `solicitudes` | `tests/e2e/test_mvp1.py` |
| RF-IV | Desembolso a billeteras, bancos y corresponsales | `desembolsos` | `tests/e2e/test_mvp2.py` |
| RF-V | Cobranza, acuerdos y reporte al buró | `cobranza` | `tests/e2e/test_mvp2.py` |
| RF-VI | Portal de inversionistas en tiempo real | `inversionistas` | `tests/e2e/test_mvp3.py` |
| RF-VII | Fraude en tiempo real | `fraude` | `tests/e2e/test_mvp3.py` |
| RF-VIII | Educación gamificada que mejora el score | `educacion` + `scoring` | `tests/e2e/test_mvp3.py` |
| RNF-2 / CTX-b | Trazabilidad firmada, AES-256, retención 10 años | `auditoria` | `tests/e2e/test_mvp4*.py` |
| RNF-3 | Activo-activo | todos | `tools/demo_activo_activo.py` |
| RNF-4 | Sesgo mensual (regla 4/5 + prueba z) | `auditoria` | `tests/e2e/test_mvp4.py` |

## 4. Arquitectura

### 4.1 C4 — Contexto

```mermaid
flowchart LR
    U[Usuario / app móvil] -->|HTTPS| S[solicitudes]
    A[Analista] -->|HTTPS| S
    R[Superintendencia] -->|consulta y descarga| AU[auditoria]
    I[Fondos inversionistas] --> INV[inversionistas]
    C[Comercios afiliados] --> S
    S <-->|eventos| BUS[(bus de eventos)]
    SC[scoring] <-->|eventos| BUS
    F[fraude] <-->|eventos| BUS
    D[desembolsos] <-->|eventos| BUS
    CO[cobranza] <-->|eventos| BUS
    INV <-->|eventos| BUS
    E[educacion] <-->|eventos| BUS
    AU <-->|eventos *| BUS
    SC --> SIM[simulador de APIs externas]
    D --> SIM
    CO --> SIM
    F --> SIM
    S --> SIM
    AU -->|POST reportes| SIM
```

### 4.2 C4 — Contenedores (microservicios, una base de datos por servicio — ADR-004)

| Contenedor | Puerto | Base de datos | Responsabilidad |
|---|---|---|---|
| `bus` | 8000 | — | Distribución de eventos, DLQ y replicación entre regiones |
| `solicitudes` | 8001 | `solicitudes.db` | CQRS + Event Sourcing, saga del pipeline, app y consola |
| `scoring` | 8002 | `scoring.db` | Regresión logística, SHAP, blue/green, circuit breaker |
| `fraude` | 8003 | `fraude.db` | Biometría local, identidades robadas, reglas |
| `desembolsos` | 8004 | `desembolsos.db` | Rieles de pago, idempotencia, respaldo |
| `cobranza` | 8005 | `cobranza.db` | Cronograma, recordatorios, acuerdos, buró |
| `inversionistas` | 8006 | `inversionistas.db` | Proyecciones y portal en tiempo real |
| `educacion` | 8007 | `educacion.db` | Cursos, insignias y bonificación |
| `auditoria` | 8008 | `auditoria.db` | Libro mayor inmutable, trazas y reportes firmados |
| `simulador` | 8009 | — | APIs externas simuladas (buró, billeteras, OCR, regulador) |

### 4.3 C4 — Componentes del servicio `auditoria` (MVP 4)

```mermaid
flowchart TB
    BUS[(bus)] -->|POST /v1/eventos/entrantes| CON[consumidor idempotente]
    CON --> VAL{validar_evento}
    VAL -->|ScoreCalculado| FV[verificar firma scoring]
    VAL --> DOM[dominio: cadena de hashes]
    FV --> DOM
    DOM --> DB[(registros append-only\npayload AES-256-GCM + AAD\nfirma Ed25519 por registro)]
    DB --> API[API de consulta]
    API --> T[GET /v1/trazas/:id]
    API --> V[GET /v1/verificacion/cadena]
    API --> REP[GET /v1/reportes/superintendencia]
    API --> SES[GET /v1/reportes/sesgo]
    API --> MER[GET /v1/anclajes · /v1/pruebas-inclusion]
    API --> CONS[GET /consola-regulador]
```

### 4.4 Flujo del pipeline de scoring

```mermaid
sequenceDiagram
    participant APP as App / solicitudes
    participant BUS as bus
    participant SC as scoring
    participant SIM as simulador
    participant AU as auditoria
    APP->>SC: POST /v1/evaluaciones
    SC->>SIM: buró, servicios, billeteras, e-commerce (en paralelo)
    SIM-->>SC: datos alternativos
    SC->>SC: regresión logística + SHAP exacto
    SC->>SC: firma Ed25519 del resultado
    SC-->>APP: score, banda, PD, SHAP
    SC->>BUS: ScoreCalculado (firmado)
    APP->>BUS: SolicitudRecibida, DecisionCreditoTomada, CreditoAprobado
    BUS-->>AU: todos los eventos
    AU->>AU: valida firma, cifra, encadena hash y firma el registro
```

### 4.5 Event Sourcing y CQRS (`solicitudes`)

- El agregado `Solicitud` se reconstruye **solo** aplicando eventos en orden de `version`.
- Tabla `eventos` con `hash_anterior` por agregado (cadena verificable) y tabla de proyecciones
  para consultas rápidas (CQRS).
- Publicación con patrón **outbox** (ADR-006): el evento se guarda en la misma transacción y un
  publicador lo envía al bus; si el bus falla, se reintenta sin perder el evento.
- La auditoría consume **todos** los eventos (`*`) de forma idempotente por `evento_id`.

### 4.6 Trazabilidad y firma digital (ADR-008)

- Cada registro guarda el sobre completo **cifrado con AES-256-GCM** y `AAD = registro_id`.
- `hash_registro = SHA-256(hash_anterior + hash_evento + secuencia + registrado_en)`.
- Cada registro se firma con **Ed25519** (`clave_id` versionado); la clave privada nunca sale del
  servicio ni viaja en eventos.
- El `ScoreCalculado` se verifica con la clave pública del scoring (`GET /v1/claves-publicas`);
  si la firma no corresponde, el registro se guarda con `verificacion_origen = FIRMA_SCORING_INVALIDA`.
- Triggers SQLite impiden `UPDATE` y `DELETE` sobre `registros` (append-only).
- Retención mínima de **10 años** por registro (`retener_hasta`), export WORM diario.

### 4.7 Despliegue activo-activo (ADR-010)

- Dos regiones (`region-a`, `region-b`) con el mismo stack y su propia base de datos.
- Cada evento lleva `region`; el bus replica al bus par (`--bus-par`) y deduplica por `evento_id`.
- La traza de una solicitud creada en A se consulta en la auditoría de B con los mismos hashes.
- Demostración: `python tools/demo_activo_activo.py` (ver A7 en `docs/equipo/JUANJO.md`).

### 4.8 Circuit breaker del buró

- El scoring limita las consultas al buró (10 consultas/s) y abre el circuito ante latencia o
  errores; mientras está abierto usa **caché** y, si no hay datos, marca `datos_degradados`.
- `GET /v1/dependencias` expone el estado del circuito (E-1.6).

## 5. Decisiones de arquitectura (ADRs)

| ADR | Decisión | Consecuencia |
|---|---|---|
| ADR-002 | Monorepo con una carpeta por microservicio; todos en `main` | Un solo clon, contratos congelados y CI único |
| ADR-003 | Un único entorno virtual para todo el monorepo | Menos fricción; dependencias comunes fijadas |
| ADR-004 | Una base de datos SQLite por servicio | Aislamiento de datos y despliegue independiente |
| ADR-006 | Patrón outbox para publicar eventos | Entrega garantizada sin transacciones distribuidas |
| ADR-007 | Blue/green del modelo de scoring | Cambio de modelo sin downtime, con modo sombra |
| ADR-008 | Ed25519 + AES-256-GCM para firma y cifrado regulatorio | Trazabilidad verificable y confidencialidad |
| ADR-009 | La biometría nunca sale del país | Motor de fraude local, plantillas cifradas |
| ADR-010 | Activo-activo en dos regiones | Continuidad y lectura local; deduplicación por `evento_id` |
| ADR-011 | App web adaptable a móvil como "app móvil" | Un solo frontend, sin tiendas de aplicaciones |

## 6. Seguridad, residencia de datos y cumplimiento

- **Cifrado en reposo:** payload de auditoría con AES-256-GCM y AAD por registro.
- **Integridad:** cadena de hashes + firma Ed25519 + triggers append-only + Merkle por período.
- **No repudio:** la firma del paquete de traza y del reporte mensual se verifica offline
  (`tools/verificar_traza.py`).
- **Residencia:** la biometría y las imágenes de documentos no viajan en eventos ni en respuestas.
- **Retención:** 10 años (`retener_hasta`) y export WORM diario con manifiesto firmado.
- **Sesgo:** reporte mensual con regla de los 4/5 y prueba z de dos proporciones (p < 0,05).

## 7. Estado real de los MVPs (H8)

> Regla: un MVP solo se declara **logrado** si sus pruebas E2E pasan **y** tiene captura.
> Completar esta tabla con la última corrida de `python tools/test_all.py --e2e`.

| MVP | Pruebas E2E | Capturas | Declaración |
|---|---|---|---|
| MVP 1 | [[X/Y]] | E-1.1 … E-1.8 | [[LOGRADO / PARCIAL / NO LOGRADO]] |
| MVP 2 | [[X/Y]] | E-2.1 … E-2.6 | [[LOGRADO / PARCIAL / NO LOGRADO]] |
| MVP 3 | [[X/Y]] | E-3.1 … E-3.6 | [[LOGRADO / PARCIAL / NO LOGRADO]] |
| MVP 4 | [[X/Y]] | E-4.1 … E-4.5 | [[LOGRADO / PARCIAL / NO LOGRADO]] |

Justificación honesta de lo que quedó parcial: [[…]]

## 8. Pruebas

### 8.1 Automáticas

```bash
python tools/check_contracts.py
python tools/test_all.py                 # unitarias, integración y contrato por servicio
python tools/test_all.py --e2e           # E2E de los 4 MVP con el sistema levantado
python tools/test_all.py --e2e --mvp 4   # solo MVP 4
```

### 8.2 Avanzadas (P5)

```bash
python tools/verificar_traza.py traza.json <clave_publica_b64>   # verificador offline (A2)
python tools/demo_manipulacion.py                                # manipulación detectada (A5/E-4.3)
python tools/load_test.py --n 50                                 # p50/p95 y SLA 60 s (T7)
python tools/caos.py --duracion 20                               # scoring caído (A6)
python tools/demo_activo_activo.py                               # dos regiones (A7)
./tools/split_repos.sh                                           # repos por servicio (H4)
```

### 8.3 Pruebas manuales humanas

Lista completa en `docs/plan/07_PRUEBAS_MANUALES.md` y en la sección 8 de cada archivo
`docs/equipo/<NOMBRE>.md`. Resultado: [[…]]

## 9. Evidencias

Insertar aquí las capturas de `docs/entregable/capturas/` en el orden de `EVIDENCIAS.md`.
Cada captura debe verse legible y corresponder a la ejecución real del sistema.

## 10. Conclusiones y trabajo futuro

- [[Qué se logró, qué se aprendió y qué se haría con más tiempo.]]
- Producción: HSM/KMS por región, Postgres o Aurora por servicio, bus gestionado (Kafka/SNS-SQS),
  observabilidad con métricas y trazas, y pruebas de carga sostenidas.

## Anexo A — Arquitectura detallada

Los diagramas completos y las 14 ADRs están en `docs/arquitectura/`:
`01_C4.md`, `04_PIPELINE_SCORING.md`, `05_EVENT_SOURCING.md`,
`06_CIRCUIT_BREAKER_BURO.md`, `07_DESPLIEGUE_ACTIVO_ACTIVO.md`, `08_SECUENCIAS.md` y `adr/`.
Esta plantilla resume lo esencial para la lectura del entregable.

## Anexo B — Contratos y datos de prueba

- Eventos: `contracts/eventos/` (JSON Schema) y ejemplos en `contracts/eventos/ejemplos/`.
- APIs: `contracts/apis/schemas/`.
- Firma y cifrado: `contracts/firma/ESPECIFICACION_FIRMA.md`.
- Personas y resultados esperados: `contracts/datos-prueba/`.

## Anexo C — Cómo levantar el sistema

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
pip install -r requirements.txt
python tools/doctor.py
python tools/run_all.py           # todo el sistema
python tools/test_all.py --e2e    # pruebas de aceptación
```
