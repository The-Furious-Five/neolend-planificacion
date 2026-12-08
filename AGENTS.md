# AGENTS.md: reglas obligatorias para TODO agente de IA de este repositorio

Eres un agente de IA (Claude Code, Codex u otro) que trabaja para **una sola persona** del equipo, en **un solo paquete de trabajo (P1 a P5)**.
Hay otras 4 personas con sus agentes trabajando **al mismo tiempo** en el mismo repositorio.
El tiempo es muy corto (hackathon de unas 2 horas). Prioriza **funcionar y estar probado** antes que la elegancia.

## 1. Orden de lectura (antes de escribir código)
1. Este archivo completo.
2. `docs/equipo/<NOMBRE>.md` de tu persona: tu paquete, tus tareas T1..Tn y tus horarios.
3. `services/<tu-servicio>/SPEC.md`: la especificación detallada de cada servicio que te toca.
4. `contracts/README.md` y los esquemas de eventos que **publicas** y **consumes**.
5. `docs/plan/04_ESTRATEGIA_PRUEBAS.md`.
No leas todo el repositorio: no hace falta y gasta tiempo.

## 2. Límites (qué puedes tocar)
- **SOLO** puedes crear o modificar archivos dentro de:
  - las carpetas `services/<servicio>/` de tu paquete,
  - `docs/estado/<NOMBRE>.md` (tu archivo de estado),
  - `docs/coordinacion/cambios/` (para pedir cambios a contratos).
- P5 (integración) puede además tocar `tests/e2e/`, `docs/entregable/` y `tools/` (solo para agregar cosas).
- **PROHIBIDO** modificar `contracts/`, `libs/`, `plataforma/`, `AGENTS.md`, `README.md`, `.github/` o carpetas de otro paquete.
  Si crees que un contrato está mal, **no lo cambies**: crea `docs/coordinacion/cambios/<HHMM>-<NOMBRE>-<tema>.md` explicando el problema y tu propuesta, y sigue trabajando con el contrato actual.
- No agregues dependencias nuevas. Solo la biblioteca estándar y lo que ya está en `requirements.txt`
  (fastapi, uvicorn, httpx, pydantic v2, cryptography, jsonschema, pytest). **No** pandas, numpy, scikit-learn, shap, sqlalchemy, celery, kafka ni docker.

## 3. Stack y convenciones (decididas; no las discutas)
- Python ≥ 3.10, FastAPI, SQLite (`sqlite3` de la biblioteca estándar) **con una base de datos por servicio** (ADR-004).
- Estructura de cada servicio (el esqueleto ya existe):
  ```
  services/<servicio>/
    SPEC.md                 # especificación (la escribió el planificador; no la cambies)
    <paquete>/              # p. ej. solicitudes/, scoring/, fraude/ ...
      main.py               # create_app(config) -> FastAPI ; app = create_app()
      config.py             # Config desde variables de entorno
      db.py                 # conexión SQLite + creación de tablas (idempotente)
      dominio.py            # lógica pura (sin I/O) -> pruebas unitarias
      adaptadores.py        # clientes externos: modo "fake" y modo "http"
      api.py                # routers FastAPI
      consumidor.py         # POST /v1/eventos/entrantes (si consume eventos)
      static/               # HTML + JS vanilla (si tiene interfaz)
    tests/
      conftest.py           # fixtures: app con DB temporal, BusEnMemoria, modo fake
      test_unit_*.py
      test_integracion_*.py
      test_contrato_*.py
  ```
- Usa **siempre** la factoría `create_app(config)` para que las pruebas creen la app con una DB temporal (`tmp_path`).
- Variables de entorno comunes (todas tienen un valor por defecto que funciona en local):
  | Variable | Por defecto | Uso |
  |---|---|---|
  | `DB_PATH` | `services/<svc>/data/<svc>.db` | archivo SQLite del servicio |
  | `BUS_URL` | `http://localhost:8000` | bus de eventos; si está vacía se usa un bus nulo (solo registra en log) |
  | `SIMULADOR_URL` | `http://localhost:8009` | APIs externas simuladas |
  | `MODO_EXTERNOS` | `fake` | `fake` = datos en proceso desde `neolend_common.personas`; `http` = llama al simulador |
  | `REGION` | `region-a` | región activa (activo-activo) que se incluye en cada evento |
  | `<SERVICIO>_URL` | `http://localhost:80xx` | URL de otro servicio si hay llamada síncrona |
- Endpoint obligatorio: `GET /salud` → `{"servicio": "<nombre>", "estado": "ok", "region": "<REGION>"}`.
- Formato de error: HTTP 4xx/5xx con `{"error": {"codigo": "TEXTO_EN_MAYUSCULAS", "mensaje": "..."}}`.
- Identificadores: prefijo + uuid4 en hex de 12 caracteres, con `neolend_common.ids.nuevo_id("SOL")`, que da `SOL-3f9a1c2b7d4e`.
  Prefijos: `SOL` solicitud, `EVA` evaluación, `VER` verificación de fraude, `CRE` crédito, `DES` desembolso, `PAG` pago,
  `REC` recordatorio, `ACU` acuerdo, `REP` reporte, `AUD` registro de auditoría.
- Dinero: `float` en USD redondeado con `round(x, 2)` en cada salida. Tasas: `float` mensual (0.02 = 2 % mensual).
- Fechas y horas: UTC ISO 8601 con `Z`, usando `neolend_common.tiempo.ahora_iso()`. Las fechas de cuotas usan `YYYY-MM-DD`.
  La lógica que depende de "hoy" debe recibir la fecha como parámetro, para poder probarla.
- Nombres de dominio en español (`solicitud`, `cuota`, `desembolso`); términos técnicos pueden ir en inglés.

## 4. Eventos (integración asíncrona)
- Crea eventos **solo** con `neolend_common.eventos.nuevo_evento(tipo, fuente, datos, correlacion_id)`.
- Valida antes de publicar: `neolend_common.eventos.validar_evento(evento)` (lanza `ContratoInvalido`).
- Publica con `neolend_common.bus.ClienteBus(config.bus_url).publicar(evento)`. En pruebas usa `neolend_common.bus.BusEnMemoria()`.
- Para consumir, expón `POST /v1/eventos/entrantes`. El bus te entrega el sobre completo. Sé **idempotente**:
  guarda `evento_id` en una tabla `eventos_procesados` e ignora los repetidos (responde 200).
  Responde 2xx si lo procesaste o si lo ignoras a propósito (por ejemplo, un tipo que no te interesa).
  Un 4xx manda el evento a la cola de errores (DLQ); un 5xx hace que el bus lo reintente.
- La suscripción ya está declarada en `contracts/eventos/suscripciones.json`. No la cambies.
- **Nunca** pongas datos biométricos, imágenes ni claves en un evento (residencia de datos, ADR-009).

## 5. Pruebas (obligatorias en cada tarea)
- Cada tarea T1..Tn de tu archivo personal termina con sus pruebas **en verde**.
- Comando: `python tools/test_all.py --solo <servicio>` (o `pytest services/<servicio> -q` desde la raíz).
- Tipos de prueba que te tocan (detalle en `docs/plan/04_ESTRATEGIA_PRUEBAS.md`):
  1. **Unitarias** (`test_unit_*.py`): funciones puras de `dominio.py`. Sin red, sin DB.
  2. **Integración** (`test_integracion_*.py`): `fastapi.testclient.TestClient(create_app(config_temporal))` + SQLite temporal + `BusEnMemoria` + `MODO_EXTERNOS=fake`.
  3. **Contrato** (`test_contrato_*.py`): todo evento que publicas pasa `validar_evento`, y las respuestas de tus APIs síncronas cumplen `contracts/apis/schemas/*.json` (usa `neolend_common.contratos.validar(nombre_schema, datos)`).
- Usa los datos de prueba de `contracts/datos-prueba/personas.json` y los resultados de `contracts/datos-prueba/resultados_esperados.json`. Si tus números no coinciden, el error está en tu código, no en el archivo.
- No borres ni marques como `skip` pruebas que fallan para "ponerlas en verde".

## 6. Git (todos en `main`; ADR-002)
```bash
git add services/<tu-servicio> docs/estado/<NOMBRE>.md
git commit -m "[P#] T3: endpoint POST /v1/... con pruebas"
git pull --rebase origin main
git push origin main
```
- Haz commit y push **después de cada tarea en verde** (cada 15–25 minutos como máximo).
- Nunca uses `git push --force`, `git reset --hard` sobre `main` ni `git add -A` en la raíz (podrías subir carpetas de otros).
- Si `pull --rebase` da conflicto en un archivo que no es tuyo, quédate con la versión remota (`git checkout --theirs <archivo>`) y avisa en tu archivo de estado.

## 7. Estado y checkpoints
- En 19:50 (CP1), 20:25 (CP2) y 20:50 (CP3), actualiza `docs/estado/<NOMBRE>.md` marcando las tareas `[x]` y pegando el resumen de pruebas (por ejemplo, `12 passed`).
- Si estás bloqueado más de 10 minutos, escribe el bloqueo en tu archivo de estado y aplica el **Plan B** de tu archivo personal.

## 8. Definición de hecho (DoD) de cada servicio
- [ ] `GET /salud` responde 200.
- [ ] Todas las tareas obligatorias de tu archivo personal en verde, con sus pruebas unitarias, de integración y de contrato.
- [ ] Publica y consume exactamente los eventos del contrato.
- [ ] Arranca con `python tools/run_all.py` sin errores.
- [ ] Las pruebas E2E de tu MVP en `tests/e2e/` pasan (en CP3).
- [ ] Tareas de nivel avanzado (A) hechas o anotadas como pendientes en tu archivo de estado.
- [ ] Tu lista de pruebas manuales (sección 8 de tu archivo) revisada por una persona.
- [ ] Hay capturas de evidencia en `docs/entregable/capturas/` con los nombres de `docs/entregable/EVIDENCIAS.md`.
