"""Criptografía regulatoria (ADR-008):
- json_canonico: JSON determinista (claves ordenadas, sin espacios, UTF-8) -> base de hashes y firmas.
- Firmador / verificar_firma: Ed25519 (firma digital del sistema).
- CifradorAES: AES-256-GCM (cifrado de datos financieros en reposo).
Ver contracts/firma/ESPECIFICACION_FIRMA.md y el vector de prueba."""
import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def json_canonico(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(dato) -> str:
    if isinstance(dato, (bytes, bytearray)):
        b = bytes(dato)
    elif isinstance(dato, str):
        b = dato.encode("utf-8")
    else:
        b = json_canonico(dato)
    return hashlib.sha256(b).hexdigest()


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


class Firmador:
    """Firma Ed25519 sobre sha256(json_canonico(obj)) (el mensaje firmado son los 32 bytes del hash)."""

    def __init__(self, clave_privada: Ed25519PrivateKey, clave_id: str):
        self._clave = clave_privada
        self.clave_id = clave_id

    @classmethod
    def generar(cls, clave_id: str) -> "Firmador":
        return cls(Ed25519PrivateKey.generate(), clave_id)

    @classmethod
    def desde_semilla_hex(cls, semilla_hex: str, clave_id: str) -> "Firmador":
        return cls(Ed25519PrivateKey.from_private_bytes(bytes.fromhex(semilla_hex)), clave_id)

    @classmethod
    def desde_archivo(cls, ruta: str, clave_id: str) -> "Firmador":
        """Carga la semilla (hex) del archivo; si no existe la genera (permisos 600)."""
        p = Path(ruta)
        if p.exists():
            return cls.desde_semilla_hex(p.read_text().strip(), clave_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        clave = Ed25519PrivateKey.generate()
        semilla = clave.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                      serialization.NoEncryption()).hex()
        p.write_text(semilla)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
        return cls(clave, clave_id)

    @property
    def clave_publica_b64(self) -> str:
        pub = self._clave.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return _b64(pub)

    def firmar(self, obj) -> dict:
        """Devuelve el bloque 'firma' del contrato."""
        h = sha256_hex(obj)
        firma = self._clave.sign(bytes.fromhex(h))
        return {"algoritmo": "Ed25519", "clave_id": self.clave_id, "hash_sha256": h, "firma_b64": _b64(firma)}


def verificar_firma(clave_publica_b64: str, obj, bloque_firma: dict) -> bool:
    """True si bloque_firma corresponde a obj (recalcula el hash; no confía en el del bloque)."""
    try:
        h = sha256_hex(obj)
        if h != bloque_firma.get("hash_sha256"):
            return False
        pub = Ed25519PublicKey.from_public_bytes(_unb64(clave_publica_b64))
        pub.verify(_unb64(bloque_firma["firma_b64"]), bytes.fromhex(h))
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False


def sin_firma(datos: dict, campo: str = "firma") -> dict:
    """Copia de 'datos' sin el campo de firma (lo que realmente se firma)."""
    return {k: v for k, v in datos.items() if k != campo}


class CifradorAES:
    """AES-256-GCM. Formato de salida: 'v1:<nonce_b64>:<ciphertext_b64>'."""

    def __init__(self, clave: bytes):
        if len(clave) != 32:
            raise ValueError("AES-256 requiere clave de 32 bytes")
        self._aes = AESGCM(clave)

    @classmethod
    def generar_clave_b64(cls) -> str:
        return _b64(AESGCM.generate_key(bit_length=256))

    @classmethod
    def desde_b64(cls, clave_b64: str) -> "CifradorAES":
        return cls(_unb64(clave_b64))

    @classmethod
    def desde_archivo(cls, ruta: str) -> "CifradorAES":
        p = Path(ruta)
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(cls.generar_clave_b64())
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass
        return cls.desde_b64(p.read_text().strip())

    def cifrar(self, dato, aad: bytes | None = None) -> str:
        if isinstance(dato, (dict, list)):
            b = json_canonico(dato)
        elif isinstance(dato, str):
            b = dato.encode("utf-8")
        else:
            b = bytes(dato)
        nonce = os.urandom(12)
        return f"v1:{_b64(nonce)}:{_b64(self._aes.encrypt(nonce, b, aad))}"

    def descifrar(self, texto: str, aad: bytes | None = None) -> bytes:
        version, nonce_b64, ct_b64 = texto.split(":")
        if version != "v1":
            raise ValueError("versión de cifrado no soportada")
        return self._aes.decrypt(_unb64(nonce_b64), _unb64(ct_b64), aad)

    def descifrar_json(self, texto: str, aad: bytes | None = None):
        return json.loads(self.descifrar(texto, aad).decode("utf-8"))
