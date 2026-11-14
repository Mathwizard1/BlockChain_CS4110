from __future__ import annotations

import base64
import hashlib

from dataclasses import dataclass
from pathlib import Path


class Hashlab:
    CHUNK_SIZE = 4096
    _VALID_BASES = (16, 64, 256)

    @dataclass(slots=True, frozen=True)
    class Hashlab_Hash:
        byte_length: int
        digest: int
        base: int = 256

        def __post_init__(self) -> None:
            if self.byte_length < 0:
                raise ValueError("byte_length must be non-negative.")
            if self.base not in Hashlab._VALID_BASES:
                raise ValueError(f"Unsupported base: {self.base}")
            if not (0 <= self.digest < (1 << 256)):
                raise ValueError("digest must fit in 32 bytes (SHA-256).")

        def _encoded(self) -> str:
            raw = self.digest.to_bytes(32, byteorder="big")
            if self.base == 16:
                return format(self.digest, "064x")
            if self.base == 64:
                return base64.b64encode(raw).decode("ascii")
            return repr(raw)

        def __repr__(self) -> str:
            return (
                f"Hash(\nbyte_length: {self.byte_length}\n"
                f"SHA256_b{self.base}: {self._encoded()}\n)\n"
            )

        def __str__(self) -> str:
            return self._encoded()

    @staticmethod
    def _hash(data: bytes) -> int:
        return int.from_bytes(
            hashlib.sha256(data).digest(),
            byteorder="big",
        )

    @staticmethod
    def hash(data: bytes, base: int = 16) -> Hashlab.Hashlab_Hash:
        return Hashlab.Hashlab_Hash(
            byte_length=len(data),
            digest=Hashlab._hash(data),
            base=base,
        )

    @staticmethod
    def file(path: str | Path, base: int = 16) -> Hashlab.Hashlab_Hash:
        hasher = hashlib.sha256()
        byte_length = 0

        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(Hashlab.CHUNK_SIZE)
                if not chunk:
                    break
                hasher.update(chunk)
                byte_length += len(chunk)

        digest = int.from_bytes(hasher.digest(), byteorder="big")

        return Hashlab.Hashlab_Hash(
            byte_length=byte_length,
            digest=digest,
            base=base,
        )

    @staticmethod
    def _flip_bit(data: bytes, bit_index: int) -> bytes:
        if bit_index < 0:
            raise ValueError("bit_index must be non-negative.")
        if bit_index >= len(data) * 8:
            raise ValueError(
                f"bit_index must be between 0 and {len(data) * 8 - 1}."
            )

        result = bytearray(data)
        result[bit_index // 8] ^= 1 << (bit_index % 8)
        return bytes(result)

    @staticmethod
    def avalanche(data: bytes, bit_index: int, base: int = 16) -> Hashlab.Hashlab_Hash:
        return Hashlab.Hashlab_Hash(
            byte_length=len(data),
            digest=Hashlab._hash(Hashlab._flip_bit(data, bit_index)),
            base=base,
        )