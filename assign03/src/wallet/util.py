from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


# crypto constants
SEC1_UNCOMPRESSED_PREFIX = b"\x04"
PUBKEY_UNCOMPRESSED_LEN = 65              # bytes (0x04 || X32 || Y32)
PUBKEY_HEX_LEN = PUBKEY_UNCOMPRESSED_LEN * 2
VERSION_BYTE = b"\x1c"
NETWORK_ID = "course-testnet"
WALLETDATA_FILE = "walletdata.bin"
WARNING_TEXT = f"TEST-ONLY KEY ON {NETWORK_ID}."

DATA_FOLDER = Path("data")
PUBLIC_FOLDER = Path("public")
TRANSACTIONS_FOLDER = PUBLIC_FOLDER / "transactions"

def parse_json(data: object) -> bytes:
    """
    Serialize JSON data deterministically.

    Rules:
    - UTF-8 encoding
    - UTF-8 output without ASCII escaping
    - sorted object keys
    - no insignificant whitespace
    """
    serialized = json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return serialized.encode("utf-8")


def ripemd160(data: bytes) -> bytes:
    return hashlib.new("ripemd160", data).digest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def read_walletdata(path: Path) -> dict:
    return json.loads(path.read_bytes().decode("utf-8"))


def write_walletdata(path: Path, data: dict) -> None:
    atomic_write_bytes(path, parse_json(data))


def read_version(data_dir: Path) -> int:
    v = data_dir / "version.txt"
    return int(v.read_text().strip()) if v.exists() else 0


def write_version(data_dir: Path, n: int) -> None:
    atomic_write_text(data_dir / "version.txt", str(n))