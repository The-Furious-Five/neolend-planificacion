import uuid

PREFIJOS = {"SOL", "EVA", "VER", "CRE", "DES", "PAG", "REC", "ACU", "REP", "AUD", "REE", "BON"}


def nuevo_id(prefijo: str) -> str:
    """Devuelve p. ej. 'SOL-3f9a1c2b7d4e'."""
    return f"{prefijo.upper()}-{uuid.uuid4().hex[:12]}"
