# Estrategia de circuit breaker para el buró de crédito (inciso a del contexto)

**Problema:** el buró nacional corre en un mainframe IBM Z con una API SOAP del año 2000: **10 consultas/s** como máximo y latencias frecuentes de **8 a 15 s**. Con más de 2 M de solicitudes al año (más de 5.500 por día de media y picos de varias decenas por segundo) no se puede depender de él de forma síncrona y sin protección.

## Capas de protección (de afuera hacia adentro)
| # | Mecanismo | Parámetro | Por qué |
|---|---|---|---|
| 1 | **Caché inteligente** (por documento) | fresca **24 h**; *stale* hasta **30 días** solo como respaldo; *single-flight* | El buró actualiza los datos mensualmente: una consulta de ayer sigue siendo válida. Evita el 60–80 % de las llamadas |
| 2 | **Rate limiter** (token bucket) | **9 req/s** por región, ráfaga 9 (producción: límite distribuido con Redis, 5 req/s por región) | No superar el límite contractual de 10/s (margen del 10 %) |
| 3 | **Bulkhead** | máximo **10** llamadas concurrentes | Un buró lento no consume todos los hilos o conexiones del scoring |
| 4 | **Timeout** | **20 s** por llamada | Por encima de la latencia normal (8–15 s) y por debajo del presupuesto de 60 s |
| 5 | **Circuit breaker** | ventana de 10 llamadas; abre con ≥ 50 % de fallos (mínimo 5), **5 fallos seguidos** u ≥ 80 % de llamadas lentas (> 15 s); abierto 30 s; semiabierto con 3 llamadas de prueba | Deja de golpear un sistema caído y responde de inmediato con el respaldo |
| 6 | **Respaldo (fallback)** | caché *stale* → `CACHE_VENCIDA`; sin caché → `NO_DISPONIBLE` + imputación por media + `datos_degradados` | El scoring **sigue funcionando** con fuentes alternativas (es el propósito de NeoLend) |
| 7 | **Política de riesgo** | con datos degradados solo se aprueba automáticamente si el puntaje es ≥ 680; si no, revisión humana | Controla el riesgo del modo degradado |

## Máquina de estados
```mermaid
stateDiagram-v2
  [*] --> CERRADO
  CERRADO --> ABIERTO: ≥50% fallos (ventana 10) | 5 fallos seguidos | ≥80% lentas
  ABIERTO --> SEMI_ABIERTO: pasaron 30 s
  SEMI_ABIERTO --> CERRADO: 3 llamadas de prueba exitosas
  SEMI_ABIERTO --> ABIERTO: 1 fallo
  note right of ABIERTO
    No se llama al buró.
    Respuesta inmediata con caché
    (stale ≤ 30 días) o NO_DISPONIBLE.
  end note
```

## Secuencia de una consulta
```mermaid
sequenceDiagram
  participant S as scoring
  participant C as Caché
  participant B as CircuitBreaker
  participant R as RateLimiter
  participant M as Buró SOAP (IBM Z)
  S->>C: get(documento)
  alt fresca (< 24 h)
    C-->>S: datos (CACHE)
  else no hay o vencida
    S->>B: ¿permitido?
    alt ABIERTO
      B-->>S: no → caché stale (CACHE_VENCIDA) o NO_DISPONIBLE
    else CERRADO / SEMI_ABIERTO
      S->>R: tomar token (espera máx. 2 s)
      R-->>S: ok
      S->>M: ConsultarHistorial (timeout 20 s)
      alt respuesta OK
        M-->>S: XML
        S->>C: put(documento, datos)
        S->>B: éxito
      else Fault / timeout
        S->>B: fallo (puede ABRIR)
        S->>C: get_stale(documento)
      end
    end
  end
```

## Cómo se demuestra en el MVP (evidencia E-1.6)
1. `python tools/run_all.py` (modo `rapido`) o `--modo-buro realista` para ver latencias reales de 8–15 s.
2. `POST :8009/v1/control/buro {"modo": "caido"}` → 5 o más evaluaciones → `GET :8002/v1/dependencias` muestra `ABIERTO`, y las respuestas siguen llegando en menos de 1 s.
3. `{"modo": "normal"}` + esperar 30 s → `SEMI_ABIERTO` → 3 éxitos → `CERRADO`.
4. GABRIELA (buró siempre falla) → `DATOS_DEGRADADOS` → revisión manual.
5. La prueba E2E `test_mvp1_circuit_breaker_del_buro` lo automatiza.

## En producción
Resilience4j o un *sidecar* (Envoy con outlier detection) por instancia, rate limit global en Redis compartido por región, caché en Redis con TTL y precalentamiento (al recibir la solicitud se dispara la consulta al buró en paralelo con OCR y fraude), cola de reintentos asíncrona para revalidar en segundo plano las decisiones tomadas con datos degradados, y métricas y alertas (Prometheus/Grafana) sobre el estado del circuito.
