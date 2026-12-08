# SPEC: servicio `scoring` (P2 Nicole), puerto 8002, paquete `scoring`

**MVP 1 (inciso II) + requisitos del kata:** microservicio independiente, explicable (SHAP), con **blue/green del modelo sin downtime** y **circuit breaker + caché inteligente** para el buró.
Ya existe `scoring/modelo_referencia.py` (variables + logística + SHAP) y `scoring/modelos/modelo_v1.json` y `modelo_v2.json`: **úsalos y no cambies los números**.

## 1. Pipeline de una evaluación (`POST /v1/evaluaciones`), ver `docs/arquitectura/04_PIPELINE_SCORING.md`
1. Validar la entrada (`scoring.evaluacion.solicitud`); 422 si falla.
2. Consultar **en paralelo** (`asyncio.gather`, cada una con su timeout) las 4 fuentes. Además, los cursos de educación vienen de una tabla local alimentada por `CursoCompletado`:
   | Fuente | Adaptador | Timeout | Si falla |
   |---|---|---|---|
   | BURO | `AdaptadorBuroSOAP` (XML, ver `contracts/apis/simulador.md`) envuelto en **RateLimiter + CircuitBreaker + Caché** | 20 s | caché vigente → `CACHE`; caché vencida (≤ 30 días) → `CACHE_VENCIDA`; nada → `NO_DISPONIBLE` (buró = None) |
   | SERVICIOS_PUBLICOS | `GET /v1/servicios-publicos/{doc}` | 5 s | `NO_DISPONIBLE` (None) |
   | BILLETERAS | `GET /v1/billeteras/{doc}/resumen` | 5 s | `NO_DISPONIBLE` |
   | ECOMMERCE | `GET /v1/ecommerce/{doc}/resumen` | 5 s | `NO_DISPONIBLE` |
   En modo `fake` los datos vienen de `neolend_common.personas.perfil_externo(doc)["externo"]` (con `buro.comportamiento == "FALLA"` el adaptador lanza un error, igual que el simulador).
3. `calcular_variables(...)` → `puntuar(modelo_activo, variables)` (de `modelo_referencia.py`).
4. Armar la respuesta con el esquema **exacto** `contracts/apis/schemas/scoring.evaluacion.respuesta.json`: `modelo` (versión, color, hash, intercepto, pesos, medias), `variables_entrada`, `fuentes` (estado, latencia y `hash_datos` = `sha256_hex(datos_crudos)` o null), PD, puntaje, banda, `shap_valor_base`, `explicacion_shap`, `datos_degradados`, `duracion_ms` y `calculado_en`.
5. **Firmar**: `firmador.firmar(evaluacion_sin_firma)` → campo `firma` (ver `contracts/firma/ESPECIFICACION_FIRMA.md`).
6. Guardar en SQLite (`evaluaciones`: id, solicitud_id, json, creado_en) y publicar `ScoreCalculado` (datos = la evaluación firmada).
7. Responder 200 con la evaluación.
Objetivo: **p95 < 60 s** con el buró en modo realista (8–15 s); en modo rápido, menos de 1 s.

## 2. Circuit breaker + caché + rate limiter (`resiliencia.py`); estrategia en `docs/arquitectura/06_CIRCUIT_BREAKER_BURO.md`
- **RateLimiter** (token bucket): 9 tokens/s y ráfaga 9 (el límite del buró es 10/s; dejamos margen). Si no hay token en 2 s → cuenta como `NO_DISPONIBLE` sin llamar al buró.
- **Bulkhead**: máximo 10 llamadas concurrentes al buró (`asyncio.Semaphore(10)`).
- **CircuitBreaker** con estados `CERRADO → ABIERTO → SEMI_ABIERTO`:
  - Abre si en una ventana de las últimas **10** llamadas hay **≥ 50 % de fallos** (error o timeout de 20 s), con un mínimo de 5 llamadas, **o** si hay **5 fallos consecutivos**.
  - Las llamadas **lentas** (> 15 s) se cuentan aparte; si ≥ 80 % de la ventana es lenta → abre.
  - `ABIERTO` durante **30 s** (configurable con `CB_ESPERA_S`; en pruebas usa un reloj inyectable). Mientras está abierto no se llama al buró: se responde con la caché.
  - `SEMI_ABIERTO`: deja pasar **3** llamadas de prueba; si las 3 salen bien → `CERRADO`; si una falla → `ABIERTO`.
- **Caché inteligente** (tabla `cache_buro`: documento, respuesta_json, obtenida_en):
  - Fresca **24 h** (el buró actualiza mensualmente): si existe, **no** se llama al buró → estado `CACHE`.
  - Vencida hasta **30 días**: solo se usa si el CB está abierto o la llamada falla → `CACHE_VENCIDA` (no marca degradado).
  - *Single-flight*: si llegan 2 consultas simultáneas del mismo documento, solo una va al buró.
- `GET /v1/dependencias` → `{"buro": {"estado_circuito", "fallos_ventana", "tokens_disponibles", "cache_entradas", "cache_aciertos", "cache_fallos"}, ...}` (sirve como evidencia para el documento).
- Cada transición del CB se registra en el log con `logging.warning`.

## 3. Blue/green del modelo (`registro_modelos.py`, ADR-007)
- Dos ranuras: `BLUE` y `GREEN`. Al arrancar: BLUE = v1 (activa), GREEN = vacía.
- `POST /v1/modelos/desplegar {"version": "v2"}` → 200; carga (o recarga, si ya estaba) `modelos/modelo_v2.json` en la ranura **inactiva**, corre un **smoke test** (puntúa las 8 personas: puntajes entre 300 y 850, 11 contribuciones SHAP, la suma `base + Σφ` igual al logit con tolerancia 1e-6). Si falla → 422 y la ranura queda como estaba.
- `POST /v1/modelos/activar {"color": "GREEN", "activado_por": "nicole", "motivo": "..."}` → **cambio atómico** del puntero (bajo un `threading.Lock`). Las evaluaciones en curso terminan con el modelo que tomaron al empezar (guardan la referencia al inicio). Publica `ModeloActivado`.
- `POST /v1/modelos/rollback` → activa la otra ranura (si está cargada) y publica `ModeloActivado` con motivo `ROLLBACK`.
- `GET /v1/modelos` → `{"activo": "BLUE", "ranuras": {"BLUE": {"version", "hash_sha256", "cargado_en"}, "GREEN": {...}|null}}`.
- Opcional (si sobra tiempo): `modo_sombra=true` → la ranura inactiva también puntúa y la diferencia se guarda en una tabla `sombra`, sin afectar la respuesta.

## 4. Educación → score
Consumidor `POST /v1/eventos/entrantes` para `CursoCompletado`: guarda `cursos_completados_total` por documento (tabla `cursos`, idempotente por `evento_id`). La variable `cursos_educacion` usa ese número (máximo 3). Con v1 su peso es 0; **con v2 mejora el score** (FABIO: 590 C sin curso y 624 B con 1 curso).

## 5. Otros endpoints
`GET /v1/evaluaciones/{id}` · `GET /v1/claves-publicas` → `{"claves": [{"clave_id", "algoritmo": "Ed25519", "clave_publica_b64"}]}` · `GET /salud`.

## 6. Pruebas obligatorias
Unitarias:
- [ ] `test_unit_modelo_referencia.py`: para las 8 personas, v1 y v2, con 0 y 1 curso, PD (±0,001), puntaje (±1), banda y el orden SHAP coinciden con `resultados_esperados.json`.
- [ ] Propiedad SHAP: `shap_valor_base + Σ contribucion ≈ logit(PD)` (tolerancia 1e-3).
- [ ] CircuitBreaker: 5 fallos seguidos → ABIERTO; tras 30 s (reloj falso) → SEMI_ABIERTO; 3 éxitos → CERRADO; 1 fallo en SEMI_ABIERTO → ABIERTO.
- [ ] RateLimiter: con 9 tokens/s, la décima llamada inmediata espera o es rechazada.
- [ ] Caché: fresca → no llama al buró (contador del adaptador = 0); vencida + CB abierto → `CACHE_VENCIDA`.
- [ ] Parser SOAP: XML de ANA → `{"encontrado": True, "puntaje": 720, "moras_12m": 0}`; ELENA → `encontrado False`; un Fault lanza `ErrorBuro`.
- [ ] Firma: la evaluación firmada se verifica con `verificar_firma`; si se altera el puntaje, la verificación falla. Reproduce `contracts/firma/vector_prueba.json`.
Integración:
- [ ] `POST /v1/evaluaciones` con ANA → 200, puntaje 792 A, y `ScoreCalculado` publicado y válido.
- [ ] GABRIELA → `datos_degradados: true` y fuente BURO `NO_DISPONIBLE`, puntaje 643.
- [ ] Blue/green: desplegar v2, activar GREEN, evaluar FABIO con 1 curso (enviando antes `CursoCompletado` al consumidor) → 624 B; rollback → v1.
- [ ] Concurrencia: 20 evaluaciones en hilos mientras se activa GREEN → 0 errores (sin downtime).
Contrato:
- [ ] La respuesta pasa `validar("scoring.evaluacion.respuesta", ...)` y los eventos pasan `validar_evento`.
