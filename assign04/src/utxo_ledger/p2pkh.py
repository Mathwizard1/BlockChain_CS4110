from __future__ import annotations

from dataclasses import dataclass

from .util import hash160

# --- canonical P2PKH script shape ---
_PREFIX = b"\x76\xa9\x14"     # OP_DUP OP_HASH160 PUSH20
_SUFFIX = b"\x88\xac"         # OP_EQUALVERIFY OP_CHECKSIG
_SCRIPT_LEN = 25


@dataclass(frozen=True)
class P2PKH:
    """Pay-to-public-key-hash locking condition, identified by its key_hash."""

    key_hash: bytes   # 20-byte hash160 of the owner's public key

    def __post_init__(self) -> None:
        if len(self.key_hash) != 20:
            raise ValueError("P2PKH key_hash must be 20 bytes")

    # ---- constructors ----

    @classmethod
    def for_key(cls, public_bytes: bytes) -> P2PKH:
        return cls(hash160(public_bytes))

    @classmethod
    def from_script(cls, script: bytes) -> P2PKH | None:
        if len(script) != _SCRIPT_LEN:
            return None
        if script[:3] != _PREFIX or script[23:] != _SUFFIX:
            return None
        return cls(script[3:23])

    # ---- serialization ----

    def to_script(self) -> bytes:
        return _PREFIX + self.key_hash + _SUFFIX

    # ---- validator helper ----

    def matches_key(self, public_bytes: bytes) -> bool:
        return hash160(public_bytes) == self.key_hash