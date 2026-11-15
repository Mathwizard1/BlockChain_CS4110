from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Iterable

from utxo_ledger import Transaction

from .util import (
    BLOCK_VERSION,
    HEADER_SIZE,
    ValidationError,
    merkle_root,
    sha256d,
)


@dataclass
class BlockHeader:
    """
    Bitcoin-compatible Block header.
    """

    version: int
    prev_hash: str          # 64 hex chars: NULL_HASH for genesis
    merkle_root: str        # 64 hex chars
    timestamp: int
    bits: int               # compact target
    nonce: int = 0

    def __post_init__(self) -> None:
        if not (0 <= self.version < (1 << 32)):
            raise ValidationError("version out of uint32 range")
        if not isinstance(self.prev_hash, str) or len(self.prev_hash) != 64:
            raise ValidationError("prev_hash must be 64 hex chars")
        try:
            bytes.fromhex(self.prev_hash)
        except ValueError:
            raise ValidationError("prev_hash must be valid hex")
        if not isinstance(self.merkle_root, str) or len(self.merkle_root) != 64:
            raise ValidationError("merkle_root must be 64 hex chars")
        try:
            bytes.fromhex(self.merkle_root)
        except ValueError:
            raise ValidationError("merkle_root must be valid hex")
        if not (0 <= self.timestamp < (1 << 32)):
            raise ValidationError("timestamp out of uint32 range")
        if not (0 <= self.bits < (1 << 32)):
            raise ValidationError("bits out of uint32 range")
        if not (0 <= self.nonce < (1 << 32)):
            raise ValidationError("nonce out of uint32 range")

    def serialize(self) -> bytes:
        return (
            self.version.to_bytes(4, "little")
            + bytes.fromhex(self.prev_hash)
            + bytes.fromhex(self.merkle_root)
            + self.timestamp.to_bytes(4, "little")
            + self.bits.to_bytes(4, "little")
            + self.nonce.to_bytes(4, "little")
        )

    def hash(self) -> bytes:
        return sha256d(self.serialize())

    def hash_hex(self) -> str:
        return self.hash().hex()

    def hash_int(self) -> int:
        """Hash as unsigned big-endian int for PoW comparison."""
        return int.from_bytes(self.hash(), "big")

    def hex_dump(self) -> str:
        raw = self.serialize()
        
        lines: list[str] = []
        for offset in range(0, HEADER_SIZE, 16):
            chunk = raw[offset:offset + 16]
            hex_part = " ".join(f"{b:02x}" for b in chunk)
            ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            lines.append(f"{offset:04x}  {hex_part:<47}  {ascii_part}")
        return "\n".join(lines)


@dataclass
class Block:
    """
    Block: Block header + ordered Transactions.
    """

    header: BlockHeader
    transactions: tuple[Transaction, ...] = field(default_factory=tuple)

    @classmethod
    def build(cls, prev_hash: str, transactions: Iterable[Transaction], bits: int,
              timestamp: int | None = None, version: int = BLOCK_VERSION) -> "Block":
        """Build a Block with a computed Merkle root (unmined)."""
        txs = tuple(transactions)
        if timestamp is None:
            timestamp = int(time.time())
        root = merkle_root([tx.txid() for tx in txs]).hex()
        return cls(
            header=BlockHeader(
                version=version,
                prev_hash=prev_hash,
                merkle_root=root,
                timestamp=timestamp,
                bits=bits,
                nonce=0,
            ),
            transactions=txs,
        )

    @property
    def hash(self) -> str:
        return self.header.hash_hex()

    @property
    def prev_hash(self) -> str:
        return self.header.prev_hash

    def compute_merkle_root(self) -> str:
        """Recompute the Merkle root from the current transaction set."""
        return merkle_root([tx.txid() for tx in self.transactions]).hex()

    def to_dict(self) -> dict:
        return {
            "header": {
                "version": self.header.version,
                "prev_hash": self.header.prev_hash,
                "merkle_root": self.header.merkle_root,
                "timestamp": self.header.timestamp,
                "bits": self.header.bits,
                "nonce": self.header.nonce,
            },
            "transactions": [tx.to_dict() for tx in self.transactions],
        }