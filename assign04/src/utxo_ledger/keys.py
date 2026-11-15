from __future__ import annotations

import hashlib
from pathlib import Path

from ecdsa import BadSignatureError, SECP256k1, SigningKey, VerifyingKey
from ecdsa.util import sigdecode_string, sigencode_string

from .util import (
    PRIVATE_FILE, PUBKEY_UNCOMPRESSED_LEN, SEC1_UNCOMPRESSED_PREFIX,
)

_CURVE_ORDER = SECP256k1.order
_HALF_ORDER = _CURVE_ORDER // 2


class KeyPair:
    """Loads from a key folder, or generates fresh keys if folder is None."""

    def __init__(self, folder: Path | None = None):
        if folder is None:
            self._sk = SigningKey.generate(curve=SECP256k1)
        else:
            raw = (folder / PRIVATE_FILE).read_bytes()
            self._sk = SigningKey.from_string(raw, curve=SECP256k1)
        self._vk = self._sk.get_verifying_key()

    @property
    def private_bytes(self) -> bytes:
        return self._sk.to_string()

    @property
    def public_bytes(self) -> bytes:
        """Canonical uncompressed form: 0x04 || X32 || Y32."""
        return SEC1_UNCOMPRESSED_PREFIX + self._vk.to_string()  # type: ignore

    def signing_key(self) -> SigningKey:
        return self._sk

    def verifying_key(self) -> VerifyingKey:
        return self._vk

    def sign(self, message: bytes) -> bytes:
        """Deterministic ECDSA over SHA256(message), canonicalized to low-S."""
        sig = self._sk.sign_deterministic(
            message, hashfunc=hashlib.sha256, sigencode=sigencode_string,
        )
        s = int.from_bytes(sig[32:], "big")
        if s > _HALF_ORDER:
            s = _CURVE_ORDER - s
        return sig[:32] + s.to_bytes(32, "big")

    @staticmethod
    def verify(public_bytes: bytes, message: bytes, signature: bytes) -> bool:
        """Verify a compact r||s signature. Rejects non-canonical encodings."""
        if len(public_bytes) != PUBKEY_UNCOMPRESSED_LEN:
            return False
        if not public_bytes.startswith(SEC1_UNCOMPRESSED_PREFIX):
            return False
        if len(signature) != 64:
            return False
        if int.from_bytes(signature[32:], "big") > _HALF_ORDER:
            return False
        try:
            vk = VerifyingKey.from_string(public_bytes[1:], curve=SECP256k1)
            return vk.verify(
                signature, message,
                hashfunc=hashlib.sha256, sigdecode=sigdecode_string,
            )
        except (BadSignatureError, ValueError):
            return False