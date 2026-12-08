# SPEC: servicio `solicitudes` (P1 Jhon), puerto 8001, paquete `solicitudes`

**MVP 1 (60 %): incisos I y III.** Es el servicio de créditos con **CQRS + Event Sourcing** y el **orquestador (saga)** del pipeline: OCR → fraude → scoring → decisión.
Incluye la **app móvil web** (`/app`) y la **consola del analista** (`/analista`).

## 1. Modelo de escritura: Event Sourcing (ver `docs/arquitectura/05_EVENT_SOURCING.md`)
Agregado `Solicitud` (id `SOL-xxxxxxxxxxxx`). Su estado se reconstruye **solo** aplicando sus eventos en orden de `version`.

### Tablas SQLite (crearlas en `db.py`)
```sql
CREATE TABLE IF NOT EXISTS eventos (
  secuencia     INTEGER PRIMARY KEY AUTOINCREMENT,
  agregado_id   TEXT NOT NULL,
  agregado_tipo TEXT NOT NULL DEFAULT 'Solicitud',
  version       INTEGER NOT NULL,
  evento_id     TEXT NOT NULL UNIQUE,
  tipo          TEXT NOT NULL,
  datos         TEXT NOT NULL,          -- JSON canónico
  metadatos     TEXT NOT NULL,          -- {"correlacion_id","causacion_id","usuario","region"}
  hash_anterior TEXT NOT NULL,          -- hash del evento anterior del MISMO agregado ("0"*64 si es el primero)
  hash          TEXT NOT NULL,          -- sha256(hash_anterior + tipo + json_canonico(datos) + str(version))
  ocurrido_en   TEXT NOT NULL,
  UNIQUE (agregado_id, version)         -- concurrencia optimista
);
CREATE TRIGGER IF NOT EXISTS eventos_sin_update BEFORE UPDATE ON eventos BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER IF NOT EXISTS eventos_sin_delete BEFORE DELETE ON eventos BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, evento_id TEXT UNIQUE, sobre TEXT NOT NULL,
  publicado INTEGER NOT NULL DEFAULT 0, intentos INTEGER NOT NULL DEFAULT 0, creado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS eventos_procesados (evento_id TEXT PRIMARY KEY, procesado_en TEXT NOT NULL);
-- Modelos de lectura (CQRS): se pueden borrar y reconstruir desde 'eventos'
CREATE TABLE IF NOT EXISTS rm_solicitudes (solicitud_id TEXT PRIMARY KEY, documento_numero TEXT, nombre_completo TEXT,
  monto_usd REAL, plazo_meses INTEGER, estado TEXT, decision TEXT, tipo_decision TEXT, motivos TEXT, puntaje INTEGER,
  banda TEXT, tasa_mensual REAL, cuota_mensual REAL, credito_id TEXT, recibida_en TEXT, decidida_en TEXT,
  segundos_hasta_decision REAL, version INTEGER);
CREATE TABLE IF NOT EXISTS rm_revisiones (solicitud_id TEXT PRIMARY KEY, estado TEXT, prioridad INTEGER, motivos TEXT,
  evidencia TEXT, analista_id TEXT, creada_en TEXT, resuelta_en TEXT);
CREATE TABLE IF NOT EXISTS beneficios_educacion (documento_numero TEXT PRIMARY KEY, cursos_completados INTEGER, actualizado_en TEXT);
```

### Eventos de dominio del agregado (internos, en la tabla `eventos`)
| Evento | Datos mínimos | Estado resultante |
|---|---|---|
| `SolicitudRecibida` | igual al contrato de integración `SolicitudRecibida` | `RECIBIDA` |
| `DocumentoProcesado` | `documento_numero, nombre_completo, legible` | `EN_EVALUACION` |
| `VerificacionFraudeRegistrada` | respuesta de fraude (o `{"resultado": null}` si no está disponible) | — |
| `EvaluacionRegistrada` | `evaluacion_id, puntaje, banda, probabilidad_incumplimiento, datos_degradados, modelo_version, explicacion_shap, fuentes` (o null) | — |
| `SolicitudAprobada` | `tipo, tasa_mensual, cuota_mensual, credito_id, motivos, analista_id?` | `APROBADA` |
| `SolicitudRechazada` | `tipo, motivos, analista_id?` | `RECHAZADA` |
| `SolicitudEscaladaARevision` | `motivos, prioridad` | `EN_REVISION` |
| `RevisionAsignada` | `analista_id` | — |
| `DesembolsoConfirmado` / `DesembolsoNoRealizado` | `desembolso_id, canal` / `motivo` | `DESEMBOLSADA` / `DESEMBOLSO_FALLIDO` |

Reglas del agregado (`dominio.py`, **funciones puras**):
- `aplicar(estado, evento) -> estado` y `reconstruir(eventos) -> estado`.
- Transiciones inválidas lanzan `TransicionInvalida` (por ejemplo, decidir una solicitud ya `RECHAZADA`, o que un analista resuelva algo que no está `EN_REVISION`), y el API responde **409**.
- Guardar con `version = version_actual + 1`. Si hay conflicto (`UNIQUE`), responde 409 `CONFLICTO_CONCURRENCIA`.

### Integración (outbox, ADR-006)
En **la misma transacción** en que se agregan los eventos de dominio, inserta en `outbox` los sobres de integración:
`SolicitudRecibida` (al recibir), `DecisionCreditoTomada` (en cada decisión, incluida `EN_REVISION`) y `CreditoAprobado` (al aprobar).
Un hilo o tarea `publicador_outbox` publica lo pendiente con `ClienteBus` cada 0,5 s y lo marca como `publicado=1`. Expón `POST /v1/admin/outbox/publicar` para forzarlo (pruebas). En `create_app`, si `config.publicar_inmediato` es True (por defecto en pruebas), publica justo después del commit.

## 2. Política de decisión `POL-2026-12` (`dominio.decidir(monto, fraude, evaluacion)`)
Orden exacto (lo verifica `resultados_esperados.json`):
1. `fraude.resultado == "FRAUDE"` → `RECHAZADA`, `["FRAUDE_IDENTIDAD"]`.
2. Lista de motivos de escalamiento R = []:
   - `monto > 500` → `MONTO_SUPERA_LIMITE_AUTOMATICO`
   - fraude no disponible → `FRAUDE_NO_DISPONIBLE`; `SOSPECHOSO` → `FRAUDE_SOSPECHOSO`
   - evaluación no disponible → `SCORING_NO_DISPONIBLE`
3. Si hay evaluación:
   - banda `D`: si R está vacía, `RECHAZADA` `["PUNTAJE_INSUFICIENTE"]`; si no, se agrega `PUNTAJE_INSUFICIENTE` a R.
   - banda `C` → agregar `ZONA_GRIS`.
   - `datos_degradados` y `puntaje < 680` → agregar `DATOS_DEGRADADOS`.
4. Si R no está vacía → `EN_REVISION` con motivos R (tipo `AUTOMATICA`).
5. Si no → `APROBADA` `["APROBACION_AUTOMATICA"]`.

Precio (`dominio.tasa_para(banda, cursos_completados)`): A 0,020; B 0,030; C 0,040; D 0,050 (solo con aprobación manual), menos **0,001 por curso** completado (máximo 3, es decir 0,003), con un mínimo de 0,015.
Cuota: `neolend_common.finanzas.cuota_francesa(monto, tasa, plazo)`. ANA: 300 USD, 6 meses, 0,02 → **53,56**.

## 3. Saga / orquestación (`saga.py`)
Al recibir `POST /v1/solicitudes`:
1. Validar la entrada contra `contracts/apis/schemas/solicitudes.creacion.solicitud.json` (422 si falla).
2. OCR: si no viene `documento_numero`, `extraer_documento_de_imagen` (modo fake) o `POST {SIMULADOR_URL}/v1/identidad/ocr` (modo http). Si es ilegible → escalar con motivo `FRAUDE_SOSPECHOSO` (documento ilegible).
3. Guardar `SolicitudRecibida` y `DocumentoProcesado`; responder **202** `{"solicitud_id", "estado": "EN_EVALUACION"}`.
4. En segundo plano (`BackgroundTasks` o `asyncio.create_task`); si `config.procesamiento_sincrono=True` se hace dentro de la petición y se responde 200 con el estado final (pruebas):
   a. **Fraude** `POST {FRAUDE_URL}/v1/verificaciones` (timeout 10 s). Si hay error o timeout → `None`.
   b. Si es `FRAUDE` → se decide sin llamar a scoring.
   c. **Scoring** `POST {SCORING_URL}/v1/evaluaciones` (timeout **60 s**). Si hay error → `None`.
   d. `decidir(...)` → guardar eventos → outbox. Calcular `segundos_desde_recepcion`.
   e. Si es `EN_REVISION`, armar el **paquete de evidencia** en `rm_revisiones.evidencia`: datos de la solicitud, resultado de fraude, evaluación completa (puntaje, banda, PD, **SHAP**, fuentes y su estado, versión del modelo), motivos e imagen del documento (solo una referencia, nunca la biometría).
- Adaptadores `FRAUDE_MODO` y `SCORING_MODO` (`http` por defecto en `run_all`, `fake` en pruebas). El modo fake lee `contracts/datos-prueba/resultados_esperados.json` (`fraude` y `scoring_v1`) y, para documentos desconocidos, devuelve LIMPIO y una banda B sintética.
- SLA: la decisión automática debe tomarse en **menos de 90 s** (se mide y se guarda en `segundos_hasta_decision`).

## 4. API
| Método y ruta | Descripción | Respuesta |
|---|---|---|
| `POST /v1/solicitudes` | Crea la solicitud (JSON con `documento_imagen_base64`) | 202 (o 200 en modo síncrono), esquema `solicitudes.estado.respuesta` |
| `GET /v1/solicitudes/{id}` | Modelo de lectura | 200 `solicitudes.estado.respuesta` / 404 |
| `GET /v1/solicitudes?estado=&documento=` | Lista | 200 `[...]` |
| `GET /v1/solicitudes/{id}/eventos` | Stream de eventos del agregado (para demo y auditoría) | 200 `[{"version","tipo","datos","hash","hash_anterior","ocurrido_en"}]` |
| `GET /v1/revisiones?estado=PENDIENTE` | Cola del analista, por prioridad (mayor monto = mayor prioridad) | 200 |
| `GET /v1/revisiones/{id}` | Paquete de evidencia completo (incluye SHAP) | 200 / 404 |
| `POST /v1/revisiones/{id}/asignar` | `{"analista_id"}` | 200 |
| `POST /v1/revisiones/{id}/decision` | `{"analista_id", "decision": "APROBAR"\|"RECHAZAR", "comentario"}` → `SolicitudAprobada/Rechazada` tipo `MANUAL`, motivo `DECISION_ANALISTA`, y se publican `DecisionCreditoTomada` (+ `CreditoAprobado`) | 200 / 409 |
| `POST /v1/admin/proyecciones/reconstruir` | Borra `rm_*` y las rehace desde `eventos` (**demuestra ES/CQRS**) | 200 `{"eventos_reaplicados": n}` |
| `GET /v1/eventos-store/verificar` | Recalcula la cadena de hashes por agregado | 200 `{"valida": true, "eventos": n}` |
| `GET /v1/metricas` | `{"total", "por_estado", "p95_segundos_decision", "aprobadas_automaticas"}` | 200 |
| `POST /v1/eventos/entrantes` | Consumidor del bus: `CursoCompletado` (actualiza `beneficios_educacion`), `DesembolsoRealizado`/`DesembolsoFallido` (eventos `DesembolsoConfirmado`/`DesembolsoNoRealizado`) | 200 |
| `GET /app` | App móvil web (`static/app.html`) | HTML |
| `GET /analista` | Consola del analista (`static/analista.html`) | HTML |

## 5. Interfaces (HTML + JS vanilla, sin npm)
- `/app` (ancho máximo 420 px, aspecto de app móvil): subir la imagen del documento (input file, que se lee como base64), monto, plazo, teléfono, email y canal de desembolso → **Solicitar**. Muestra un **cronómetro** y pasos en vivo (Verificando identidad → Evaluando → Decisión), consultando `GET /v1/solicitudes/{id}` cada segundo. Resultado: aprobado (con tasa y cuota), rechazado o en revisión. Botón "Usar documento de prueba" con una lista de las 8 personas (los SVG se sirven en `/datos-prueba/documentos/...`, montando `contracts/datos-prueba/documentos` como archivos estáticos).
- `/analista`: tabla de la cola de revisión → detalle con **gráfico de barras SHAP** (barras horizontales hechas con divs: roja si aumenta el riesgo, verde si lo reduce), fuentes y su estado (OK/CACHE/NO_DISPONIBLE), resultado de fraude, motivos y botones Aprobar/Rechazar.

## 6. Pruebas obligatorias
Unitarias (`test_unit_politica.py`, `test_unit_agregado.py`):
- [ ] Para **cada una de las 8 personas**, `decidir(monto_demo, fraude_esperado, scoring_v1_esperado)` da `decision_v1` de `resultados_esperados.json` (parametrizar).
- [ ] `tasa_para("A", 0) == 0.02`, `tasa_para("A", 3) == 0.017`, `tasa_para("A", 10) == 0.017` y nunca menor que 0,015.
- [ ] `reconstruir` de [Recibida, Procesado, Fraude, Evaluación, Aprobada] da estado `APROBADA` y `version` 5.
- [ ] `TransicionInvalida` al aprobar manualmente algo que no está `EN_REVISION`.
- [ ] La cadena de hashes cambia si se altera un evento.
Integración (`test_integracion_api.py`, modo síncrono + fakes + `BusEnMemoria`):
- [ ] ANA → 200 `APROBADA`, cuota 53,56, y el bus contiene `SolicitudRecibida`, `DecisionCreditoTomada` y `CreditoAprobado` (en ese orden).
- [ ] CARLA → `EN_REVISION`; `GET /v1/revisiones/{id}` trae `explicacion_shap` con 11 elementos; el analista aprueba → `APROBADA` `MANUAL` y se publica `CreditoAprobado`.
- [ ] DIEGO → `RECHAZADA` `FRAUDE_IDENTIDAD`, sin `CreditoAprobado`.
- [ ] `UPDATE eventos ...` directo en SQLite lanza error (append-only).
- [ ] `POST /v1/admin/proyecciones/reconstruir` deja el mismo `GET /v1/solicitudes/{id}` que antes.
- [ ] Enviar dos veces el mismo `CursoCompletado` al consumidor es idempotente.
Contrato (`test_contrato.py`):
- [ ] Todo evento del bus pasa `validar_evento`; `GET /v1/solicitudes/{id}` pasa `validar("solicitudes.estado.respuesta", ...)`.
