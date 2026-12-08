# NeoLend Financial Corp. — Plataforma FinTech de Crédito Digital

**Kata arquitectónico, hackathon final (08/12/2026, de 18:30 a 21:20; el documento se sube al LMS antes de las 21:10).**
Equipo **The Furious Five**: Jhon, Nicole, Alvaro, Franco y Juanjo.

Este repositorio es a la vez **el plan** y **el código** (monorepo de microservicios, ver ADR-002).
Todo está pensado para que **cada persona trabaje en paralelo con su agente de IA** y casi sin depender de las demás.

---

## 0. Empieza aquí (5 minutos)

```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git
cd neolend-planificacion
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py             # todo debe salir en verde
```

Luego:
1. Abre **tu archivo personal** en `docs/equipo/<TU_NOMBRE>.md`.
2. Abre **dos sesiones de agente** (Claude Code o Codex; ambos leen `AGENTS.md`) y pega en cada una su prompt (sesión A y sesión B) de tu archivo.
3. El agente ya sabe qué hacer: lee `AGENTS.md`, tu archivo, la `SPEC.md` de tus servicios y los `contracts/`.

> Si una decisión **requiere a un humano**, está **solo** en [`DECISIONES_HUMANAS.md`](DECISIONES_HUMANAS.md). Todo lo demás ya está decidido.

---

## 1. Reparto de trabajo (al azar, semilla `20261208`)

| Paquete | Persona | Servicios / entregables | MVP | Peso en la nota |
|---|---|---|---|---|
| **P1** | **Jhon** | `services/solicitudes` (CQRS + Event Sourcing, saga, decisión automática, revisión manual) + app móvil web + consola del analista | MVP 1 | **60 %** (crítico) |
| **P2** | **Nicole** | `services/scoring` (motor de scoring, SHAP, blue/green del modelo, circuit breaker del buró) + `services/educacion` (gamificación) | MVP 1 + MVP 3 | 60 % + 10 % |
| **P3** | **Alvaro** | `services/desembolsos` (multicanal) + `services/cobranza` (ciclo completo) | MVP 2 | 10 % |
| **P4** | **Franco** | `services/fraude` (biometría vs. identidades robadas) + `services/inversionistas` (portal en tiempo real) | MVP 3 | 10 % |
| **P5** | **Juanjo** | `services/auditoria` (trazabilidad firmada para la Superintendencia) + integración E2E + evidencias + documento final | MVP 4 + entrega | 20 % + entrega |

Ya lo dejó hecho el planificador (y queda **congelado**): contratos, librería común, bus de eventos, simulador de APIs externas, scripts, CI, ADRs y diagramas.

Detalle en [`docs/plan/02_ASIGNACION.md`](docs/plan/02_ASIGNACION.md).

## 2. Prioridades (no negociables)

1. **MVP 1 vale el 60 %.** Si alguien termina antes, ayuda a P1 o P2.
2. **MVP 4 vale el 20 %** (los porcentajes son acumulativos: 60, 70, 80 y 100). Es el segundo en importancia.
3. MVP 2 y MVP 3 valen 10 % cada uno.
4. Un MVP **no cuenta** si no tiene pruebas en verde y una evidencia (captura) en el documento.

## 3. Cronograma (resumen; detalle en `docs/plan/01_CRONOGRAMA.md`)

| Hora | Hito | Prueba que lo demuestra |
|---|---|---|
| 19:15 | Arranque: entorno listo y 2 sesiones de agente por persona | `python tools/doctor.py` |
| 19:50 | **CP1**: la mayoría de las tareas T en verde | `python tools/test_all.py --solo <servicio>` |
| 20:25 | **CP2**: todas las T en verde + tareas A en curso; E2E del MVP 1 en verde | `python tools/test_all.py` y `--e2e --mvp 1` |
| 20:25–20:50 | **Pruebas manuales humanas**: propias y cruzadas | `docs/plan/07_PRUEBAS_MANUALES.md` |
| 20:50 | **CP3 / congelamiento**: E2E de todos los MVP | `python tools/test_all.py --e2e` |
| 20:58 | Capturas listas (guion de demo) | `docs/entregable/EVIDENCIAS.md` |
| 21:08 | Documento subido al LMS | — |

## 4. Mapa del repositorio

```
AGENTS.md                 ← reglas para TODOS los agentes de IA (léelo primero)
DECISIONES_HUMANAS.md     ← lo ÚNICO que debe decidir/hacer una persona
docs/plan/                ← resumen del kata, cronograma, asignación, pruebas automáticas y MANUALES, riesgos
docs/equipo/              ← instrucciones personales + prompt para el agente de cada persona
docs/estado/              ← cada persona actualiza SOLO su archivo de estado
docs/arquitectura/        ← C4, pipeline de scoring, Event Sourcing, circuit breaker, despliegue activo-activo, ADRs
docs/entregable/          ← informe LaTeX (misma estructura del informe anterior), guía, lista de capturas
contracts/                ← contratos congelados: eventos (JSON Schema), APIs, datos de prueba, firma digital
libs/neolend_common/      ← librería común (eventos, bus, firma Ed25519, AES-256-GCM, personas de prueba)
plataforma/bus/           ← bus de eventos (puerto 8000), ya implementado
plataforma/simulador/     ← simulador de APIs externas (buró SOAP, billeteras, etc.; puerto 8009), ya implementado
services/<servicio>/      ← un microservicio por carpeta, cada uno con su SPEC.md y su base de datos
tests/e2e/                ← pruebas de aceptación de punta a punta por MVP
tools/                    ← doctor, run_all, test_all, check_contracts
```

## 5. Puertos

| Servicio | Puerto | Responsable |
|---|---|---|
| bus | 8000 | planificador (congelado) |
| solicitudes | 8001 | P1 Jhon |
| scoring | 8002 | P2 Nicole |
| fraude | 8003 | P4 Franco |
| desembolsos | 8004 | P3 Alvaro |
| cobranza | 8005 | P3 Alvaro |
| inversionistas | 8006 | P4 Franco |
| educacion | 8007 | P2 Nicole |
| auditoria | 8008 | P5 Juanjo |
| simulador | 8009 | planificador (congelado) |

## 6. Comandos clave

```bash
python tools/doctor.py                      # verifica el entorno
python tools/check_contracts.py             # valida contratos y ejemplos
python tools/test_all.py                    # pruebas de lib, plataforma y servicios (cada uno por separado)
python tools/test_all.py --solo scoring     # pruebas de un solo servicio
python tools/run_all.py                     # levanta TODO en local (Ctrl+C para detener)
python tools/test_all.py --e2e              # levanta todo y corre las pruebas E2E
```
