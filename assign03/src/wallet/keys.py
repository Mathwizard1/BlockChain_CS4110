from __future__ import annotations

from pathlib import Path

from ecdsa import SECP256k1, SigningKey

from .util import SEC1_UNCOMPRESSED_PREFIX


PRIVATE_FILE = "privatekey.bin"
PUBLIC_FILE = "publickey.txt"


class KeyPair:
    """Loads from a key folder, or generates fresh keys if folder is None."""

    def __init__(self, folder: Path | None):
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
    def public_bytes_uncompressed(self) -> bytes:
        return SEC1_UNCOMPRESSED_PREFIX + self._vk.to_string() # pyright: ignore[reportAttributeAccessIssue]

    def signing_key(self) -> SigningKey:
        return self._sk

    def verifying_key(self):
        return self._vk