from __future__ import annotations

from dataclasses import asdict, dataclass

from .util import parse_json


@dataclass(frozen=True)
class Transaction:
    version: int
    network_id: str
    sender: str
    recipient: str
    amount_units: int
    nonce: int
    memo_hash: str

    def signing_payload(self) -> bytes:
        return parse_json(asdict(self))

    @classmethod
    def from_dict(cls, d: dict) -> "Transaction":
        return cls(
            version=d["version"],
            network_id=d["network_id"],
            sender=d["sender"],
            recipient=d["recipient"],
            amount_units=d["amount_units"],
            nonce=d["nonce"],
            memo_hash=d["memo_hash"],
        )