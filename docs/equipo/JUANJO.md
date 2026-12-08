# Juanjo: paquete P5

**Tu misión:** MVP 4 (20 %): trazabilidad auditada y firmada para la Superintendencia + integración E2E + documento final.
**Tus carpetas:** `services/auditoria` (puerto 8008) + `tests/e2e/` + `docs/entregable/` + `tools/` (solo agregar) y `docs/estado/JUANJO.md`. No toques nada más (`AGENTS.md` §2).

## 0. Preparación (19:05–19:15)
```bash
git clone https://github.com/The-Furious-Five/neolend-planificacion.git && cd neolend-planificacion
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python tools/doctor.py
```
Luego marca `[x] Preparación` en `docs/estado/JUANJO.md`, haz commit y push (así verificas que tienes permiso de escritura, punto H1).

## 1. Trabaja con DOS sesiones de agente en paralelo
Abre dos terminales o ventanas de tu agente (Claude Code o Codex; ambos leen `AGENTS.md`) en el mismo repo y pega un prompt en cada una.
Las dos sesiones tocan **carpetas distintas**, así que no chocan. Tú revisas, corres pruebas y haces push.

### Sesión A (auditoria)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Juanjo, paquete P5.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar services/auditoria/ y docs/estado/JUANJO.md).
2) Lee docs/equipo/JUANJO.md (sección de tareas T1 a T5), services/auditoria/SPEC.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T1 a T5 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py --solo auditoria` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/JUANJO.md y haz git add (solo mis carpetas), commit "[P5] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/JUANJO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

### Sesión B (integración)
```text
Eres mi agente de desarrollo en el hackathon NeoLend. Yo soy Juanjo, paquete P5.
1) Lee AGENTS.md completo y cúmplelo (sobre todo los límites de §2: SOLO puedes tocar tests/e2e/, tools/ (solo archivos nuevos), docs/entregable/ y docs/estado/JUANJO.md).
2) Lee docs/equipo/JUANJO.md (sección de tareas T6 a T8), tests/e2e/, docs/entregable/, docs/plan/04_ESTRATEGIA_PRUEBAS.md, contracts/README.md y los esquemas de eventos que mi servicio publica o consume.
3) Implementa las tareas T6 a T8 EN ORDEN. En cada tarea: primero las pruebas de la SPEC, después el código, y luego corre
   `python tools/test_all.py` hasta que esté en verde. No borres ni saltes pruebas.
4) Después de cada tarea en verde: actualiza docs/estado/JUANJO.md y haz git add (solo mis carpetas), commit "[P5] Tn: ...", git pull --rebase y git push.
5) No cambies contratos ni agregues dependencias. Si algo del contrato no te cierra, créalo en docs/coordinacion/cambios/ y sigue.
6) Usa neolend_common (eventos, bus, cripto, personas, finanzas) en vez de reescribir esas utilidades.
7) Si a una tarea le pasas el doble del tiempo estimado, avísame y aplica el Plan B del archivo.
8) Al terminar CADA tarea: git pull --rebase y vuelve a leer docs/equipo/JUANJO.md: el planificador puede agregar tareas (sección "Nivel avanzado"). Cuando acabes las obligatorias, sigue con las avanzadas.
IMPORTANTE: en esta sesión NO toques services/; trabaja en tests/e2e/, tools/ (solo archivos nuevos) y docs/entregable/.
Empieza ahora por la primera tarea y muéstrame el resultado de las pruebas al terminar cada una.
```

## 2. Tareas, horarios y pruebas
| # | Tarea | Hora objetivo | Pruebas que la cierran |
|---|---|---|---|
| T1 **(OBLIGATORIA)** | auditoria: libro mayor (tabla, triggers, cadena de hashes, firma por registro, payload AES-256-GCM con AAD) | 19:45 | unitarias de cadena y alteración |
| T2 **(OBLIGATORIA)** | auditoria: consumidor `*` idempotente + verificación de la firma de `ScoreCalculado` | 20:00 | integración con los 5 ejemplos |
| T3 **(OBLIGATORIA)** | auditoria: `GET /v1/trazas/{id}` (dictamen + `firma_paquete`) + `GET /v1/verificacion/cadena` + claves públicas | 20:15 | contrato de traza + firma verificable |
| T4 **(OBLIGATORIA)** | auditoria: reporte de superintendencia (JSON/CSV firmado) + envío al regulador (simulador) + reporte de sesgo | 20:30 | integración |
| T5 | auditoria: `/consola-regulador` (HTML) + `tools/demo_manipulacion.py` | 20:40 | captura E-4.3 |
| T6 **(OBLIGATORIA, sesión B desde las 19:15)** | Integración: correr `python tools/test_all.py` cada 20 min, revisar `docs/estado/*` y avisar al responsable de lo que esté en rojo; completar `docs/entregable/informe/datos.tex` (H3) | continuo | CI en verde |
| T7 **(OBLIGATORIA)** | `tools/load_test.py` (N solicitudes concurrentes, p50/p95, porcentaje bajo 60 s) y `tools/split_repos.sh` (por si aplica H4) | 20:30 | salida del load test para la captura E-5.1 |
| T8 **(OBLIGATORIA)** | 20:25–20:45 correr E2E por MVP; 20:30 ensayo `python tools/generar_informe.py` (verificar que hay `pdflatex`); 21:00 versión final con `python tools/generar_informe.py --pruebas --e2e` (guía: `docs/entregable/PLANTILLA_DOCUMENTO.md`); **21:08 subir al LMS** (H9) | 21:08 | PDF subido |

Comando de pruebas: `python tools/test_all.py --solo <servicio>` · Todo: `python tools/test_all.py` · Sistema: `python tools/run_all.py` y luego `python tools/test_all.py --e2e`.

## 3. Checkpoints (actualiza `docs/estado/JUANJO.md`)
- **19:50 CP1**: dominio y unitarias en verde.
- **20:25 CP2**: API, eventos e integración en verde.
- **20:25–20:50**: pruebas manuales (sección 8 y ronda cruzada de `docs/plan/07_PRUEBAS_MANUALES.md`).
- **20:50 CP3**: E2E de tu MVP en verde → **congelamiento** (solo correcciones de P0).
- **20:58**: tus capturas en `docs/entregable/capturas/`.

## 4. Evidencias que te tocan (ver `docs/entregable/EVIDENCIAS.md`)
E-4.1 traza completa de una solicitud (variables, pesos, decisión y firmas ✔), E-4.2 verificación de cadena válida, E-4.3 manipulación detectada, E-4.4 reporte a la Superintendencia firmado + acuse, E-4.5 reporte de sesgo, E-5.1 load test p95, E-5.2 E2E en verde, E-5.3 CI de GitHub en verde

## 5. Plan B (decidido de antemano)
Si a las 20:30 auditoría está atrasada: cadena + firma + `GET /v1/trazas/{id}` es el mínimo del MVP 4 (sin sesgo ni CSV). El documento NUNCA se retrasa: a las 21:00 se ensambla con lo que haya.

## 6. Si terminas antes
Avisa en el chat y ayuda en este orden: P1 Jhon (MVP 1) → P5 Juanjo (MVP 4) → el que esté más atrasado según `docs/estado/`.

## 7. Nivel avanzado (OBLIGATORIO en cuanto terminen las tareas T: el kata exige complejidad media o alta)
Con Claude Code o Codex las tareas T se terminan rápido, así que **el objetivo real del paquete incluye estas tareas A**.
Orden: A1 → A2 → … Cada una con sus pruebas automáticas, commit y push. Pídele a tu agente: *"git pull; implementa la siguiente tarea A pendiente de docs/equipo/JUANJO.md con sus pruebas"*.
Si una tarea A choca con el contrato (`contracts/`), **no cambies el contrato**: implementa la parte interna y anótalo en tu archivo de estado.

| # | Tarea avanzada | Pruebas automáticas que la cierran |
|---|---|---|
| A1 | **Árbol de Merkle por período** (día o mes): `GET /v1/anclajes?periodo=` → raíz de Merkle de los `hash_registro` del período, **firmada** (sello de tiempo del sistema); `GET /v1/pruebas-inclusion/{registro_id}` → camino de Merkle | la prueba de inclusión verifica; alterar un hash la rompe |
| A2 | **Verificador offline para el regulador** `tools/verificar_traza.py <traza.json> <clave_publica_b64>`: verifica la `firma_paquete`, la firma de scoring (si viene su clave), la continuidad de la cadena y (si viene) la prueba de Merkle **sin acceso a la base** | traza válida → OK; un byte alterado → FALLA |
| A3 | **Rotación de claves**: varias claves con `clave_id` (`auditoria-region-a-1`, `-2`); `POST /v1/admin/claves/rotar`; las firmas antiguas siguen verificándose con su `clave_id` | firmar → rotar → verificar las antiguas y las nuevas |
| A4 | **Retención de 10 años y WORM**: cada registro guarda `retener_hasta` (+10 años); export diario `POST /v1/admin/exportar-worm` a `data/worm/AAAA-MM-DD.jsonl` (cifrado, con permisos 444) + manifiesto firmado | el archivo existe, es de solo lectura y el manifiesto verifica |
| A5 | **Sesgo con significancia estadística**: además de la regla de los 4/5, una prueba z de dos proporciones (p < 0,05) por atributo; el reporte incluye `n`, tasas, `z`, `p_valor` y `alerta` | valores calculados contra un caso a mano |
| A6 | **Pruebas de caos** `tools/caos.py`: con todo levantado, detiene scoring durante 20 s en medio de un load test → las solicitudes van a revisión (`SCORING_NO_DISPONIBLE`) sin errores 500 y el sistema se recupera solo | informe del script |
| A7 | **Demo activo-activo**: `python tools/run_all.py --region region-b --puerto-base 9000 --bus-par http://localhost:8000` y, en la región A, `--bus-par http://localhost:9000` → los eventos se replican entre buses (deduplicación por `evento_id`). Demostrar que la traza de una solicitud hecha en la región A se consulta en la auditoría de la región B | la traza existe en las 2 regiones |

## 8. Pruebas manuales (las hace una PERSONA, no el agente)
La IA no detecta bien los problemas de experiencia de uso, de textos, de números "raros" ni de flujos entre pantallas. Haz esta lista **tú mismo** entre las 20:25 y las 20:45, con todo levantado (`python tools/run_all.py`).
Por cada fallo, crea `docs/coordinacion/bugs/<HHMM>-JUANJO-<servicio>.md` con la plantilla de `docs/plan/07_PRUEBAS_MANUALES.md` y avisa por chat al dueño.

1. `python tools/run_all.py` y hacer en la app (con Jhon) las solicitudes de ANA, CARLA (aprobada por el analista) y DIEGO.
2. Abrir **http://localhost:8008/consola-regulador** → buscar la solicitud de ANA → la línea de tiempo muestra **en orden**: recibida → fraude → score (con **variables de entrada, pesos y SHAP**) → decisión → crédito aprobado → desembolso, con ✔ en las firmas y en la cadena. **Leerlo como si fueras el auditor de la Superintendencia**: ¿se entiende por qué se aprobó? ¿Se ven la versión del modelo y la política?
3. Para CARLA debe verse que la decisión fue **MANUAL** y qué analista la tomó.
4. `python tools/demo_manipulacion.py` → la consola o `GET /v1/verificacion/cadena` muestran ✖ en la secuencia exacta. Tomar la captura.
5. Descargar `GET /v1/reportes/superintendencia?periodo=2026-12&formato=csv` y abrirlo en Excel o Google Sheets: las columnas se separan bien y los acentos se ven bien (UTF-8 con BOM si hace falta).
6. `POST /v1/reportes/superintendencia/enviar` → en el simulador queda el acuse.
7. `GET /v1/reportes/sesgo?periodo=2026-12` → ¿se entiende? ¿Las tasas por género y zona cuadran con lo que se ve en la cola del analista?
8. Correr `python tools/load_test.py --n 50` (modo realista del buró si da el tiempo) → anotar p95 (< 60 s) para la captura E-5.1.
9. Revisar en GitHub (pestaña *Actions*) que el CI esté en verde y tomar la captura E-5.3.
