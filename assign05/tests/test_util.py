from __future__ import annotations

import pytest

from chainstate.util import (
    ConfigError,
    DEFAULT_BITS,
    DEFAULT_REWARD,
    GENESIS_PUBKEY,
    HEADER_SIZE,
    MAX_TARGET,
    MiningError,
    NULL_HASH,
    TargetUtil,
    ValidationError,
    merkle_root,
    sha256d,
    sha256d_int,
)
from utxo_ledger.util import MAX_MONEY
from conftest import print_result


# constants

@print_result
def test_reward_fits_max_money():
    assert 0 < DEFAULT_REWARD <= MAX_MONEY


@print_result
def test_header_size_is_80():
    assert HEADER_SIZE == 80


@print_result
def test_null_hash_is_64_zeros():
    assert NULL_HASH == "00" * 32


@print_result
def test_genesis_pubkey_shape():
    assert len(GENESIS_PUBKEY) == 33
    assert GENESIS_PUBKEY[:1] == b"\x02"


# hashing

@print_result
def test_sha256d_known_vector():
    # sha256d(b"") = sha256(sha256(b""))
    expected = "5df6e0e2761359d30a8275058e299fcc0381534545f55cf43e41983f5d4c9456"
    assert sha256d(b"").hex() == expected


@print_result
def test_sha256d_int_big_endian():
    raw = sha256d(b"abc")
    assert sha256d_int(b"abc") == int.from_bytes(raw, "big")


@print_result
def test_sha256d_int_range():
    # sha256d returns 32 bytes → int is in [0, 2^256)
    assert 0 <= sha256d_int(b"x") < (1 << 256)


# merkle root

@print_result
def test_merkle_empty_returns_32_zeros():
    assert merkle_root([]) == b"\x00" * 32


@print_result
def test_merkle_single_leaf_is_the_leaf():
    txid = sha256d(b"only")
    assert merkle_root([txid]) == txid


@print_result
def test_merkle_two_leaves():
    a, b = sha256d(b"a"), sha256d(b"b")
    assert merkle_root([a, b]) == sha256d(a + b)


@print_result
def test_merkle_three_leaves_duplicates_last():
    a, b, c = sha256d(b"a"), sha256d(b"b"), sha256d(b"c")
    expected = sha256d(sha256d(a + b) + sha256d(c + c))
    assert merkle_root([a, b, c]) == expected


@print_result
def test_merkle_accepts_hex_strings():
    a, b = sha256d(b"a"), sha256d(b"b")
    assert merkle_root([a.hex(), b.hex()]) == sha256d(a + b)


@print_result
def test_merkle_rejects_short_txid():
    with pytest.raises(ValidationError):
        merkle_root([b"\x00" * 31])


@print_result
def test_merkle_rejects_long_txid():
    with pytest.raises(ValidationError):
        merkle_root([b"\x00" * 33])


# TargetUtil

@print_result
def test_target_from_compact_default_bits():
    # 0x207FFFFF → mantissa 0x7FFFFF shifted left by (0x20-3)*8 bytes
    expected = 0x7FFFFF << (8 * (0x20 - 3))
    assert TargetUtil.target_from_compact(DEFAULT_BITS) == expected


@print_result
def test_target_from_compact_small_exponent():
    # exponent = 2 → shift right
    assert TargetUtil.target_from_compact(0x0201FFFF) == 0x01FFFF >> (8 * 1)


@print_result
def test_compact_from_target_roundtrip():
    bits = DEFAULT_BITS
    target = TargetUtil.target_from_compact(bits)
    assert TargetUtil.compact_from_target(target) == bits


@print_result
def test_compact_from_target_rejects_zero():
    with pytest.raises(ConfigError):
        TargetUtil.compact_from_target(0)


@print_result
def test_compact_from_target_rejects_overflow():
    with pytest.raises(ConfigError):
        TargetUtil.compact_from_target(MAX_TARGET + 1)


@print_result
def test_work_of_target_monotonic():
    easy = TargetUtil.work_of_target(0x207FFFFF)
    hard = TargetUtil.work_of_target(0x1F7FFFFF)
    assert hard > easy


@print_result
def test_work_of_target_zero_bits_raises():
    with pytest.raises(ConfigError):
        TargetUtil.work_of_target(0x00000000)


@print_result
def test_check_target_valid():
    TargetUtil.check_target(DEFAULT_BITS)  # no raise


@print_result
def test_check_target_zero_raises():
    with pytest.raises(ConfigError):
        TargetUtil.check_target(0x00000000)


# error hierarchy

@print_result
def test_errors_share_base():
    for exc in (ValidationError, MiningError, ConfigError):
        assert issubclass(exc, Exception)


@print_result
def test_validation_error_message():
    e = ValidationError("invalid PoW")
    assert "invalid PoW" in str(e)