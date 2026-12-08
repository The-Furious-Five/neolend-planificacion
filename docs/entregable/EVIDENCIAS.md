# Evidencias (capturas de pantalla) para el documento

**Reglas**
- Cada captura se guarda en `docs/entregable/capturas/` con el **ID** de la columna "Archivo" al inicio del nombre: `E-1.2.png` o `E-1.2_descripcion.png`. Formato: **PNG o JPG de una captura de pantalla real** (navegador o terminal). También se aceptan PDF y SVG (el SVG se convierte solo si la máquina tiene `rsvg-convert`), pero el docente pide capturas de pantalla: prioriza PNG.
- Se toma con todo levantado: `python tools/run_all.py` (en una terminal aparte), después de `git pull`.
- En la captura debe verse **lo indicado en "Qué se debe ver"** (si no se ve, no cuenta como evidencia).
- Hora límite: **20:58** (ver `docs/plan/01_CRONOGRAMA.md`). Después: `git add docs/entregable/capturas/E-*.png && git commit -m "evidencias <NOMBRE>" && git pull --rebase && git push`.
- El informe final (LaTeX, con la misma estructura del informe anterior) inserta cada captura automáticamente y marca en rojo las que faltan: ver `docs/entregable/PLANTILLA_DOCUMENTO.md`.
- Guion completo de la demo, en orden: `docs/plan/07_PRUEBAS_MANUALES.md` (ronda 3).

Puertos: bus 8000 · solicitudes 8001 · scoring 8002 · fraude 8003 · desembolsos 8004 · cobranza 8005 · inversionistas 8006 · educacion 8007 · auditoria 8008 · simulador 8009.

## MVP 1: solicitud, scoring y aprobación automática (60 %)
| Archivo | Responsable | Cómo obtenerla | Qué se debe ver |
|---|---|---|---|
| `E-1.1.png` | Jhon | `http://localhost:8001/app` con la imagen de ANA (`contracts/datos-prueba/documentos/ANA-10000001.svg`), 300 USD, 6 meses, billetera | Formulario completo de la app móvil (ancho de celular) |
| `E-1.2.png` | Jhon | Pulsar **Solicitar** | Estado **APROBADA**, cronómetro **menor a 90 s**, puntaje 792 A, cuota 53,56 |
| `E-1.3.png` | Jhon | Solicitar CARLA (1500 USD, 12 meses, banco) → `http://localhost:8001/analista` | Cola de revisión con CARLA, motivo `MONTO_SUPERA_LIMITE_AUTOMATICO` y **barras SHAP** |
| `E-1.4.png` | Jhon | `GET http://localhost:8001/v1/solicitudes/{id de ANA}/eventos` | Stream de eventos del agregado con `version` 1..n y hashes encadenados |
| `E-1.5.png` | Jhon | `POST http://localhost:8001/v1/admin/proyecciones/reconstruir` y luego `GET /v1/solicitudes/{id}` | `eventos_reaplicados` > 0 y el mismo estado que antes |
| `E-1.6.png` | Nicole | `POST http://localhost:8009/v1/control/buro {"modo":"caido"}` → solicitar GABRIELA y 5 más → `GET http://localhost:8002/v1/dependencias` | Circuit breaker **ABIERTO**, estadísticas de la caché; GABRIELA en revisión por `DATOS_DEGRADADOS` |
| `E-1.7.png` | Nicole | `GET /v1/modelos` → `POST /v1/modelos/desplegar {"version":"v2"}` → `POST /v1/modelos/activar {"color":"GREEN",...}` → `GET /v1/modelos` (puerto 8002), con solicitudes en curso | Antes BLUE v1 y después GREEN v2 activo, con hashes; ninguna solicitud falló |
| `E-1.8.png` | Nicole | `POST http://localhost:8002/v1/evaluaciones` con ANA (o `GET /v1/evaluaciones/{id}`) | Puntaje, banda, PD, 11 contribuciones SHAP y bloque de **firma Ed25519** |

## MVP 2: desembolso y cobranza (70 %)
| Archivo | Responsable | Cómo obtenerla | Qué se debe ver |
|---|---|---|---|
| `E-2.1.png` | Alvaro | `GET http://localhost:8004/v1/desembolsos?credito_id=...` de ANA (billetera) y de ELENA (corresponsal) | Desembolso `REALIZADO` por billetera y orden de retiro con **código de 6 dígitos** |
| `E-2.2.png` | Alvaro | Un crédito con cuenta `FALLA` (ver SPEC de desembolsos) → `GET /v1/desembolsos/{id}` | Reintentos fallidos y **canal de respaldo** usado |
| `E-2.3.png` | Alvaro | `GET http://localhost:8005/v1/prestamos/{credito_id}` de ANA | Cronograma francés de 6 cuotas de 53,56 cada 30 días |
| `E-2.4.png` | Alvaro | `POST http://localhost:8005/v1/procesos/evaluar-cartera {"fecha_corte":"..."}` en varias fechas → `GET http://localhost:8009/v1/notificaciones` | Recordatorios por WhatsApp, SMS y email según los días −3/0/+1/+7 |
| `E-2.5.png` | Alvaro | `POST /v1/acuerdos-pago` o `POST /v1/reestructuraciones` (puerto 8005) | Acuerdo creado o crédito reestructurado (y el 409 si se intenta reestructurar dos veces) |
| `E-2.6.png` | Alvaro | `POST http://localhost:8005/v1/reportes/buro {"periodo":"2026-12"}` → `GET http://localhost:8009/v1/buro/reportes` | Reporte enviado al buró con acuse `BURO-ACK-...` |

## MVP 3: portal de inversionistas, fraude y educación (80 %)
| Archivo | Responsable | Cómo obtenerla | Qué se debe ver |
|---|---|---|---|
| `E-3.1.png` | Franco | Solicitar DIEGO en `/app` (o `GET http://localhost:8003/v1/verificaciones/{id}`) | **RECHAZADA** por `FRAUDE_IDENTIDAD`, similitud 1,0, sin datos biométricos en la respuesta |
| `E-3.2.png` | Franco | Solicitar HUGO → `/analista` | En revisión por `FRAUDE_SOSPECHOSO` (similitud 0,88) |
| `E-3.3.png` | Franco | `http://localhost:8006/portal` | KPIs: TIR, PAR30 por segmento, flujo de caja, exposición y fondos |
| `E-3.4.png` | Franco | Con el portal abierto, registrar un pago (`POST http://localhost:8005/v1/pagos`) o un desembolso | El portal cambia **en vivo** (SSE) sin recargar; idealmente dos capturas antes/después en una imagen |
| `E-3.5.png` | Nicole | `http://localhost:8007/academia` con FABIO | Curso completado, nivel, puntos e insignias |
| `E-3.6.png` | Nicole | Con el modelo v2 activo: FABIO antes (590 C) y después del curso (624 B) | El puntaje de FABIO **sube de C a B** por el curso |

## MVP 4: trazabilidad auditada para la Superintendencia (100 %)
| Archivo | Responsable | Cómo obtenerla | Qué se debe ver |
|---|---|---|---|
| `E-4.1.png` | Juanjo | `http://localhost:8008/consola-regulador` (o `GET /v1/trazas/{id de ANA}`) | Variables de entrada, pesos del modelo, SHAP, decisión final, **firmas ✔** y `firma_paquete` |
| `E-4.2.png` | Juanjo | `GET http://localhost:8008/v1/verificacion/cadena` | Cadena **válida**, número de registros y último hash |
| `E-4.3.png` | Juanjo | `python tools/demo_manipulacion.py` → consola o `/v1/verificacion/cadena` | Cadena **inválida** con la **secuencia exacta** alterada (✖) |
| `E-4.4.png` | Juanjo | `POST http://localhost:8008/v1/reportes/superintendencia/enviar {"periodo":"2026-12"}` → `GET http://localhost:8009/v1/regulador/reportes` | Reporte mensual **firmado** y acuse `SUP-ACK-...` |
| `E-4.5.png` | Juanjo | `GET http://localhost:8008/v1/reportes/sesgo?periodo=2026-12` | Tasas por género, rango de edad y zona, impacto dispar y alertas (regla 4/5) |

## Calidad (pruebas)
| Archivo | Responsable | Cómo obtenerla | Qué se debe ver |
|---|---|---|---|
| `E-5.1.png` | Juanjo | `python tools/load_test.py --n 50` | p50, p95 (**menor a 60 s**) y porcentaje bajo 60 s |
| `E-5.2.png` | Juanjo | `python tools/test_all.py --e2e` | Resumen por componente y E2E en verde (o cuáles fallan, con honestidad) |
| `E-5.3.png` | Juanjo | GitHub → pestaña **Actions** del repositorio | Último workflow `CI` en verde |

## Opcionales (si sobra tiempo; suman en la defensa)
| Archivo | Responsable | Qué se debe ver |
|---|---|---|
| `E-6.1.png` | Juanjo | Demo activo-activo: solicitud en la región A visible en la auditoría de la región B (`:9008`) |
| `E-6.2.png` | Franco | `GET http://localhost:8003/v1/redes` con una red de fraude detectada (tarea avanzada) |
| `E-6.3.png` | Nicole | Canary o rollback automático del modelo (tarea avanzada) |
| `E-6.4.png` | Alvaro | Conciliación de desembolsos o castigo a 180 días (tarea avanzada) |
| `E-6.5.png` | Jhon | Stream SSE de la solicitud o POS de comercios afiliados `/pos` (tarea avanzada) |
