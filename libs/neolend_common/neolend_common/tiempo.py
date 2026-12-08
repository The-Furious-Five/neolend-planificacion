from datetime import datetime, timezone


def ahora_dt() -> datetime:
    return datetime.now(timezone.utc)


def a_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def ahora_iso() -> str:
    """UTC ISO-8601 con milisegundos y sufijo Z: 2026-12-08T23:00:00.123Z"""
    return a_iso(ahora_dt())


def desde_iso(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))
