# Especificación de firma digital y cifrado (ADR-008)

## Firma del sistema (Ed25519)
1. Tomar el objeto a firmar **sin** el campo `firma` (`neolend_common.cripto.sin_firma(datos)`).
2. JSON canónico: `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`.
3. `hash_sha256 = sha256(json_canonico).hexdigest()`.
4. `firma = Ed25519.sign(bytes.fromhex(hash_sha256))` → base64 estándar.
5. Bloque resultante:
```json
"firma": {"algoritmo": "Ed25519", "clave_id": "scoring-region-a-1", "hash_sha256": "<64 hex>", "firma_b64": "<base64>"}
```
Implementación lista: `neolend_common.cripto.Firmador(...).firmar(obj)` y `verificar_firma(clave_publica_b64, obj, bloque)`.
Vector de prueba: `vector_prueba.json`. Tu implementación debe reproducir **exactamente** `hash_sha256` y `firma` (Ed25519 es determinista).

### ¿Quién firma qué?
| Firmante | Qué firma | Clave | Dónde publica la clave pública |
|---|---|---|---|
| scoring | cada evaluación (`ScoreCalculado.datos`) | `services/scoring/data/claves/scoring_ed25519.key` | `GET /v1/claves-publicas` |
| auditoria | cada registro de la cadena + cada paquete de traza o reporte | `services/auditoria/data/claves/auditoria_ed25519.key` | `GET /v1/claves-publicas` |
En producción las claves viven en un HSM o KMS por región (ADR-008). En el MVP son archivos con permisos 600, que **no** se suben a git.

## Cifrado en reposo (AES-256-GCM)
- `neolend_common.cripto.CifradorAES.desde_archivo(ruta)` y luego `.cifrar(dict|str|bytes)`, que devuelve `"v1:<nonce_b64>:<ct_b64>"`.
- Se aplica a: datos financieros y personales en auditoría (payload completo), plantillas biométricas en fraude y número de cuenta en desembolsos.
- AAD recomendado: el identificador del registro (`b"AUD-..."`), para que un texto cifrado no pueda moverse a otra fila.

## Cadena de hashes (inmutabilidad)
`hash_registro = sha256(hash_anterior + hash_evento + str(secuencia) + registrado_en)`; el primer `hash_anterior` es `"0"*64`.
Ver `services/auditoria/SPEC.md`.
