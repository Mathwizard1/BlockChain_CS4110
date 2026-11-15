from __future__ import annotations

from dataclasses import dataclass, replace

from .util import double_sha256, parse_json

# ---------- PrevOutput ----------

@dataclass(frozen=True, order=True)
class PrevOutput:
    """
    Pointer to a previous output: (transaction_id, output_index).
    """
    txid: str
    index: int

    def __post_init__(self) -> None:
        if not isinstance(self.txid, str) or len(self.txid) != 64:
            raise ValueError("txid must be 64 hex chars")
        bytes.fromhex(self.txid)  # raises if not valid hex
        if self.index < 0:
            raise ValueError("index must be >= 0")

    def to_dict(self) -> dict:
        return {"txid": self.txid, "index": self.index}

    @classmethod
    def from_dict(cls, d: dict) -> PrevOutput:
        return cls(d["txid"], int(d["index"]))


# ---------- TxOutput ----------

@dataclass(frozen=True)
class TxOutput:
    """A coin"""
    value: int
    script: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.value, int):
            raise TypeError("TxOutput.value must be int")
        if self.value < 0:
            raise ValueError("TxOutput.value must be >= 0")

    def to_dict(self) -> dict:
        return {"value": self.value, "script": self.script.hex()}

    @classmethod
    def from_dict(cls, d: dict) -> TxOutput:
        return cls(int(d["value"]), bytes.fromhex(d["script"]))


# ---------- TxInput ----------

@dataclass(frozen=True)
class TxInput:
    """A spend attempt"""
    prev_output: PrevOutput
    public_key: bytes
    signature: bytes

    def to_dict(self) -> dict:
        return {
            "prev_output": self.prev_output.to_dict(),
            "public_key": self.public_key.hex(),
            "signature": self.signature.hex(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> TxInput:
        return cls(
            PrevOutput.from_dict(d["prev_output"]),
            bytes.fromhex(d["public_key"]),
            bytes.fromhex(d["signature"]),
        )


# ---------- Transaction ----------

@dataclass(frozen=True)
class Transaction:
    """
    Immutable composite: inputs tokens, outputs tokens
    """
    inputs: tuple[TxInput, ...] = ()
    outputs: tuple[TxOutput, ...] = ()

    @property
    def unsigned_body(self) -> dict:
        """Canonical JSON body"""
        return {
            "inputs": [
                {
                    "txid": i.prev_output.txid,
                    "index": i.prev_output.index,
                    "public_key": i.public_key.hex(),
                }
                for i in self.inputs
            ],
            "outputs": [
                {"value": o.value, "script": o.script.hex()}
                for o in self.outputs
            ],
        }

    # ---- identity and signing ----

    def txid(self) -> str:
        return double_sha256(parse_json(self.unsigned_body)).hex()

    def sighash_for_input(self, idx: int) -> bytes:
        if not 0 <= idx < len(self.inputs):
            raise IndexError(f"input index {idx} out of range")
        body = {**self.unsigned_body, "input_index": idx}
        return parse_json(body)

    def with_inputs(self, new_inputs) -> Transaction:
        """Return a new Transaction with different signed inputs"""
        return replace(self, inputs=tuple(new_inputs))


    def to_dict(self) -> dict:
        return {
            "inputs": [i.to_dict() for i in self.inputs],
            "outputs": [o.to_dict() for o in self.outputs],
        }

    @classmethod
    def from_dict(cls, tx_dict: dict) -> Transaction:
        return cls(
            inputs=tuple(TxInput.from_dict(i) for i in tx_dict.get("inputs", ())),
            outputs=tuple(TxOutput.from_dict(o) for o in tx_dict.get("outputs", ())),
        )

    def total_output_value(self) -> int:
        return sum(o.value for o in self.outputs)