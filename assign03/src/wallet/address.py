from __future__ import annotations

import hashlib

import base58

from .util import VERSION_BYTE, ripemd160


class Address:
    @staticmethod
    def from_public_key(public_bytes_uncompressed: bytes) -> str:
        sha = hashlib.sha256(public_bytes_uncompressed).digest()
        h160 = ripemd160(sha)
        return base58.b58encode_check(VERSION_BYTE + h160).decode("ascii")

    @staticmethod
    def validate(addr: str) -> bool:
        try:
            raw = base58.b58decode_check(addr)
        except Exception as exc:
            raise ValueError(f"invalid Base58Check address: {exc}") from exc
        if len(raw) != 21:
            raise ValueError("invalid address length")
        if raw[:1] != VERSION_BYTE:
            raise ValueError("wrong network version byte")
        return True