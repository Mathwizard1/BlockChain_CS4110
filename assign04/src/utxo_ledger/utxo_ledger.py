from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .keys import KeyPair
from .p2pkh import P2PKH
from .transaction import PrevOutput, Transaction, TxOutput
from .util import (
    MAX_MONEY, UINT32_MAX, LedgerError, ValidationError, atomic_write_text,
)


@dataclass
class UTXOLedger:
    """The UTXO set + Audit history"""

    # live coins
    _utxos: dict[PrevOutput, TxOutput] = field(default_factory=dict)

    # every output ever created
    _known: dict[PrevOutput, TxOutput] = field(default_factory=dict)
    _spent: set[PrevOutput] = field(default_factory=set)

    # accepted txids
    _accepted: list[str] = field(default_factory=list)
    _fees: dict[str, int] = field(default_factory=dict)

    # read

    def lookup(self, prev_output: PrevOutput) -> TxOutput | None:
        """The live coin at `prev_output`, or None if spent/unknown."""
        return self._utxos.get(prev_output)

    def is_spent(self, prev_output: PrevOutput) -> bool:
        return prev_output in self._spent

    def list_utxos(self) -> list[tuple[PrevOutput, TxOutput]]:
        """Live coins, deterministic order. Used by coin selection."""
        return sorted(self._utxos.items(), key=lambda kv: (kv[0].txid, kv[0].index))

    def total_supply(self) -> int:
        return sum(o.value for o in self._utxos.values())

    def fee_for(self, txid: str) -> int:
        return self._fees[txid]

    def accepted_txids(self) -> list[str]:
        return list(self._accepted)

    # seed

    def seed(self, prev_output: PrevOutput, output: TxOutput) -> None:
        """Inject a pre-existing coin. Raises if the outpoint is already known."""
        if prev_output in self._known:
            raise LedgerError(
                "ALREADY_KNOWN",
                f"{prev_output.txid}:{prev_output.index} already exists",
            )
        self._utxos[prev_output] = output
        self._known[prev_output] = output

    # validation

    def validate(self, tx: Transaction) -> tuple[str, int, tuple[PrevOutput, ...]]:
        # Structural
        if not tx.inputs:
            raise ValidationError("EMPTY_INPUTS", "no inputs")
        if not tx.outputs:
            raise ValidationError("EMPTY_OUTPUTS", "no outputs")

        # No repeated prev_output within this transaction
        seen: set[PrevOutput] = set()
        for i, inp in enumerate(tx.inputs):
            if inp.prev_output in seen:
                raise ValidationError(
                    "DUPLICATE_INPUT",
                    f"input {i} repeats "
                    f"{inp.prev_output.txid}:{inp.prev_output.index}",
                )
            seen.add(inp.prev_output)

        # Every prev_output must exist and be live
        resolved: list[TxOutput] = []
        for i, inp in enumerate(tx.inputs):
            utxo = self._utxos.get(inp.prev_output)
            if utxo is None:
                if inp.prev_output in self._spent:
                    raise ValidationError(
                        "ALREADY_SPENT",
                        f"input {i} spends consumed outpoint "
                        f"{inp.prev_output.txid}:{inp.prev_output.index}",
                    )
                raise ValidationError(
                    "UNKNOWN_INPUT",
                    f"input {i} references unknown outpoint "
                    f"{inp.prev_output.txid}:{inp.prev_output.index}",
                )
            resolved.append(utxo)

        # Output value ranges
        for j, out in enumerate(tx.outputs):
            if out.value < 0:
                raise ValidationError("NEGATIVE_OUTPUT", f"output {j} = {out.value}")
            if out.value > UINT32_MAX:
                raise ValidationError("OUTPUT_OVERFLOW", f"output {j} > uint32")
            if out.value > MAX_MONEY:
                raise ValidationError("OUTPUT_TOO_LARGE", f"output {j} > MAX_MONEY")

        # Per-input: P2PKH lock
        for i, utxo in enumerate(resolved):
            lock = P2PKH.from_script(utxo.script)
            if lock is None:
                raise ValidationError(
                    "NON_P2PKH_LOCK", f"input {i} references non-P2PKH script",
                )
            inp = tx.inputs[i]
            if not lock.matches_key(inp.public_key):
                raise ValidationError(
                    "PUBKEY_MISMATCH", f"input {i} pubkey does not hash to its lock",
                )
            if not KeyPair.verify(inp.public_key, tx.sighash_for_input(i),
                                  inp.signature):
                raise ValidationError("BAD_SIGNATURE", f"input {i}")

        # Sum conservation with overflow protection
        total_in = 0
        for utxo in resolved:
            total_in += utxo.value
            if total_in > UINT32_MAX:
                raise ValidationError("INPUT_SUM_OVERFLOW")
        total_out = 0
        for out in tx.outputs:
            total_out += out.value
            if total_out > UINT32_MAX:
                raise ValidationError("OUTPUT_SUM_OVERFLOW")
        if total_out > total_in:
            raise ValidationError(
                "EXCESSIVE_CREATION",
                f"inputs={total_in} < outputs={total_out} "
                f"(would mint {total_out - total_in} from nothing)",
            )

        return (
            tx.txid(),
            total_in - total_out,
            tuple(inp.prev_output for inp in tx.inputs),
        )

    # atomic apply

    def apply(self, tx: Transaction) -> str:
        """Validate + commit. Returns txid. On any failure, state unchanged."""
        # Replay guard
        txid = tx.txid()
        if txid in self._fees:
            raise LedgerError("TX_ALREADY_ACCEPTED", txid)

        # Pre validation
        txid, fee, consumed = self.validate(tx)

        # Post-validation guard: produced-outpoint collision
        for idx in range(len(tx.outputs)):
            if PrevOutput(txid, idx) in self._known:
                raise LedgerError(
                    "OUTPOINT_COLLISION", f"{txid}:{idx} already exists",
                )

        # Commit snapshot
        snap_utxos = dict(self._utxos)
        snap_spent = set(self._spent)
        snap_accepted = list(self._accepted)
        snap_fees = dict(self._fees)
        try:
            for po in consumed:
                del self._utxos[po]
                self._spent.add(po)
            for idx, out in enumerate(tx.outputs):
                npo = PrevOutput(txid, idx)
                self._utxos[npo] = out
                self._known[npo] = out
            self._accepted.append(txid)
            self._fees[txid] = fee
        except Exception:
            self._utxos = snap_utxos
            self._spent = snap_spent
            self._accepted = snap_accepted
            self._fees = snap_fees
            raise

        return txid

    # persistence

    def snapshot(self) -> dict:
        """Serializable state: UTXOs, spent set, accepted list, fees."""
        return {
            "utxos": [
                {"txid": po.txid, "index": po.index,
                 "value": out.value, "script": out.script.hex()}
                for po, out in self.list_utxos()
            ],
            "spent": [
                {"txid": po.txid, "index": po.index}
                for po in sorted(self._spent, key=lambda p: (p.txid, p.index))
            ],
            "accepted": list(self._accepted),
            "fees": dict(self._fees),
            "total_supply": self.total_supply(),
        }

    def save(self, path: Path | str) -> None:
        """Persist state to `path` atomically."""
        atomic_write_text(
            Path(path),
            json.dumps(self.snapshot(), indent=2, sort_keys=True) + "\n",
        )

    @classmethod
    def load(cls, path: Path | str) -> UTXOLedger:
        """Reconstruct a ledger from `path`. Logical contents preserved."""
        data = json.loads(Path(path).read_text())
        ledger = cls()
        for e in data.get("utxos", []):
            po = PrevOutput(e["txid"], int(e["index"]))
            out = TxOutput(int(e["value"]), bytes.fromhex(e["script"]))
            ledger._utxos[po] = out
            ledger._known[po] = out
        for e in data.get("spent", []):
            ledger._spent.add(PrevOutput(e["txid"], int(e["index"])))
        ledger._accepted = list(data.get("accepted", []))
        ledger._fees = {k: int(v) for k, v in data.get("fees", {}).items()}
        return ledger