# Registro de decisiones de arquitectura (ADR)

Todas aceptadas el 08/12/2026 por el equipo (planificación). Formato: contexto, decisión, alternativas, consecuencias y cómo se verifica.

| ADR | Decisión | Estado |
|---|---|---|
| [ADR-001](ADR-001.md) | Microservicios orientados a eventos con saga orquestada | Aceptada |
| [ADR-002](ADR-002.md) | Monorepo con una carpeta por microservicio | Aceptada |
| [ADR-003](ADR-003.md) | Stack único: Python 3.10+, FastAPI, SQLite y un solo entorno virtual | Aceptada |
| [ADR-004](ADR-004.md) | Una base de datos por servicio | Aceptada |
| [ADR-005](ADR-005.md) | CQRS + Event Sourcing para las solicitudes de crédito | Aceptada |
| [ADR-006](ADR-006.md) | Outbox, entrega al-menos-una-vez y consumidores idempotentes | Aceptada |
| [ADR-007](ADR-007.md) | Despliegue blue/green del modelo de scoring sin tiempo de inactividad | Aceptada |
| [ADR-008](ADR-008.md) | Firma Ed25519 sobre JSON canónico, cadena de hashes y cifrado AES-256-GCM | Aceptada |
| [ADR-009](ADR-009.md) | Residencia de datos biométricos: motor local y plantillas cifradas | Aceptada |
| [ADR-010](ADR-010.md) | Despliegue activo-activo en dos regiones dentro del país | Aceptada |
| [ADR-011](ADR-011.md) | La app móvil se entrega como web app adaptable (mobile-first) | Aceptada |
| [ADR-012](ADR-012.md) | Protección del buró: circuit breaker, rate limiter, bulkhead y caché | Aceptada |
| [ADR-013](ADR-013.md) | Modelo explicable (regresión logística + SHAP exacto) y auditoría de sesgo | Aceptada |
| [ADR-014](ADR-014.md) | Contratos primero, simulador de externos y datos de prueba deterministas | Aceptada |
