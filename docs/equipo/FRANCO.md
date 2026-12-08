# Franco: paquete P4

**Tu misión:** MVP 3 (detección de fraude biométrico y portal de inversionistas en tiempo real).
**Tus carpetas:** `services/fraude` (puerto 8003) y `services/inversionistas` (puerto 8006) y `docs/estado/FRANCO.md`. No toques nada más (`AGENTS.md` §2).

## 0. Preparación (19:05–19:15)
```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git && cd neolend-planificacion
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py
```
Luego marca `[x] Preparación` en `docs/estado/FRANCO.md`, haz commit y push (así verificas que tienes permiso de escritura, punto H1).

## 1. Trabaja con DOS sesiones de agente en paralelo
Abre dos terminales o ventanas de tu agente (Claude Code o Codex; ambos leen `AGENTS.md`) en el mismo repo y pega un prompt en cada una.
Las dos sesiones tocan **carpetas distintas**, así que no chocan. Tú revisas, corres pruebas y haces push.

### Sesión A (fraude)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Franco, paquete P4.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/fraude/ y docs/estado/FRANCO.md).
2) Lee docs/equipo/FRANCO.md (sección de tareas T1 a T3), services/fraude/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T1 a T3 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo fraude` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/FRANCO.md y haz git add (solo mis carpetas), commit "[P4] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/FRANCO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

### Sesión B (inversionistas)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Franco, paquete P4.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/inversionistas/ y docs/estado/FRANCO.md).
2) Lee docs/equipo/FRANCO.md (sección de tareas T4 a T7), services/inversionistas/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T4 a T7 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo inversionistas` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/FRANCO.md y haz git add (solo mis carpetas), commit "[P4] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/FRANCO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
IMPORTANTE: en esta sesión SOLO toca services/inversionistas/ (la SPEC está en services/inversionistas/SPEC.md).
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

## 2. Tareas, horarios y pruebas
| # | Tarea | Hora objetivo | Pruebas que la cierran |
|---|---|---|---|
| T1 **(OBLIGATORIA)** | fraude: dominio (similitud coseno, reglas, puntaje de riesgo) + carga cifrada de identidades robadas | 19:45 | unitarias + cifrado |
| T2 **(OBLIGATORIA)** | fraude: `POST /v1/verificaciones` (fake/http) + `FraudeEvaluado` + `GET` | 20:05 | las 8 personas coinciden con lo esperado; sin biometría en respuesta ni evento |
| T3 | fraude: velocidad, ilegible, `/v1/identidades-robadas`, `/v1/estadisticas` | 20:20 | unitarias e integración |
| T4 **(OBLIGATORIA, sesión B)** | inversionistas: proyección por eventos (idempotente) + asignación de fondo | 19:55 | integración con los eventos de ejemplo |
| T5 **(OBLIGATORIA)** | inversionistas: métricas (TIR por bisección, PAR30 por segmento, flujo proyectado, exposición y pérdida esperada) + `GET /v1/metricas` | 20:20 | unitarias + contrato |
| T6 **(OBLIGATORIA para capturas)** | inversionistas: SSE `/v1/stream` + página `/portal` | 20:35 | SSE emite métricas |
| T7 | inversionistas: métricas por fondo `/v1/fondos/{id}/metricas` | 20:45 | integración |

Comando de pruebas: `python tools/test_all.py --solo <servicio>` · Todo: `python tools/test_all.py` · Sistema: `python tools/run_all.py` y luego `python tools/test_all.py --e2e`.

## 3. Checkpoints (actualiza `docs/estado/FRANCO.md`)
- **19:50 CP1**: dominio y unitarias en verde.
- **20:25 CP2**: API, eventos e integración en verde.
- **20:25–20:50**: pruebas manuales (sección 8 y ronda cruzada de `docs/plan/07_PRUEBAS_MANUALES.md`).
- **20:50 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones de P0).
- **20:58**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-3.1 DIEGO bloqueado por fraude, E-3.2 HUGO sospechoso → revisión, E-3.3 portal con KPIs, E-3.4 portal actualizándose en vivo tras un pago o desembolso

## 5. Plan B (decidido de antemano)
Si a las 20:20 el portal no está: `GET /v1/metricas` con TIR y PAR30 es el mínimo; la captura se toma del JSON. Si fraude se atrasa: reglas 1 y 2 (documento robado y biometría) son el mínimo.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.

## 7. Nivel avanzado (OBLIGATORIO en cuanto terminen las tareas T: el kata exige complejidad media o alta)
Con Claude Code o Codex las tareas T se terminan rápido, así que **el objetivo real del paquete incluye estas tareas A**.
Orden: A1 → A2 → … Cada una con sus pruebas automáticas, commit y push. Pídele a tu agente: *"git pull; implementa la siguiente tarea A pendiente de docs/equipo/FRANCO.md con sus pruebas"*.
Si una tarea A choca con el contrato (`contracts/`), **no cambies el contrato**: implementa la parte interna y anótalo en tu archivo de estado.

| # | Tarea avanzada | Pruebas automáticas que la cierran |
|---|---|---|
| A1 | **Detección de redes de fraude (grafo)**: grafo documento ↔ teléfono ↔ dispositivo construido con las verificaciones; si un teléfono o dispositivo conecta ≥ 3 documentos distintos → regla `RED_DE_FRAUDE` (ya está en el contrato) → SOSPECHOSO; `GET /v1/redes/{documento}` devuelve la componente conexa (nodos y aristas) | 3 documentos con el mismo teléfono → la tercera verificación activa la regla |
| A2 | **Índice vectorial** para escalar la base de identidades robadas: opción `FRAUDE_SINTETICAS=10000` que genera 10.000 plantillas sintéticas al iniciar; índice por cubetas (LSH con 8 hiperplanos aleatorios con semilla fija) y comparación exacta solo dentro de la cubeta y sus vecinas; **p95 < 50 ms** | mismo resultado que la búsqueda lineal para las 8 personas; medición de p95 |
| A3 | **Explicación del riesgo de fraude** para el analista: `GET /v1/verificaciones/{id}/explicacion` → reglas, similitud, identidad robada más cercana (solo su documento enmascarado y la fuente, nunca la plantilla) | sin plantilla en la respuesta |
| A4 | Inversionistas: **análisis de cosechas (vintages)**: por mes de desembolso, % de capital en PAR30 en cada mes posterior → `GET /v1/cosechas` | cohortes correctas con datos sintéticos |
| A5 | Inversionistas: **pruebas de estrés** `POST /v1/escenarios {"multiplicador_pd": 1.5, "lgd": 0.7}` → pérdida esperada, TIR ajustada y flujo bajo el escenario (sin modificar el estado real) | con multiplicador 1, igual a la base |
| A6 | Inversionistas: **límites por fondo** (máximo 25 % de la cartera del fondo en banda C y máximo 5 % en un solo deudor); si un crédito rompe un límite → siguiente fondo elegible; `GET /v1/fondos/{id}` muestra la utilización de los límites | asignación respeta límites |
| A7 | Inversionistas: **historia de métricas** (snapshot en cada evento, tabla `historia_metricas`) + gráfico de línea de cartera y PAR30 en `/portal` (`<canvas>` sin librerías) | la historia crece con los eventos |

## 8. Pruebas manuales (las hace una PERSONA, no el agente)
La IA no detecta bien los problemas de experiencia de uso, de textos, de números "raros" ni de flujos entre pantallas. Haz esta lista **tú mismo** entre las 20:25 y las 20:45, con todo levantado (`python tools/run_all.py`).
Por cada fallo, crea `docs/coordinacion/bugs/<HHMM>-FRANCO-<servicio>.md` con la plantilla de `docs/plan/07_PRUEBAS_MANUALES.md` y avisa por chat al dueño.

1. `python tools/run_all.py`. En la app solicitar como **DIEGO** → rechazado. Abrir **http://localhost:8003/docs** → `GET /v1/verificaciones/{id}` → `FRAUDE` con las reglas correctas. **Revisar con ojo humano** que en ninguna respuesta aparezca la plantilla biométrica (buscar "plantilla" con Ctrl+F en el JSON).
2. **HUGO** → la app dice "en revisión" y la consola del analista muestra `FRAUDE_SOSPECHOSO` con similitud 0,88.
3. Hacer 3 solicitudes con el mismo teléfono y documentos distintos (ANA, ELENA y uno inventado como 12345678) → la tercera queda SOSPECHOSA por velocidad o red. ¿Tiene sentido para un humano?
4. Abrir **http://localhost:8006/portal** en una pestaña y, en otra, aprobar créditos (ANA y ELENA desde la app; CARLA desde el analista) → el portal **se actualiza solo** (sin recargar) en pocos segundos.
5. Verificar con una calculadora: para un crédito de 300 a 2 % en 6 cuotas, la TIR anual mostrada es ≈ 26,8 %. La cartera vigente coincide con la suma de los créditos desembolsados.
6. Hacer que P3 corra `evaluar-cartera` con una fecha +40 días → en el portal sube el **PAR30** del segmento correcto (banda y zona de ese cliente).
7. Cambiar el selector de fondo → las cifras cambian y suman el total.
8. Revisar la legibilidad del portal: unidades (USD, %), decimales, títulos claros y que no haya `NaN` ni `undefined`.
