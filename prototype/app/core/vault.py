"""Local pseudonymisation and identity-vault simulator.

The detector here is deliberately small and transparent: exact synthetic identifiers plus
simple structured patterns. It demonstrates the release boundary; it is not a production PHI detector.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from .crypto import EnvelopeCipher, canonical, hmac_hex, sha256_hex

TOKEN_FORMATS = {
    "name": "[PATIENT_{n}]",
    "mrn": "[MRN_{n}]",
    "phone": "[PHONE_{n}]",
    "email": "[EMAIL_{n}]",
}

EXTRA_PATTERNS = {
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone": re.compile(r"(?<!\d)(?:\+\d{1,3}[- ]?)?(?:\d[- ]?){7,14}\d(?!\d)"),
    "mrn": re.compile(r"\b(?:MRN|SYN-MRN)[- ][A-Z0-9-]{3,}\b", re.IGNORECASE),
}


def build_identity_mapping(patient: dict[str, Any]) -> dict[str, str]:
    identity = patient.get("identity", {})
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    for kind in ("name", "mrn", "phone", "email"):
        value = str(identity.get(kind, "") or "").strip()
        if value:
            counters[kind] = counters.get(kind, 0) + 1
            token = TOKEN_FORMATS[kind].format(n=counters[kind])
            mapping[token] = value
    return mapping


def pseudonymise_text(text: str, initial_mapping: dict[str, str]) -> tuple[str, dict[str, str], list[dict[str, str]]]:
    """Replace exact fixture identities and simple structured identifiers."""
    mapping = dict(initial_mapping)
    detections: list[dict[str, str]] = []
    output = text

    for token, value in sorted(mapping.items(), key=lambda item: len(item[1]), reverse=True):
        if value in output:
            output = output.replace(value, token)
            detections.append({"kind": token.strip("[]").split("_")[0].lower(), "method": "exact_fixture", "token": token})

    counters = {"email": 1, "phone": 1, "mrn": 1}
    for kind, pattern in EXTRA_PATTERNS.items():
        def repl(match: re.Match[str]) -> str:
            value = match.group(0)
            for token, existing in mapping.items():
                if existing == value:
                    return token
            token = TOKEN_FORMATS[kind].format(n=counters[kind])
            counters[kind] += 1
            mapping[token] = value
            detections.append({"kind": kind, "method": "structured_pattern", "token": token})
            return token

        output = pattern.sub(repl, output)

    return output, mapping, detections


def mapping_digest(mapping: dict[str, str], hmac_key: bytes, pid: str, request_id: str) -> str:
    return hmac_hex(hmac_key, {"pid": pid, "request_id": request_id, "mapping": mapping})


def encrypt_mapping(cipher: EnvelopeCipher, mapping: dict[str, str], vault_id: str) -> dict[str, str]:
    plaintext = json.dumps(mapping, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return cipher.encrypt_record(plaintext, associated_data=vault_id.encode("utf-8"))


def decrypt_mapping(cipher: EnvelopeCipher, row: dict[str, Any], vault_id: str) -> dict[str, str]:
    plaintext = cipher.decrypt_record(row, associated_data=vault_id.encode("utf-8"))
    return json.loads(plaintext.decode("utf-8"))


def restore_identities(pseudonymised_text: str, mapping: dict[str, str], allowed_tokens: list[str]) -> str:
    restored = pseudonymised_text
    for token in sorted(allowed_tokens, key=len, reverse=True):
        if token in mapping:
            restored = restored.replace(token, mapping[token])
    return restored


def answer_hash(text: str) -> str:
    return sha256_hex(text)


def new_vault_mapping_id() -> str:
    return str(uuid.uuid4())


def canonical_answer(order: dict[str, Any], patient_token: str, rationale: str) -> str:
    """Stable pseudonymised answer text used by the local deterministic drafter."""
    return canonical({"patient": patient_token, "recommendation": order, "rationale": rationale}).decode("utf-8")
