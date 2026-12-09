"""Imagen del documento de identidad: se guarda en disco local del servicio (residencia de datos, ADR-009) y los
eventos solo llevan una REFERENCIA (url, sha256, tipo MIME, tamaño). Nunca viaja al bus."""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

TAMANIO_MAXIMO_BYTES = 8 * 1024 * 1024
_RE_DATA_URL = re.compile(r"^data:(?P<mime>[\w.+-]+/[\w.+-]+)?(;[\w=.+-]+)*;base64,", re.IGNORECASE)
_FIRMAS = [(b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"), (b"%PDF", "application/pdf"),
           (b"RIFF", "image/webp")]


class ImagenDemasiadoGrande(ValueError):
    pass


@dataclass(frozen=True)
class ImagenDocumento:
    contenido: bytes
    tipo_mime: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.contenido).hexdigest()

    def referencia(self, solicitud_id: str) -> dict:
        return {"url": f"/v1/solicitudes/{solicitud_id}/documento", "sha256": self.sha256, "tipo_mime": self.tipo_mime,
                "bytes": len(self.contenido)}


def _detectar_mime(contenido: bytes) -> str:
    for firma, mime in _FIRMAS:
        if contenido.startswith(firma):
            return mime
    inicio = contenido[:512].lstrip().lower()
    if inicio.startswith(b"<svg") or (inicio.startswith(b"<?xml") and b"<svg" in contenido[:4096].lower()):
        return "image/svg+xml"
    return "application/octet-stream"


def decodificar(imagen_base64: str | None) -> ImagenDocumento | None:
    """Base64 (con o sin prefijo `data:...;base64,`) → imagen. None si no es base64 válido."""
    if not imagen_base64:
        return None
    m = _RE_DATA_URL.match(imagen_base64)
    datos = imagen_base64[m.end():] if m else imagen_base64
    try:
        contenido = base64.b64decode(datos, validate=False)
    except (binascii.Error, ValueError):
        return None
    if not contenido:
        return None
    if len(contenido) > TAMANIO_MAXIMO_BYTES:
        raise ImagenDemasiadoGrande(f"la imagen supera {TAMANIO_MAXIMO_BYTES // (1024 * 1024)} MB")
    mime = _detectar_mime(contenido)
    if mime == "application/octet-stream" and m and m.group("mime"):
        mime = m.group("mime").lower()
    return ImagenDocumento(contenido, mime)


class AlmacenDocumentos:
    def __init__(self, directorio: Path):
        self.directorio = Path(directorio)

    def _ruta(self, solicitud_id: str) -> Path:
        if not re.fullmatch(r"SOL-[0-9a-f]{12}", solicitud_id):
            raise ValueError("identificador de solicitud inválido")
        return self.directorio / f"{solicitud_id}.bin"

    def guardar(self, solicitud_id: str, imagen: ImagenDocumento) -> None:
        self.directorio.mkdir(parents=True, exist_ok=True)
        self._ruta(solicitud_id).write_bytes(imagen.contenido)

    def leer(self, solicitud_id: str) -> bytes | None:
        try:
            ruta = self._ruta(solicitud_id)
        except ValueError:
            return None
        return ruta.read_bytes() if ruta.exists() else None

    def leer_base64(self, solicitud_id: str) -> str | None:
        contenido = self.leer(solicitud_id)
        return base64.b64encode(contenido).decode("ascii") if contenido else None
