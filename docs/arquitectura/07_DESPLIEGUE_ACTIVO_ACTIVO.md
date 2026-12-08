# Diagrama de despliegue activo-activo (dos regiones geográficas)

**Requisitos:** continuidad ante desastres con las **dos regiones activas a la vez** y **residencia de datos** (la biometría nunca sale del país). Por eso las **dos regiones están dentro del país**: por ejemplo, la región A en un centro de datos o región cloud del eje central y la región B en otra ciudad, a más de 300 km, en otra zona sísmica y en otra red eléctrica.

```mermaid
flowchart TB
  classDef r fill:#e8f1fb,stroke:#1168bd
  classDef g fill:#fff,stroke:#333
  U["Usuarios: app, comercios, analistas, fondos, regulador"]
  DNS["DNS global con health checks<br/>(latencia + geolocalización, failover &lt; 60 s)"]
  U --> DNS
  DNS --> WA & WB
  subgraph RA["REGIÓN A (activa) · dentro del país"]
    WA["WAF + API Gateway"]
    subgraph KA["Clúster Kubernetes A (3 zonas)"]
      SA["solicitudes · scoring BLUE/GREEN · fraude · desembolsos<br/>cobranza · inversionistas · educacion · auditoria<br/>(≥ 2 réplicas por servicio, HPA)"]
    end
    KFA{{"Kafka A (3 brokers)"}}
    PGA[("PostgreSQL por servicio<br/>primario A + réplica síncrona en otra zona")]
    RDA[("Redis A: caché del buró, rate limit")]
    HSA["HSM/KMS A: claves Ed25519 y AES"]
    WORMA[("Almacenamiento WORM A<br/>ledger de auditoría, 10 años")]
    BIOA[("Biometría cifrada A<br/>NO se replica fuera del país")]
    WA --> SA --> KFA
    SA --- PGA & RDA & HSA & WORMA & BIOA
  end
  subgraph RB["REGIÓN B (activa) · dentro del país"]
    WB["WAF + API Gateway"]
    subgraph KB["Clúster Kubernetes B (3 zonas)"]
      SB["los mismos servicios y versiones"]
    end
    KFB{{"Kafka B (3 brokers)"}}
    PGB[("PostgreSQL por servicio<br/>primario B + réplica")]
    RDB[("Redis B")]
    HSB["HSM/KMS B"]
    WORMB[("WORM B")]
    BIOB[("Biometría cifrada B")]
    WB --> SB --> KFB
    SB --- PGB & RDB & HSB & WORMB & BIOB
  end
  KFA <== "MirrorMaker 2: replicación bidireccional de eventos<br/>(deduplicación por evento_id, campo region)" ==> KFB
  PGA <-. "replicación lógica asíncrona de los datos de referencia" .-> PGB
  BIOA <-. "replicación cifrada SOLO entre regiones del país" .-> BIOB
  BURO["Buró (mainframe)"]
  SA & SB -- "rate limit repartido: 5 + 4 req/s" --> BURO
```

## Decisiones clave (ADR-010)
| Tema | Decisión |
|---|---|
| Enrutamiento | DNS por latencia o geografía; **región "hogar" por solicitud**: la región que recibe la solicitud es dueña del agregado (su `region` va en cada evento) → se evitan escrituras conflictivas del mismo agregado |
| Identificadores | UUID y prefijos globales (sin secuencias locales) → no colisionan entre regiones |
| Eventos | Cada región publica en su Kafka; MirrorMaker 2 replica a la otra; los consumidores son **idempotentes** (`evento_id`) → al-menos-una-vez sin duplicar efectos |
| Datos | Base por servicio y por región; los modelos de lectura (portal de inversionistas, auditoría) se construyen en **ambas** regiones a partir de los eventos replicados |
| Auditoría | Cada región firma con su clave (`clave_id` por región); ledger WORM en ambas; raíz de Merkle diaria intercambiada y firmada → integridad verificable entre regiones |
| Modelo ML | Mismo registro de modelos; el blue/green se ejecuta **región por región** (primero B y luego A) → nunca hay caída total |
| Buró | Límite de 10 req/s repartido (5 + 4 + 1 de margen) con Redis por región |
| Falla de una región | El DNS retira la región en menos de 60 s; la otra absorbe el 100 % (capacidad N+1: cada región dimensionada para el 100 % del pico); las sagas en vuelo de la región caída se reanudan desde su event store cuando vuelve (RPO ≈ segundos por la replicación de Kafka; RTO < 5 min) |
| Residencia | Biometría y datos personales solo en las 2 regiones del país; no se usa ningún servicio de reconocimiento facial extranjero (ADR-009) |

## Cómo se demuestra en local (tarea A7 de P5)
```bash
python tools/run_all.py --region region-a --puerto-base 8000 --bus-par http://localhost:9000
python tools/run_all.py --region region-b --puerto-base 9000 --bus-par http://localhost:8000
```
Una solicitud hecha en la región A (`:8001/app`) aparece en la auditoría de la región B (`:9008/v1/trazas/{id}`): los eventos se replicaron entre buses con deduplicación por `evento_id` (ver `GET :8000/v1/estadisticas` → `replicacion`).
