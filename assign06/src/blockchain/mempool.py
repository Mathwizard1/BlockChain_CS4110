from __future__ import annotations

import enum
import time
from dataclasses import dataclass, field
from typing import Iterable

from chainstate import Block, Coinbase
from utxo_ledger import PrevOutput, Transaction, UTXOLedger

from .protocol import tx_wire_size
from .util import (
    MEMPOOL_MAX_BYTES,
    MEMPOOL_POLICY_DEFAULT,
    MEMPOOL_TTL_SECONDS,
    MAX_BLOCK_BYTES,
    MAX_BLOCK_TXS,
    MempoolError,
)


# ---- result types ----

class Verdict(str, enum.Enum):
    ACCEPTED  = "accepted"
    DUPLICATE = "duplicate"
    COINBASE  = "coinbase"
    CONFLICT  = "conflict"
    FULL      = "full"
    REPLACED  = "replaced"


@dataclass(frozen=True)
class AddResult:
    verdict: Verdict
    txid: str
    detail: str = ""
    replaced: tuple[str, ...] = ()


@dataclass(frozen=True)
class MempoolEntry:
    txid: str
    tx: Transaction
    fee: int
    size: int
    fee_rate: float
    received_at: float
    peer_id: str = ""


# ---- mempool ----

class Mempool:
    """Unconfirmed-transaction pool.

    Behaviors required by task 3:
      - validation: delegated to UTXOLedger.validate()
      - duplicate suppression: keyed on tx.txid()
      - fee-rate ordering: ordered() sorts by (-fee_rate, txid)
      - expiry: TTL enforced by expire()
      - conflict handling: reject by default; replace-by-fee-rate optional

    Thread-safety: none. All calls must come from the event-loop thread.
    """

    def __init__(
        self,
        *,
        max_bytes: int = MEMPOOL_MAX_BYTES,
        ttl_seconds: float = MEMPOOL_TTL_SECONDS,
        policy: str = MEMPOOL_POLICY_DEFAULT,
        max_block_bytes: int = MAX_BLOCK_BYTES,
        max_block_txs: int = MAX_BLOCK_TXS,
    ) -> None:
        if policy not in ("reject", "rbf"):
            raise MempoolError("BAD_POLICY", policy)
        self._max_bytes = max_bytes
        self._ttl_seconds = ttl_seconds
        self._policy = policy
        self._max_block_bytes = max_block_bytes
        self._max_block_txs = max_block_txs

        self._by_txid: dict[str, MempoolEntry] = {}
        self._spent: dict[PrevOutput, str] = {}
        self._bytes = 0

    # ---- writers ----

    def add(self, tx: Transaction, utxo: UTXOLedger,
            *, peer_id: str = "") -> AddResult:
        """Attempt to admit `tx`. Raises an A4 exception on invalid tx."""
        if Coinbase.is_coinbase(tx):
            return AddResult(Verdict.COINBASE, tx.txid(), "coinbase tx rejected")

        txid = tx.txid()
        existing = self._by_txid.get(txid)
        if existing is not None:
            return AddResult(Verdict.DUPLICATE, txid,
                             f"already in mempool since {existing.received_at:.3f}")

        size = tx_wire_size(tx)

        conflicts = self._conflicts_for(tx)
        if conflicts:
            if self._policy == "reject":
                return AddResult(Verdict.CONFLICT, txid,
                                 f"spends outpoint held by {sorted(conflicts)}")
            # policy == "rbf": replace only if strictly higher fee-rate than all
            new_rate = self._fee_rate_or_zero(tx, utxo, size)
            worst = min(self._by_txid[c].fee_rate for c in conflicts)
            if new_rate <= worst:
                return AddResult(Verdict.CONFLICT, txid,
                                 f"fee-rate {new_rate:.4f} not > conflicting {worst:.4f}")

        # Validation happens here; A4 exceptions propagate to blockchain.py.
        _, fee, consumed = utxo.validate(tx)
        fee_rate = fee / size if size else 0.0

        if conflicts:
            self._evict(conflicts)
            replaced = tuple(sorted(conflicts))
        else:
            replaced = ()

        if self._bytes + size > self._max_bytes:
            evicted = self._evict_for_space(size, fee_rate)
            if self._bytes + size > self._max_bytes:
                return AddResult(
                    Verdict.FULL, txid,
                    f"mempool full: bytes={self._bytes} size={size} cap={self._max_bytes}",
                    replaced=replaced,
                )

        entry = MempoolEntry(
            txid=txid, tx=tx, fee=fee, size=size, fee_rate=fee_rate,
            received_at=time.monotonic(), peer_id=peer_id,
        )
        self._by_txid[txid] = entry
        for outpoint in consumed:
            self._spent[outpoint] = txid
        self._bytes += size

        if replaced:
            return AddResult(Verdict.REPLACED, txid, replaced=replaced)
        return AddResult(Verdict.ACCEPTED, txid)

    def remove_mined(self, txids: Iterable[str]) -> int:
        """Drop the given txids (assumed mined in a connected block). Returns count removed."""
        removed = 0
        for txid in txids:
            entry = self._by_txid.pop(txid, None)
            if entry is None:
                continue
            self._bytes -= entry.size
            for outpoint in self._outpoints_of(entry.tx):
                if self._spent.get(outpoint) == txid:
                    del self._spent[outpoint]
            removed += 1
        return removed

    def re_add_from_blocks(self, blocks: Iterable[Block], utxo: UTXOLedger) -> int:
        """Reconsider txs from disconnected blocks against the current UTXO.

        Skips coinbases and txs whose inputs no longer resolve. Failures to
        re-validate are silently dropped — this is expected after a reorg.
        Returns the number of txs re-admitted.
        """
        added = 0
        for block in blocks:
            for tx in block.transactions:
                if Coinbase.is_coinbase(tx):
                    continue
                if tx.txid() in self._by_txid:
                    continue
                try:
                    result = self.add(tx, utxo, peer_id="reorg")
                except Exception:
                    continue
                if result.verdict in (Verdict.ACCEPTED, Verdict.REPLACED):
                    added += 1
        return added

    def expire(self, *, now: float | None = None) -> int:
        """Drop entries older than the TTL. Returns count removed."""
        if now is None:
            now = time.monotonic()
        cutoff = now - self._ttl_seconds
        stale = [e.txid for e in self._by_txid.values() if e.received_at < cutoff]
        for txid in stale:
            self._drop(txid)
        return len(stale)

    def clear(self) -> None:
        self._by_txid.clear()
        self._spent.clear()
        self._bytes = 0

    # ---- readers ----

    def __len__(self) -> int:
        return len(self._by_txid)

    def __contains__(self, txid: str) -> bool:
        return txid in self._by_txid

    def get(self, txid: str) -> MempoolEntry | None:
        return self._by_txid.get(txid)

    def entries(self) -> tuple[MempoolEntry, ...]:
        return tuple(self._by_txid.values())

    def ordered(self) -> tuple[Transaction, ...]:
        """All txs ordered by (-fee_rate, txid). Deterministic across nodes."""
        ordered = sorted(self._by_txid.values(), key=lambda e: (-e.fee_rate, e.txid))
        return tuple(e.tx for e in ordered)

    def select_for_block(self) -> tuple[Transaction, ...]:
        """Txs to include in a mined block, capped by bytes and count."""
        chosen: list[Transaction] = []
        total = 0
        for entry in sorted(self._by_txid.values(), key=lambda e: (-e.fee_rate, e.txid)):
            if len(chosen) >= self._max_block_txs:
                break
            if total + entry.size > self._max_block_bytes:
                continue
            chosen.append(entry.tx)
            total += entry.size
        return tuple(chosen)

    def total_bytes(self) -> int:
        return self._bytes

    def spent_outpoints(self) -> frozenset[PrevOutput]:
        return frozenset(self._spent)

    def txids(self) -> frozenset[str]:
        return frozenset(self._by_txid)

    # ---- internals ----

    def _conflicts_for(self, tx: Transaction) -> list[str]:
        """Other mempool txids that spend any outpoint this tx spends."""
        conflicts: set[str] = set()
        for inp in tx.inputs:
            holder = self._spent.get(inp.prev_output)
            if holder is not None and holder != tx.txid():
                conflicts.add(holder)
        return sorted(conflicts)

    def _fee_rate_or_zero(self, tx: Transaction, utxo: UTXOLedger, size: int) -> float:
        """Fee-rate for RBF comparison. Returns 0.0 if validation fails."""
        try:
            _, fee, _ = utxo.validate(tx)
        except Exception:
            return 0.0
        return fee / size if size else 0.0

    def _evict(self, txids: Iterable[str]) -> None:
        for txid in txids:
            self._drop(txid)

    def _evict_for_space(self, incoming_size: int, incoming_rate: float) -> int:
        """Evict lowest fee-rate entries to make room. Returns count evicted."""
        need = self._bytes + incoming_size - self._max_bytes
        if need <= 0:
            return 0
        candidates = sorted(
            (e for e in self._by_txid.values() if e.fee_rate < incoming_rate),
            key=lambda e: (e.fee_rate, e.txid),
        )
        evicted = 0
        for entry in candidates:
            if need <= 0:
                break
            self._drop(entry.txid)
            need -= entry.size
            evicted += 1
        return evicted

    def _drop(self, txid: str) -> None:
        entry = self._by_txid.pop(txid, None)
        if entry is None:
            return
        self._bytes -= entry.size
        for outpoint in self._outpoints_of(entry.tx):
            if self._spent.get(outpoint) == txid:
                del self._spent[outpoint]

    @staticmethod
    def _outpoints_of(tx: Transaction) -> tuple[PrevOutput, ...]:
        return tuple(inp.prev_output for inp in tx.inputs)