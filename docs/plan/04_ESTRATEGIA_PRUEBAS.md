# Estrategia de pruebas (una puerta de calidad por etapa)

| Etapa | Puerta | Comando | Quién |
|---|---|---|---|
| 0. Entorno | `doctor` en verde | `python tools/doctor.py` | todos |
| 0. Contratos | esquemas válidos y ejemplos que los cumplen | `python tools/check_contracts.py` | CI + todos |
| 0. Base | pruebas de la librería común, del bus y del simulador | `python tools/test_all.py --solo lib,bus,simulador` | CI |
| 1. Dominio (CP1) | **unitarias** de `dominio.py` | `python tools/test_all.py --solo <svc>` | cada dueño |
| 2. Servicio (CP2) | **integración** (TestClient + SQLite temporal + BusEnMemoria) y **contrato** | `python tools/test_all.py --solo <svc>` | cada dueño |
| 3. Sistema (CP3) | **E2E** con todo levantado, por MVP | `python tools/test_all.py --e2e` | P5 |
| 3. No funcionales | p95 menor a 60 s, circuit breaker, blue/green sin errores | `python tools/load_test.py` (P5) y `tests/e2e/test_mvp1.py` | P5 + P2 |
| Siempre | CI en cada push | GitHub Actions (`.github/workflows/ci.yml`) | automático |

## Pirámide mínima por servicio (lo exige la DoD)
- **Unitarias (≥ 8 por servicio):** reglas de negocio puras, con los casos exactos listados en cada `SPEC.md` (sección "Pruebas obligatorias").
- **Integración (≥ 4 por servicio):** cada endpoint feliz + 1 error + consumo idempotente de un evento (enviar el mismo `evento_id` dos veces).
- **Contrato (≥ 2 por servicio):** cada evento publicado pasa `validar_evento`; cada respuesta síncrona del contrato pasa `neolend_common.contratos.validar`.
- **E2E (ya escritas en `tests/e2e/`):** son la definición de "MVP logrado". Si una E2E falla por un detalle del contrato, gana el contrato.

## Patrón de fixture (copiar en `tests/conftest.py` de cada servicio)
```python
import pytest
from fastapi.testclient import TestClient
from neolend_common.bus import BusEnMemoria
from <paquete>.config import Config
from <paquete>.main import create_app

@pytest.fixture
def bus():
    return BusEnMemoria()

@pytest.fixture
def cliente(tmp_path, bus):
    config = Config(db_path=str(tmp_path / "test.db"), modo_externos="fake", bus_url="")
    app = create_app(config, bus=bus)
    with TestClient(app) as c:
        yield c
```
`create_app(config, bus=None)` debe aceptar un bus inyectado (si es `None`, crea `ClienteBus(config.bus_url)`).

## Datos de prueba (los mismos en todas partes)
`contracts/datos-prueba/personas.json`: ANA (aprobación automática), BRUNO (rechazo), CARLA (más de 500 USD, va a revisión), DIEGO (identidad robada), ELENA (sin buró pero con buenos datos alternativos: inclusión financiera), FABIO (zona gris), GABRIELA (buró lento, para el circuit breaker) y HUGO (biometría sospechosa).
Los valores exactos esperados están en `contracts/datos-prueba/resultados_esperados.json`.
