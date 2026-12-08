# Pruebas manuales humanas (complementan las automáticas)

Las pruebas automáticas (unitarias, de integración, de contrato y E2E) las escriben y corren los agentes.
Las **pruebas manuales** las hacen **personas**, porque hay errores que la IA no ve bien: textos confusos o con faltas, números que "no cuadran" a simple vista, pantallas rotas en el móvil, flujos entre pantallas, mensajes que revelan información sensible o tiempos que *se sienten* lentos.

## 1. Tres rondas
| Hora | Ronda | Quién | Qué |
|---|---|---|---|
| 20:25–20:40 | **Ronda 1: propia** | cada persona, con su servicio | Su lista de la sección 8 de `docs/equipo/<NOMBRE>.md` |
| 20:40–20:50 | **Ronda 2: cruzada** | rotación (tabla siguiente) | Prueba **exploratoria** del servicio de otra persona, 10 minutos, usando la misión de abajo |
| 20:50–20:55 | **Ronda 3: guion de demo completo** | P5 Juanjo maneja y los demás miran | El recorrido de la sección 4 de punta a punta (de aquí salen casi todas las capturas) |

### Rotación de la prueba cruzada (nadie prueba lo suyo)
| Prueba | Servicio a probar | Misión (charter) |
|---|---|---|
| Jhon (P1) | scoring + academia (P2) | "Intenta que el score sea injusto, inexplicable o lento; tumba el buró y mira qué pasa" |
| Nicole (P2) | desembolsos + cobranza (P3) | "Intenta que se desembolse dos veces, que un recordatorio llegue mal o con montos raros" |
| Alvaro (P3) | fraude + portal (P4) | "Intenta engañar al antifraude y encontrar cifras del portal que no cuadren" |
| Franco (P4) | auditoría (P5) | "Intenta manipular un registro sin que se note y encontrar una traza incompleta" |
| Juanjo (P5) | app + analista (P1) | "Usa la app como un cliente real desde el celular, comete errores y rompe el flujo" |

## 2. Plantilla de bug (un archivo por bug: `docs/coordinacion/bugs/<HHMM>-<QUIEN>-<servicio>.md`)
```markdown
# [P0|P1|P2] <título corto>
- Servicio: <servicio>   Dueño: <nombre>   Reporta: <nombre>   Hora: HH:MM
- Pasos para reproducir:
  1. ...
- Esperado: ...
- Obtenido: ... (pegar el JSON o la captura)
- Estado: ABIERTO | CORREGIDO (commit abc123)
```
Severidad: **P0** rompe un MVP o un E2E (se corrige ya); **P1** es visible en la demo o en una captura (se corrige antes de las 20:55); **P2** es cosmético (se anota en el documento como mejora futura).
Para corregir: el dueño le pasa el archivo del bug a su agente ("corrige este bug y agrega una prueba automática que lo cubra"), hace commit, push y marca CORREGIDO.

## 3. Lista común para todas las pantallas (también se revisa en la ronda 2)
- [ ] Sin errores en la consola del navegador (F12 → Console).
- [ ] Textos en español correcto, con acentos y ñ, sin códigos internos visibles para el cliente.
- [ ] Dinero con 2 decimales y USD; porcentajes con el símbolo %; fechas legibles.
- [ ] En modo móvil (DevTools, 390 × 844) no hay scroll horizontal y los botones son tocables.
- [ ] Ante un error del servidor, la pantalla muestra un mensaje amable (no un stack trace).
- [ ] Recargar la página no rompe nada ni duplica operaciones.
- [ ] Ninguna pantalla ni respuesta muestra datos biométricos, claves o cuentas completas.

## 4. Guion de demo completo (Ronda 3, en el orden del documento)
1. `python tools/run_all.py` (P5) y abrir: app `:8001/app`, analista `:8001/analista`, portal `:8006/portal`, academia `:8007/academia` y consola del regulador `:8008/consola-regulador`.
2. **MVP 1**: ANA en la app → aprobada en menos de 90 s (**E-1.2**). CARLA → en revisión → el analista ve el SHAP (**E-1.3**) → aprueba. BRUNO → rechazado. ELENA (sin buró) → aprobada: inclusión financiera.
3. **MVP 1 resiliencia**: simulador → buró "caído" → GABRIELA → `DATOS_DEGRADADOS`; `/v1/dependencias` con el CB abierto (**E-1.6**). Blue/green v1 → v2 con solicitudes en curso (**E-1.7**).
4. **MVP 2**: desembolsos de ANA (billetera) y ELENA (corresponsal, con código) (**E-2.1**). Cobranza con viaje en el tiempo → recordatorios (**E-2.4**) → pago → acuerdo o reestructura.
5. **MVP 3**: DIEGO bloqueado (**E-3.1**), HUGO a revisión (**E-3.2**). El portal se actualiza en vivo (**E-3.3** y **E-3.4**). FABIO hace un curso → con v2 su score pasa de C a B (**E-3.6**).
6. **MVP 4**: consola del regulador con la traza de ANA y de CARLA (**E-4.1**), verificación de la cadena (**E-4.2**), manipulación detectada (**E-4.3**), reporte firmado y enviado (**E-4.4**) y sesgo (**E-4.5**).
7. Cerrar con `python tools/test_all.py --e2e` en verde (**E-5.2**) y el CI de GitHub en verde (**E-5.3**).
