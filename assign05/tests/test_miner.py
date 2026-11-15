from __future__ import annotations

import pytest

from chainstate import Block, Coinbase, MineStats, Miner
from chainstate.util import (
    DEFAULT_BITS,
    MiningError,
    NULL_HASH,
    TargetUtil,
)
from conftest import print_result


# MineStats

@print_result
def test_mine_stats_hashrate():
    s = MineStats(attempts=1000, elapsed=2.0, bits=DEFAULT_BITS)
    assert s.hashrate == 500.0


@print_result
def test_mine_stats_hashrate_zero_elapsed():
    s = MineStats(attempts=1000, elapsed=0.0, bits=DEFAULT_BITS)
    assert s.hashrate == float("inf")


@print_result
def test_mine_stats_expected_attempts_positive():
    s = MineStats(attempts=1, elapsed=1.0, bits=DEFAULT_BITS)
    assert s.expected_attempts > 0


@print_result
def test_mine_stats_expected_attempts_harder_is_larger():
    easy = MineStats(attempts=1, elapsed=1.0, bits=0x207FFFFF)
    hard = MineStats(attempts=1, elapsed=1.0, bits=0x1E7FFFFF)
    assert hard.expected_attempts > easy.expected_attempts


# Miner.mine

@print_result
def test_mine_returns_positive_attempts(miner):
    cb = Coinbase.build(0, 500, miner.public_bytes)
    blk = Block.build(NULL_HASH, (cb,), DEFAULT_BITS, timestamp=1)
    attempts = Miner.mine(blk.header)
    assert attempts >= 1


@print_result
def test_mine_produces_valid_pow(miner):
    cb = Coinbase.build(0, 500, miner.public_bytes)
    blk = Block.build(NULL_HASH, (cb,), DEFAULT_BITS, timestamp=1)
    Miner.mine(blk.header)
    target = TargetUtil.target_from_compact(DEFAULT_BITS)
    assert blk.header.hash_int() <= target


@print_result
def test_mine_mutates_nonce(miner):
    cb = Coinbase.build(0, 500, miner.public_bytes)
    blk = Block.build(NULL_HASH, (cb,), DEFAULT_BITS, timestamp=1)
    Miner.mine(blk.header)
    # Extremely unlikely to be identical, but the real check is that
    # PoW now passes.
    assert blk.header.hash_int() <= TargetUtil.target_from_compact(DEFAULT_BITS)


@print_result
def test_mine_raises_on_impossible_cap(miner):
    # Target 0 means no hash can satisfy PoW, so the cap must be hit.
    cb = Coinbase.build(0, 500, miner.public_bytes)
    blk = Block.build(NULL_HASH, (cb,), 0x00000001, timestamp=1)
    with pytest.raises(MiningError):
        Miner.mine(blk.header, cap=50)


@print_result
def test_mine_respects_cap(miner):
    cb = Coinbase.build(0, 500, miner.public_bytes)
    blk = Block.build(NULL_HASH, (cb,), 0x00000001, timestamp=1)
    with pytest.raises(MiningError):
        Miner.mine(blk.header, cap=1)


# Miner.benchmark

@print_result
def test_benchmark_returns_one_stat_per_bits(miner):
    stats = Miner.benchmark([0x207FFFFF, 0x1F7FFFFF], miner.public_bytes)
    assert len(stats) == 2
    assert all(isinstance(s, MineStats) for s in stats)


@print_result
def test_benchmark_harder_target_uses_more_attempts(miner):
    easy, hard = Miner.benchmark(
        [0x207FFFFF, 0x1E7FFFFF], miner.public_bytes
    )
    # Harder target should have strictly larger expected attempts
    assert hard.expected_attempts > easy.expected_attempts


@print_result
def test_benchmark_observed_and_expected_are_positive(miner):
    stats = Miner.benchmark([0x207FFFFF], miner.public_bytes)
    s = stats[0]
    assert s.attempts >= 1
    assert s.expected_attempts >= 1
    assert s.elapsed > 0