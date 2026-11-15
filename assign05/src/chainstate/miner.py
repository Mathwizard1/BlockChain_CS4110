from __future__ import annotations

import time
from dataclasses import dataclass

from .block import Block, BlockHeader
from .coinbase import Coinbase
from .util import (
    DEFAULT_MINING_CAP,
    MiningError,
    TargetUtil,
)


@dataclass
class MineStats:
    """
    MineStats Results
    """
    attempts: int
    elapsed: float
    bits: int

    @property
    def hashrate(self) -> float:
        return self.attempts / self.elapsed if self.elapsed else float("inf")

    @property
    def expected_attempts(self) -> float:
        return (1 << 256) / (TargetUtil.target_from_compact(self.bits) + 1)


class Miner:
    """
    Mining operations
    """

    @staticmethod
    def mine(header: BlockHeader, cap: int = DEFAULT_MINING_CAP) -> int:
        """
        Mutate `header.nonce` until its hash_int <= target.
        Raises MiningError if the cap is exceeded
        """
        target = TargetUtil.target_from_compact(header.bits)
        for nonce in range(cap):
            header.nonce = nonce
            if header.hash_int() <= target:
                return nonce + 1
        raise MiningError(
            f"no valid nonce within {cap} attempts "
            f"(bits=0x{header.bits:08x})"
        )

    @staticmethod
    def benchmark(bits_list: list[int], pubkey: bytes) -> list[MineStats]:
        results: list[MineStats] = []
        for bits in bits_list:
            cb = Coinbase.build(1, 1, pubkey, extra=f"bits={bits:08x}".encode())
            block = Block.build("00" * 32, (cb,), bits=bits, timestamp=1)
            t0 = time.perf_counter()
            attempts = Miner.mine(block.header)
            elapsed = time.perf_counter() - t0
            results.append(MineStats(attempts=attempts, elapsed=elapsed, bits=bits))
        return results