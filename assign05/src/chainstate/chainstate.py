from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Iterable

from utxo_ledger import (
    Transaction,
    UTXOLedger,
    ValidationError as LedgerValidationError,
    LedgerError,
)

from .block import Block
from .coinbase import Coinbase
from .miner import Miner
from .util import (
    DEFAULT_BITS,
    DEFAULT_REWARD,
    GENESIS_PUBKEY,
    NULL_HASH,
    TargetUtil,
    ValidationError,
)


@dataclass
class BlockMeta:
    """
    Node-local bookkeeping for a stored block.
    """
    block: Block
    height: int
    cumulative_work: int
    utxo_after: UTXOLedger
    status: str = "side"    # "active" | "side"


class ChainState:
    """
    Node-local ChainState.

    Owns: the set of all blocks ever seen (active + side), the current
    active tip, per-block UTXO snapshots, and cumulative-work accounting.

    Fork-choice rule: the tip with the highest cumulative work wins,
    regardless of block count.
    """

    def __init__(self, bits: int = DEFAULT_BITS, reward: int = DEFAULT_REWARD,
                 genesis_pubkey: bytes = GENESIS_PUBKEY) -> None:
        self.bits = bits
        self.reward = reward
        self.blocks: dict[str, BlockMeta] = {}
        self.active_tip: str = ""
        self._genesis(genesis_pubkey)

    # genesis

    def _genesis(self, pubkey: bytes) -> None:
        cb = Coinbase.build(0, self.reward, pubkey, extra=b"genesis")
        g = Block.build(NULL_HASH, (cb,), self.bits, timestamp=0)
        Miner.mine(g.header)
        utxo = UTXOLedger()
        Coinbase.seed(utxo, cb)
        self.blocks[g.hash] = BlockMeta(
            block=g,
            height=0,
            cumulative_work=TargetUtil.work_of_target(g.header.bits),
            utxo_after=utxo,
            status="active",
        )
        self.active_tip = g.hash

    # mining

    def mine_block(self, transactions: Iterable[Transaction], miner_pubkey: bytes,
                   timestamp: int | None = None) -> Block:
        """
        Build + mine a block on top of the active tip. Does not submit.
        """
        tip = self.blocks[self.active_tip]
        height = tip.height + 1
        cb = Coinbase.build(height, self.reward, miner_pubkey,
                            extra=tip.block.hash.encode())
        block = Block.build(tip.block.hash, (cb, *transactions), self.bits,
                            timestamp=timestamp)
        Miner.mine(block.header)
        return block

    # validation

    def _check_header(self, block: Block) -> None:
        TargetUtil.check_target(block.header.bits)
        target = TargetUtil.target_from_compact(block.header.bits)
        if block.header.hash_int() > target:
            raise ValidationError("invalid PoW")
        if block.header.timestamp < 0:
            raise ValidationError("bad timestamp")

    def _check_transactions(self, block: Block, parent_utxo: UTXOLedger) -> UTXOLedger:
        """
        Validate every transaction in the block against `parent_utxo`.
        Returns the UTXO set AFTER connecting this block.
        """
        txs = list(block.transactions)
        if not txs:
            raise ValidationError("empty block")
        if not Coinbase.is_coinbase(txs[0]):
            raise ValidationError("first tx must be coinbase")
        if any(Coinbase.is_coinbase(t) for t in txs[1:]):
            raise ValidationError("multiple coinbases")

        if block.compute_merkle_root() != block.header.merkle_root:
            raise ValidationError("bad merkle root")

        try:
            Coinbase.validate(txs[0], self.reward)
        except ValidationError:
            raise
        except Exception as e:
            raise ValidationError(f"coinbase: {e}") from e

        working = copy.deepcopy(parent_utxo)
        for i, tx in enumerate(txs[1:], start=1):
            try:
                working.apply(tx)
            except (LedgerValidationError, LedgerError) as e:
                raise ValidationError(f"tx {i}: {e}") from e

        Coinbase.seed(working, txs[0])
        return working

    def validate_block(self, block: Block) -> tuple[int, int, UTXOLedger]:
        """
        Pre validation against parent. Returns (height, cumulative_work, utxo).
        Does NOT mutate state.
        """
        if block.prev_hash not in self.blocks:
            raise ValidationError("unknown parent")
        parent = self.blocks[block.prev_hash]
        self._check_header(block)
        height = parent.height + 1
        utxo = self._check_transactions(block, parent.utxo_after)
        cumulative_work = parent.cumulative_work + TargetUtil.work_of_target(block.header.bits)
        return height, cumulative_work, utxo

    # connect

    def submit_block(self, block: Block) -> bool:
        """
        Validate, store, reorg if this block's chain has more work.
        Returns True if the block became the new active tip.
        """
        h = block.hash
        if h in self.blocks:
            return False

        height, cumulative_work, utxo = self.validate_block(block)

        self.blocks[h] = BlockMeta(
            block=block,
            height=height,
            cumulative_work=cumulative_work,
            utxo_after=utxo,
            status="side",
        )

        if cumulative_work > self.blocks[self.active_tip].cumulative_work:
            self._reorg_to(h)
            return True
        return False

    def _path(self, tip_hash: str) -> list[str]:
        """Walk from `tip_hash` back to genesis, return hashes root→tip."""
        path: list[str] = []
        cur = tip_hash
        while cur:
            path.append(cur)
            prev = self.blocks[cur].block.prev_hash
            if prev == NULL_HASH:
                break
            cur = prev
        return list(reversed(path))

    def _reorg_to(self, new_tip: str) -> None:
        """
        Switch active chain to `new_tip`.
        """
        old_path = self._path(self.active_tip)
        new_path = self._path(new_tip)

        fork_idx = 0
        while (fork_idx < min(len(old_path), len(new_path))
               and old_path[fork_idx] == new_path[fork_idx]):
            fork_idx += 1

        for h in old_path[fork_idx:]:
            self.blocks[h].status = "side"
        for h in new_path[fork_idx:]:
            self.blocks[h].status = "active"
        self.active_tip = new_tip

    # queries

    @property
    def tip(self) -> Block:
        return self.blocks[self.active_tip].block

    @property
    def height(self) -> int:
        return self.blocks[self.active_tip].height

    @property
    def utxo(self) -> UTXOLedger:
        return self.blocks[self.active_tip].utxo_after

    def active_chain(self) -> list[Block]:
        return [self.blocks[h].block for h in self._path(self.active_tip)]

    def stale_blocks(self) -> list[Block]:
        return [m.block for m in self.blocks.values() if m.status == "side"]

    def total_work(self) -> int:
        return self.blocks[self.active_tip].cumulative_work