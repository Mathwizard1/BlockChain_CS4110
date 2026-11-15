from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


# ---- domain constants ----

NETWORK_ID = "course-testnet"
PRIVATE_FILE = "privatekey.bin"

# Toy value bounds.
MAX_MONEY = 1_000_000
UINT32_MAX = (1 << 32) - 1

# ---- crypto constants ----

SEC1_UNCOMPRESSED_PREFIX = b"\x04"
PUBKEY_UNCOMPRESSED_LEN = 65

# ---- filesystem ----

DATA_FOLDER = Path("data")
LEDGER_FILE = DATA_FOLDER / "ledger.json"


# ---- errors ----

class ValidationError(Exception):
    """
    Transaction fails structural or cryptographic checks.
    """
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


class LedgerError(Exception):
    """
    Transaction is well-formed but cannot be applied to current state.
    """
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)

class InsufficientFunds(Exception):
    """Raised when available coins cannot cover the requested target."""
    def __init__(self, target: int, available: int, coin_count: int) -> None:
        self.target = target
        self.available = available
        self.coin_count = coin_count
        super().__init__(
            f"need {target}, have {available} across {coin_count} coin(s)"
    )

# ---- deterministic JSON ----

def parse_json(data: object) -> bytes:
    return json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


# ---- hashing ----

def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def double_sha256(data: bytes) -> bytes:
    return sha256(sha256(data))


def ripemd160(data: bytes) -> bytes:
    return hashlib.new("ripemd160", data).digest()


def hash160(data: bytes) -> bytes:
    """RIPEMD160(SHA256(data)) — the P2PKH identifier."""
    return ripemd160(sha256(data))


# ---- atomic file writes ----

def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))