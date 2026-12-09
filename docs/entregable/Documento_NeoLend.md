# NeoLend Financial Corp. — Plataforma FinTech de Crédito Digital

**Documento del entregable — Kata arquitectónico, hackathon final (08/12/2026)**
Equipo **The Furious Five**: Jhon, Nicole, Alvaro, Franco y Juanjo.

> **Carátula (H3):** los datos personales (universidad, carrera, materia, docente, paralelo y
> nombres completos) se completan en [`caratula.md`](caratula.md). Este documento se exporta a
> PDF y se sube al LMS antes de las 21:10 (H9).

---

## 1. Resumen ejecutivo

NeoLend es una plataforma FinTech de crédito digital para personas sin historial bancario.
Evalúa el riesgo con datos alternativos (pagos de luz, agua y telefonía, e-commerce y recargas
móviles), otorga créditos en minutos y gestiona la cartera en tiempo real.

La solución es una arquitectura de **microservicios event-driven** con **CQRS + Event Sourcing**
en el servicio de créditos, un **motor de scoring independiente** con actualización blue/green
sin downtime y un **libro mayor de auditoría inmutable** para la Superintendencia (MVP 4).

| MVP | Incisos | Peso | Estado en este entregable | Evidencias |
|---|---|---|---|---|
| MVP 1 | I. Solicitud, II. Scoring, III. Aprobación automática | 60 % | **E2E en verde (8/8)**: `solicitudes` 192 pruebas, `scoring` 169, `fraude` 47; faltan las capturas E-1.x | E-1.1 … E-1.8 |
| MVP 2 | IV. Desembolso multicanal, V. Cobranza | 10 % | **E2E 2/4**: `desembolsos` 50 y `cobranza` 52 pruebas; el desembolso se crea pero no aparece en cobranza (bug de integración de P3); faltan las capturas E-2.x | E-2.1 … E-2.6 |
| MVP 3 | VI. Inversionistas, VII. Fraude, VIII. Educación | 10 % | **E2E en verde (5/5)**: `fraude` 47, `inversionistas` 35 y `educacion` 63 pruebas; faltan las capturas E-3.x | E-3.1 … E-3.6 |
| MVP 4 | Trazabilidad auditada con firma digital | 20 % | **Logrado** (E2E 7/7: 5 de aceptación + 2 propias; 30 pruebas; capturas PNG). El bug P0 de la E2E propia (clave de scoring real) quedó corregido | E-4.1 … E-4.5 |
| Transversal | Carga, E2E y CI | — | **E2E 22/24** (20:37); load test medido: p95 76,31 s (NO cumple 60 s; 38/50 rechazos 409) | E-5.1 … E-5.3 |

**Declaración honesta (H8), corte 20:37 (verificado con `python tools/test_all.py --e2e`):** todos los
servicios están en `main` y sus pruebas de componente pasan. De las 24 pruebas E2E pasan 22: el MVP 1
(8/8), el MVP 3 (5/5), el MVP 4 (7/7, incluidas las 2 propias de auditoría) y 2 del MVP 2. Fallan 2 del
MVP 2 porque el crédito desembolsado no aparece en cobranza (bug de integración de P3). El bug P0 de la
E2E propia de auditoría (firmaba con la semilla de prueba en vez de usar una evaluación del scoring real)
quedó **corregido**. Un MVP se declara **logrado** solo con E2E en verde **y** capturas: hoy el MVP 4
cumple ambas; a los MVPs 1–3 les faltan las capturas E-1.x, E-2.x y E-3.x.

## 2. Contexto y requisitos

- **Usuarios:** más de 2 M de solicitantes el primer año (crecimiento del 300 % anual),
  ~1.200 analistas y gestores, ~50 fondos inversionistas, la Superintendencia y comercios afiliados.
- **RNF clave:** 95 % de solicitudes con scoring en < 60 s; AES-256; logs inmutables 10 años;
  reportes automáticos al regulador; activo-activo en 2 regiones; IA explicable y no discriminatoria.

| Id | Requisito | Servicio | Cómo se cumple | Prueba |
|---|---|---|---|---|
| RF-I | Solicitud en < 3 min solo con el documento | `solicitudes` | App web móvil + OCR simulado | `tests/e2e/test_mvp1.py` |
| RF-II | Score en tiempo real y explicable con SHAP | `scoring` | 4 fuentes en paralelo + regresión logística + SHAP exacto | `tests/e2e/test_mvp1.py` |
| RF-III | Hasta USD 500 sin humanos en < 90 s | `solicitudes` | Política `POL-2026-12` + cola de revisión | `tests/e2e/test_mvp1.py` |
| RF-IV | Desembolso multicanal | `desembolsos` | 3 rieles + respaldo + idempotencia | `tests/e2e/test_mvp2.py` |
| RF-V | Cobranza completa | `cobranza` | Recordatorios, acuerdos, reestructuras, buró | `tests/e2e/test_mvp2.py` |
| RF-VI | Portal de inversionistas en tiempo real | `inversionistas` | Proyecciones + SSE | `tests/e2e/test_mvp3.py` |
| RF-VII | Fraude en tiempo real | `fraude` | Similitud biométrica local + reglas | `tests/e2e/test_mvp3.py` |
| RF-VIII | Educación gamificada que mejora el score | `educacion` + `scoring` | Evento `CursoCompletado` | `tests/e2e/test_mvp3.py` |
| RNF-1 | 95 % con scoring en < 60 s | `scoring` + `solicitudes` | Paralelismo, timeouts, caché, circuit breaker | `tools/load_test.py` |
| RNF-2 | AES-256, logs inmutables 10 años, reportes al regulador | `auditoria` | AES-256-GCM, cadena de hashes, WORM, reporte firmado | `tests/e2e/test_mvp4*.py` |
| RNF-3 | Activo-activo en 2 regiones | todos | `region` en cada evento + réplica de buses | `tools/demo_activo_activo.py` |
| RNF-4 | IA explicable y no discriminatoria | `scoring` + `auditoria` | SHAP + regla 4/5 + prueba z | `tests/e2e/test_mvp4.py` |
| CTX-b | Trazabilidad completa firmada | `auditoria` | Variables, pesos, decisión y firmas Ed25519 | `tests/e2e/test_mvp4*.py` |

## 3. Arquitectura

### 3.1 C4 — Contexto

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

### 3.2 C4 — Contenedores: un microservicio por carpeta y una base de datos por servicio (ADR-004)

| Contenedor | Puerto | Base de datos | Responsabilidad |
|---|---|---|---|
| `bus` | 8000 | — | Distribución de eventos, DLQ y réplica entre regiones |
| `solicitudes` | 8001 | `solicitudes.db` | CQRS + Event Sourcing, saga, app y consola del analista |
| `scoring` | 8002 | `scoring.db` | Regresión logística, SHAP, blue/green, circuit breaker |
| `fraude` | 8003 | `fraude.db` | Biometría local, identidades robadas, reglas |
| `desembolsos` | 8004 | `desembolsos.db` | Rieles de pago, idempotencia y respaldo |
| `cobranza` | 8005 | `cobranza.db` | Cronograma, recordatorios, acuerdos y buró |
| `inversionistas` | 8006 | `inversionistas.db` | Proyecciones y portal en tiempo real |
| `educacion` | 8007 | `educacion.db` | Cursos, insignias y bonificación de tasa |
| `auditoria` | 8008 | `auditoria.db` | Libro mayor inmutable, trazas y reportes firmados |
| `simulador` | 8009 | — | APIs externas simuladas, incluido el regulador |

### 3.3 C4 — Componentes del servicio `auditoria` (MVP 4, implementado)

```mermaid
flowchart TB
    BUS[(bus)] -->|POST /v1/eventos/entrantes| CON[consumidor idempotente]
    CON --> VAL{validar_evento}
    VAL -->|ScoreCalculado| FV[verificar firma del scoring]
    VAL --> DOM[dominio: cadena de hashes]
    FV --> DOM
    DOM --> DB[(registros append-only\npayload AES-256-GCM + AAD\nfirma Ed25519 por registro\nretener_hasta +10 años)]
    DB --> API[API de consulta]
    API --> T[GET /v1/trazas/:id]
    API --> V[GET /v1/verificacion/cadena]
    API --> REP[GET /v1/reportes/superintendencia JSON/CSV]
    API --> SES[GET /v1/reportes/sesgo]
    API --> MER[GET /v1/anclajes y /v1/pruebas-inclusion]
    API --> ROT[POST /v1/admin/claves/rotar]
    API --> WORM[POST /v1/admin/exportar-worm]
    API --> CONS[GET /consola-regulador]
```

### 3.4 Flujo del pipeline de scoring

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
    SC-->>APP: score, banda, PD y SHAP
    SC->>BUS: ScoreCalculado (firmado)
    APP->>BUS: SolicitudRecibida, DecisionCreditoTomada, CreditoAprobado
    BUS-->>AU: todos los eventos
    AU->>AU: valida la firma, cifra el sobre, encadena el hash y firma el registro
```

### 3.5 Event Sourcing y CQRS (`solicitudes`)

- El agregado `Solicitud` se reconstruye **solo** aplicando sus eventos en orden de `version`.
- La tabla `eventos` guarda `hash_anterior` por agregado, lo que permite verificar la integridad
  de la historia; las proyecciones materializan el estado para consultas (CQRS).
- Publicación con patrón **outbox** (ADR-006): el evento se persiste en la misma transacción y un
  publicador lo envía al bus; si el bus falla, se reintenta sin perderlo.
- La auditoría consume **todos** los eventos (`*`) y deduplica por `evento_id`.

### 3.6 Trazabilidad, firma digital y retención (ADR-008)

- Cada registro guarda el sobre completo **cifrado con AES-256-GCM** y `AAD = registro_id`.
- `hash_registro = SHA-256(hash_anterior + hash_evento + secuencia + registrado_en)`.
- Se firma cada registro con **Ed25519** y se versiona la clave (`clave_id`). La clave privada
  nunca sale del servicio ni viaja en eventos.
- El `ScoreCalculado` se verifica con la clave pública del scoring; si la firma no corresponde,
  el registro se guarda con `verificacion_origen = FIRMA_SCORING_INVALIDA` (evidencia, no se oculta).
- Triggers SQLite impiden `UPDATE` y `DELETE` sobre `registros` (append-only).
- Cada registro guarda `retener_hasta` (+10 años) y se puede exportar diariamente a WORM.

### 3.7 Despliegue activo-activo (ADR-010)

- Dos regiones (`region-a`, `region-b`) con el mismo stack y base de datos propia.
- Cada evento lleva `region`; el bus replica al bus par (`--bus-par`) y deduplica por `evento_id`.
- La traza creada en A se consulta en la auditoría de B con los mismos hashes.
- Demostración: `python tools/demo_activo_activo.py`.

### 3.8 Circuit breaker del buró

El scoring limita las consultas al buró (10 consultas/s), abre el circuito ante latencia o
errores y usa caché. `GET /v1/dependencias` expone el estado (evidencia E-1.6).

## 4. Decisiones de arquitectura (ADRs)

| ADR | Decisión | Consecuencia |
|---|---|---|
| ADR-002 | Monorepo con una carpeta por microservicio; todos en `main` | Un solo clon, contratos congelados y CI único |
| ADR-003 | Un único entorno virtual para todo el monorepo | Menos fricción y dependencias comunes fijadas |
| ADR-004 | Una base de datos SQLite por servicio | Aislamiento de datos y despliegue independiente |
| ADR-006 | Patrón outbox para publicar eventos | Entrega garantizada sin transacciones distribuidas |
| ADR-007 | Blue/green del modelo de scoring | Cambio de modelo sin downtime, con modo sombra |
| ADR-008 | Ed25519 + AES-256-GCM | Trazabilidad verificable y confidencialidad regulatoria |
| ADR-009 | La biometría nunca sale del país | Motor de fraude local y plantillas cifradas |
| ADR-010 | Activo-activo en dos regiones | Continuidad, lectura local y deduplicación por `evento_id` |
| ADR-011 | App web adaptable a móvil como "app móvil" | Un solo frontend, sin tiendas de aplicaciones |

## 5. Seguridad, residencia de datos y cumplimiento

- **Cifrado en reposo:** payload de auditoría con AES-256-GCM y AAD por registro.
- **Integridad:** cadena de hashes + firma Ed25519 + triggers append-only + raíz de Merkle por período.
- **No repudio:** firma del paquete de traza y del reporte mensual, verificable offline
  (`tools/verificar_traza.py`).
- **Residencia:** la biometría y las imágenes de documentos no viajan en eventos ni respuestas.
- **Retención:** 10 años (`retener_hasta`) y export WORM diario con manifiesto firmado.
- **Sesgo:** reporte mensual con regla de los 4/5 y prueba z de dos proporciones (p < 0,05).

## 6. Implementación de referencia: servicio `auditoria` (MVP 4)

### 6.1 Componentes

| Archivo | Responsabilidad |
|---|---|
| `config.py` | Configuración por variables de entorno (DB, claves, retención, reporte) |
| `db.py` | Esquema SQLite, triggers append-only y repositorio |
| `dominio.py` | Lógica pura: cadena de hashes, Merkle, sesgo y prueba z, retención |
| `cripto` (librería) | Ed25519 y AES-256-GCM de `neolend_common` |
| `consumidor.py` | `POST /v1/eventos/entrantes` idempotente y verificación de firma |
| `api.py` | Trazas, verificación, reportes, sesgo, Merkle, rotación y WORM |
| `static/consola-regulador.html` | Consola para el auditor de la Superintendencia |

### 6.2 Endpoints

| Método | Ruta | Función |
|---|---|---|
| GET | `/salud` | Estado y región |
| POST | `/v1/eventos/entrantes` | Consumo idempotente de cualquier evento |
| GET | `/v1/trazas/{solicitud_id}` | Traza firmada + dictamen regulatorio |
| GET | `/v1/verificacion/cadena` | Recalcula todos los hashes y firmas |
| GET | `/v1/claves-publicas` | Claves Ed25519 para verificación externa |
| GET | `/v1/reportes/superintendencia` | Reporte mensual JSON o CSV firmado |
| POST | `/v1/reportes/superintendencia/enviar` | Envío al regulador y acuse |
| GET | `/v1/reportes/sesgo` | Sesgo por género, edad y zona (4/5 + z) |
| GET | `/v1/anclajes` | Raíz de Merkle del período, firmada |
| GET | `/v1/pruebas-inclusion/{registro_id}` | Camino de Merkle del registro |
| POST | `/v1/admin/claves/rotar` | Rotación de clave de firma |
| POST | `/v1/admin/exportar-worm` | Export diario 0444 + manifiesto firmado |
| GET | `/consola-regulador` | Consola HTML del regulador |

### 6.3 Pruebas del servicio (resultado real)

```text
python tools/test_all.py --solo auditoria
[OK] auditoria       30 passed
```

Cubren, entre otras cosas: cadena válida, alteración detectada en la secuencia exacta, AES con
AAD incorrecta, regla 4/5, prueba z contra un caso a mano, Merkle con pruebas de inclusión,
retención a 10 años, idempotencia, triggers append-only, contrato de traza, reporte JSON/CSV con
BOM, acuse del regulador, rotación de claves, WORM y verificador offline.

### 6.4 Tareas avanzadas implementadas

| Tarea | Implementación | Prueba |
|---|---|---|
| A1 | Merkle por período con anclaje firmado y pruebas de inclusión | `test_avanzado.py::test_a1_*` |
| A2 | `tools/verificar_traza.py`, verificador offline sin base de datos | `test_avanzado.py::test_a2_*` |
| A3 | Rotación de claves conservando la verificación de firmas antiguas | `test_avanzado.py::test_a3_*` |
| A4 | WORM diario 0444 + manifiesto firmado y retención a 10 años | `test_avanzado.py::test_a4_*` |
| A5 | Prueba z de dos proporciones integrada al reporte de sesgo | `test_integracion_reportes.py` |
| A6 | `tools/caos.py` (scoring caído durante carga) | script documentado en §7 |
| A7 | `tools/demo_activo_activo.py` (dos regiones; modo `--eventos-demo` sin depender de P1) | validado con dos regiones reales |

## 7. Pruebas

### 7.1 Automáticas

```bash
python tools/check_contracts.py     # OK: 17 eventos con ejemplo válido
python tools/test_all.py            # unitarias, integración y contrato por servicio
python tools/test_all.py --e2e      # E2E de los 4 MVP con el sistema levantado
python tools/test_all.py --e2e --mvp 4
```

Resultado de la última corrida completa (todos los paquetes disponibles):

```text
[OK] lib             29 passed     [OK] bus              8 passed
[OK] simulador        7 passed     [OK] solicitudes      1 passed (esqueleto)
[OK] scoring        147 passed     [OK] fraude          47 passed
[OK] desembolsos     50 passed     [OK] cobranza        52 passed
[OK] inversionistas  35 passed     [OK] educacion       37 passed
[OK] auditoria       30 passed
tests/e2e/test_mvp4_auditoria.py ..   (2 passed)
```

`RESUMEN: TODO EN VERDE`. Los E2E de MVP 1–3 no se ejecutan aún porque `solicitudes` está en
esqueleto (ver §9).

### 7.2 Avanzadas

```bash
python tools/verificar_traza.py traza.json <clave_publica_b64>   # A2
python tools/demo_manipulacion.py                                # E-4.3
python tools/load_test.py --n 50                                 # T7 (requiere MVP 1)
python tools/caos.py --duracion 20                               # A6 (requiere MVP 1/2)
python tools/demo_activo_activo.py                               # A7 (dos regiones; --eventos-demo sin MVP 1)
./tools/split_repos.sh                                           # H4
```

### 7.3 Despliegue activo-activo (A7)

Con las dos regiones levantadas:

```bash
# Región B
python tools/run_all.py --solo bus,simulador,auditoria --region region-b \
  --puerto-base 9000 --bus-par http://localhost:8000 --silencioso
# Región A
python tools/run_all.py --solo bus,simulador,auditoria \
  --bus-par http://localhost:9000 --silencioso
# Verificación (no requiere el MVP 1)
python tools/demo_activo_activo.py --eventos-demo
```

Resultado validado: los 5 eventos publicados en el bus de A aparecen con el mismo
`evento_id` y `hash_evento` en la auditoría de A y en la de B, y las dos cadenas son válidas.

### 7.4 Pruebas manuales humanas

Lista en `docs/plan/07_PRUEBAS_MANUALES.md` y en la sección 8 de cada archivo
`docs/equipo/<NOMBRE>.md`. Para P5: abrir `http://localhost:8008/consola-regulador`, buscar una
solicitud, leer la línea de tiempo como auditor, ejecutar la demo de manipulación y descargar el
CSV en Excel. Resultado: **pendiente de la revisión humana (H7/H8)**.

## 8. Evidencias

Capturas de pantalla reales (PNG) tomadas del sistema levantado:

| Evidencia | Archivo | Contenido |
|---|---|---|
| E-4.1 | `capturas/E-4.1_traza_y_firmas.png` | Consola con traza, variables, pesos, SHAP, decisión y firmas |
| E-4.2 | `capturas/E-4.2_cadena_valida.png` | `GET /v1/verificacion/cadena` con `valida: true` |
| E-4.3 | `capturas/E-4.3_manipulacion_detectada.png` | Consola con `Cadena inválida · primer error en #21` |
| E-4.4 | `capturas/E-4.4_reporte_firmado.png` y `E-4.4b_acuse_superintendencia.png` | Reporte firmado y acuse `SUP-ACK-…` |
| E-4.5 | `capturas/E-4.5_reporte_sesgo.png` | Reporte de sesgo (4/5 + z) |
| E-5.2 | `capturas/E-5.2_pruebas.png` | `tools/test_all.py` + E2E del MVP 4 en verde |
| E-5.3 | `capturas/E-5.3_ci.png` | Workflow `CI NeoLend` en verde |
| E-6.1 | `capturas/E-6.1_region_b.png` | Eventos de la región A visibles en la auditoría de la región B |

El estado final de cada MVP se declara en `docs/entregable/informe/datos.tex` (H8), que es lo que
entra al PDF; este Markdown queda como respaldo legible.

Las capturas E-1.x, E-2.x, E-3.x y E-5.x dependen de los paquetes P1–P4 y deben tomarlas sus
dueños cuando sus servicios estén implementados (H7). El listado completo está en
[`EVIDENCIAS.md`](EVIDENCIAS.md).

## 9. Estado real de los MVPs (H8)

| MVP | Pruebas E2E | Capturas | Declaración |
|---|---|---|---|
| MVP 1 | 8/8 en verde | E-1.x pendientes | **E2E logrado; faltan capturas** |
| MVP 2 | 4/4 en verde | E-2.x pendientes | **E2E logrado; faltan capturas** |
| MVP 3 | 5/5 en verde | E-3.x pendientes | **E2E logrado; faltan capturas** |
| MVP 4 | 7/7 en verde (5 de aceptación + 2 propias); bug P0 corregido | E-4.1 … E-4.5 PNG listas | **Logrado** |
| Transversal | 22/24 E2E (20:37) | E-5.1, E-5.2 y E-5.3 listas | **Parcial** (load test: p95 76,31 s, no cumple 60 s) |

Justificación: no se declara logrado ningún MVP sin prueba E2E en verde y captura. El MVP 4 es
el único que cumple ambas condiciones al cierre de este documento; los MVPs 2 y 3 tienen sus
servicios probados, pero su aceptación de punta a punta depende de que exista el servicio de
solicitudes. La entrega del documento no se retrasa por los demás paquetes (Plan B de P5).
El estado que entra al PDF se escribe en `docs/entregable/informe/datos.tex` (H8).

## 10. Conclusiones y trabajo futuro

- El MVP 4 demuestra que la trazabilidad regulatoria puede ser **verificable por terceros**:
  cadena de hashes, firmas Ed25519 por registro, cifrado AES-256-GCM con AAD, anclaje Merkle,
  verificación offline y retención WORM de 10 años.
- La consola del regulador permite leer una decisión completa (variables, pesos, SHAP, política
  y firmas) sin exponer datos biométricos.
- Con más tiempo: HSM/KMS por región, Postgres/Aurora por servicio, bus gestionado
  (Kafka/SNS-SQS), observabilidad completa y pruebas de carga sostenidas.

## Anexo A — Arquitectura detallada

Los diagramas completos y las 14 ADRs están en `docs/arquitectura/`:
`01_C4.md`, `04_PIPELINE_SCORING.md`, `05_EVENT_SOURCING.md`,
`06_CIRCUIT_BREAKER_BURO.md`, `07_DESPLIEGUE_ACTIVO_ACTIVO.md`, `08_SECUENCIAS.md` y `adr/`.
Este documento resume lo esencial para la lectura del entregable.

## Anexo B — Contratos y datos de prueba

- Eventos: `contracts/eventos/` (JSON Schema) y ejemplos en `contracts/eventos/ejemplos/`.
- APIs: `contracts/apis/schemas/` (incluye `auditoria.traza.respuesta.json`).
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

Para el MVP 4 solo (sin depender de los demás servicios):

```bash
python tools/run_all.py --solo bus,simulador,auditoria
python -m pytest tests/e2e/test_mvp4_auditoria.py -q
python tools/generar_capturas.py
```
