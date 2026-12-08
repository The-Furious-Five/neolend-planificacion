# Alvaro: paquete P3

**Tu misión:** MVP 2 (desembolso multicanal y cobranza completa).
**Tus carpetas:** `services/desembolsos` (puerto 8004) y `services/cobranza` (puerto 8005) y `docs/estado/ALVARO.md`. No toques nada más (`AGENTS.md` §2).

## 0. Preparación (19:05–19:15)
```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git && cd neolend-planificacion
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py
```
Luego marca `[x] Preparación` en `docs/estado/ALVARO.md`, haz commit y push (así verificas que tienes permiso de escritura, punto H1).

## 1. Trabaja con DOS sesiones de agente en paralelo
Abre dos terminales o ventanas de tu agente (Claude Code o Codex; ambos leen `AGENTS.md`) en el mismo repo y pega un prompt en cada una.
Las dos sesiones tocan **carpetas distintas**, así que no chocan. Tú revisas, corres pruebas y haces push.

### Sesión A (desembolsos)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Alvaro, paquete P3.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/desembolsos/ y docs/estado/ALVARO.md).
2) Lee docs/equipo/ALVARO.md (sección de tareas T1 a T3), services/desembolsos/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T1 a T3 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo desembolsos` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/ALVARO.md y haz git add (solo mis carpetas), commit "[P3] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/ALVARO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

### Sesión B (cobranza)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Alvaro, paquete P3.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/cobranza/ y docs/estado/ALVARO.md).
2) Lee docs/equipo/ALVARO.md (sección de tareas T4 a T8), services/cobranza/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T4 a T8 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo cobranza` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/ALVARO.md y haz git add (solo mis carpetas), commit "[P3] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/ALVARO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
IMPORTANTE: en esta sesión SOLO toca services/cobranza/ (la SPEC está en services/cobranza/SPEC.md).
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

## 2. Tareas, horarios y pruebas
| # | Tarea | Hora objetivo | Pruebas que la cierran |
|---|---|---|---|
| T1 **(OBLIGATORIA)** | desembolsos: dominio (canal, respaldo, reintentos, enmascarado) + adaptadores de rieles fake/http | 19:45 | unitarias |
| T2 **(OBLIGATORIA)** | desembolsos: consumidor `CreditoAprobado` idempotente → `DesembolsoRealizado`/`DesembolsoFallido` (cuenta cifrada AES) + `GET` | 20:10 | integración con `ejemplo("CreditoAprobado")`, respaldo y duplicados |
| T3 | desembolsos: confirmación de retiro en corresponsal, reintento manual, `GET /v1/canales` | 20:25 | integración |
| T4 **(OBLIGATORIA, sesión B)** | cobranza: cronograma francés + consumidor `DesembolsoRealizado` → `CronogramaGenerado` | 19:45 | ANA: 6 cuotas de 53,56 que suman un capital de 300 |
| T5 **(OBLIGATORIA)** | cobranza: `POST /v1/pagos` → `PagoRegistrado` | 20:00 | integración |
| T6 **(OBLIGATORIA)** | cobranza: `evaluar-cartera` (recordatorios WhatsApp/SMS/email + `CuotaVencida`) | 20:20 | reglas -3/0/+1/+7/+15/+30 sin duplicados |
| T7 | cobranza: acuerdos de pago + reestructuración | 20:35 | integración |
| T8 | cobranza: reporte a buró + bonificación por `CursoCompletado` | 20:45 | integración |

Comando de pruebas: `python tools/test_all.py --solo <servicio>` · Todo: `python tools/test_all.py` · Sistema: `python tools/run_all.py` y luego `python tools/test_all.py --e2e`.

## 3. Checkpoints (actualiza `docs/estado/ALVARO.md`)
- **19:50 CP1**: dominio y unitarias en verde.
- **20:25 CP2**: API, eventos e integración en verde.
- **20:45 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones).
- **21:00**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-2.1 desembolso por billetera y por corresponsal (con código de retiro), E-2.2 respaldo de canal, E-2.3 cronograma, E-2.4 recordatorios enviados (`GET /v1/notificaciones` del simulador), E-2.5 acuerdo o reestructura, E-2.6 reporte a buró

## 5. Plan B (decidido de antemano)
Si a las 20:25 cobranza va atrasada: entrega T4, T5 y T6 (cronograma, pagos y recordatorios) y deja T7 y T8 documentados como diseño en tu archivo de estado.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.
