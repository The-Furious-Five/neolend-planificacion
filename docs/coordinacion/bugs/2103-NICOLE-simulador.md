# [P2] Swagger de POST /v1/control/buro no dice qué modos existen
- Servicio: simulador (plataforma)   Dueño: planificador (congelado)   Reporta: Nicole   Hora: 21:03
- Pasos para reproducir:
  1. Abrir http://localhost:8009/docs → `POST /v1/control/buro` → **Try it out**.
- Esperado: un ejemplo con un modo real (`{"modo": "caido"}`) y la lista de modos válidos (`normal`, `rapido`, `lento`, `realista`, `caido`).
- Obtenido: el ejemplo es `{"modo": "string", "latencia_min_s": 0, "latencia_max_s": 0}`. Hay que adivinar o leer `contracts/apis/simulador.md`; con `"string"` responde 422 `MODO_INVALIDO`. Funciona bien con los modos correctos (pruebas manuales 2 y 3 en verde).
- Nota: `plataforma/` está congelada (AGENTS.md §2), por eso solo se anota como mejora futura.
- Estado: ABIERTO
