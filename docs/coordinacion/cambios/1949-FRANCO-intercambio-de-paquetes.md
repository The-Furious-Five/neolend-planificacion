# Intercambio de paquetes de trabajo: Franco ↔ Jhon

- **Fecha:** 08/12/2026, 19:49
- **Acuerdo entre Franco y Jhon:** cada uno desarrolla el paquete que el plan le asignó al otro.

| Paquete | Misión | Carpetas | Asignado en el plan (`docs/equipo/`) | **Lo desarrolla** |
|---|---|---|---|---|
| **P1** | MVP 1: solicitud, saga, Event Sourcing, decisión automática, revisión manual, app y consola del analista | `services/solicitudes` (8001) | Jhon | **Franco** |
| **P4** | MVP 3: fraude biométrico y portal de inversionistas | `services/fraude` (8003), `services/inversionistas` (8006) | Franco | **Jhon** |

## Qué cambia y qué no

- **Contratos, puertos, carpetas y reglas de `AGENTS.md`:** no cambian. Solo cambia quién hace cada paquete.
- **Archivos de estado:** se mantienen los nombres para no romper `tools/generar_informe.py` (que lee P1 → `docs/estado/JHON.md`, P4 → `docs/estado/FRANCO.md`):
  - `docs/estado/JHON.md` = estado de **P1**, lo actualiza **Franco**.
  - `docs/estado/FRANCO.md` = estado de **P4**, lo actualiza **Jhon**.
- **Rama y commits de P1:** rama `feature/franco-p1`; commits con prefijo `[P1]` y autor git de Franco (`SkyWing`). Franco hace el merge a `main`.
- **Consultas:** dudas sobre `solicitudes` (API, eventos, pantallas `/app`, `/analista`, `/pos`) → **Franco**. Dudas sobre `fraude` e `inversionistas` → **Jhon**.

## Pedido a quien mantiene el informe (`tools/` y `docs/entregable/`)

`tools/generar_informe.py` asigna `PERSONAS = {"P1": "Jhon", ..., "P4": "Franco"}` y atribuye cada commit por el nombre del autor:

1. La tabla de tareas mostraría **P1 bajo "Jhon"** y **P4 bajo "Franco"**, al revés de quién las hizo.
2. Los commits de P1 hechos por Franco tienen autor `SkyWing`, así que no se reconocen como "Franco".

Propuesta: reflejar el intercambio en el informe (por ejemplo `"P1": "Franco", "P4": "Jhon"` y reconocer el autor `SkyWing` como Franco, o una nota en `docs/entregable/informe/datos.tex`). No lo modifico porque está fuera de mi paquete (`AGENTS.md` §2).
