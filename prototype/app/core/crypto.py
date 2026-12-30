"""Cryptographic primitives for the MUILAP Guard prototype.

Demo keys are process-local research keys. A production design belongs in a KMS/HSM.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def canonical(obj: Any) -> bytes:
    """Return unambiguous canonical JSON bytes for signed or hashed content."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def object_sha256(obj: Any) -> str:
    return sha256_hex(canonical(obj))


def hmac_hex(key: bytes, obj: Any) -> str:
    return hmac.new(key, canonical(obj), hashlib.sha256).hexdigest()


def random_token(nbytes: int = 16) -> str:
    return secrets.token_hex(nbytes)


class ReceiptSigner:
    """Ed25519 signer/verifier for receipts and permits."""

    def __init__(self, private_key: Ed25519PrivateKey | None = None, key_id: str = "demo-ed25519-1"):
        self.private_key = private_key or Ed25519PrivateKey.generate()
        self.public_key = self.private_key.public_key()
        self.key_id = key_id

    def sign_object(self, obj: Any) -> str:
        return base64.b64encode(self.private_key.sign(canonical(obj))).decode("ascii")

    def verify_object(self, obj: Any, signature_b64: str, public_key: Ed25519PublicKey | None = None) -> bool:
        try:
            key = public_key or self.public_key
            key.verify(base64.b64decode(signature_b64, validate=True), canonical(obj))
            return True
        except Exception:
            return False

    def public_key_hex(self) -> str:
        return self.public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        ).hex()


class EnvelopeCipher:
    """AES-256-GCM envelope encryption used by the local vault simulator."""

    def __init__(self, master_key: bytes | None = None):
        if master_key is not None and len(master_key) != 32:
            raise ValueError("master key must be 32 bytes")
        self.master_key = master_key or secrets.token_bytes(32)

    def encrypt_record(self, plaintext: bytes, associated_data: bytes) -> dict[str, str]:
        data_key = secrets.token_bytes(32)
        data_nonce = secrets.token_bytes(12)
        wrapped_nonce = secrets.token_bytes(12)
        ciphertext = AESGCM(data_key).encrypt(data_nonce, plaintext, associated_data)
        wrapped_key = AESGCM(self.master_key).encrypt(wrapped_nonce, data_key, associated_data)
        return {
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
            "nonce": base64.b64encode(data_nonce).decode("ascii"),
            "wrapped_key": base64.b64encode(wrapped_key).decode("ascii"),
            "wrapped_nonce": base64.b64encode(wrapped_nonce).decode("ascii"),
        }

    def decrypt_record(self, record: dict[str, str], associated_data: bytes) -> bytes:
        wrapped_nonce = base64.b64decode(record["wrapped_nonce"])
        wrapped_key = base64.b64decode(record["wrapped_key"])
        data_key = AESGCM(self.master_key).decrypt(wrapped_nonce, wrapped_key, associated_data)
        return AESGCM(data_key).decrypt(
            base64.b64decode(record["nonce"]),
            base64.b64decode(record["ciphertext"]),
            associated_data,
        )
