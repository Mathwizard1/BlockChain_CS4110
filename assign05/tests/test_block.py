from __future__ import annotations

import pytest

from utxo_ledger import Transaction

from chainstate import Block, BlockHeader, Coinbase
from chainstate.util import (
    BLOCK_VERSION,
    DEFAULT_BITS,
    NULL_HASH,
    ValidationError,
    sha256d,
)
from conftest import print_result


def _coinbase(miner, height=0):
    return Coinbase.build(height, 50_000, miner.public_bytes, extra=b"t")


# BlockHeader validation

@print_result
def test_header_rejects_short_prev_hash():
    with pytest.raises(ValidationError):
        BlockHeader(1, "00" * 31, "11" * 32, 0, DEFAULT_BITS)


@print_result
def test_header_rejects_non_hex_prev_hash():
    with pytest.raises(ValidationError):
        BlockHeader(1, "zz" * 32, "11" * 32, 0, DEFAULT_BITS)


@print_result
def test_header_rejects_short_merkle_root():
    with pytest.raises(ValidationError):
        BlockHeader(1, NULL_HASH, "00" * 31, 0, DEFAULT_BITS)


@print_result
def test_header_rejects_negative_timestamp():
    with pytest.raises(ValidationError):
        BlockHeader(1, NULL_HASH, "00" * 32, -1, DEFAULT_BITS)


@print_result
def test_header_rejects_out_of_range_bits():
    with pytest.raises(ValidationError):
        BlockHeader(1, NULL_HASH, "00" * 32, 0, 1 << 32)


@print_result
def test_header_rejects_out_of_range_nonce():
    with pytest.raises(ValidationError):
        BlockHeader(1, NULL_HASH, "00" * 32, 0, DEFAULT_BITS, nonce=1 << 32)


# BlockHeader serialization

@print_result
def test_header_serializes_to_80_bytes():
    h = BlockHeader(BLOCK_VERSION, NULL_HASH, "aa" * 32, 1, DEFAULT_BITS, nonce=7)
    assert len(h.serialize()) == 80


@print_result
def test_header_serialize_little_endian_version():
    h = BlockHeader(1, NULL_HASH, "00" * 32, 0, 0, nonce=0)
    raw = h.serialize()
    assert raw[0:4] == (1).to_bytes(4, "little")


@print_result
def test_header_serialize_decodes_hex():
    h = BlockHeader(0, "ff" * 32, "ee" * 32, 0, 0, nonce=0)
    raw = h.serialize()
    assert raw[4:36] == b"\xff" * 32
    assert raw[36:68] == b"\xee" * 32


@print_result
def test_header_hash_is_sha256d_of_serialize():
    h = BlockHeader(1, NULL_HASH, "22" * 32, 100, DEFAULT_BITS, nonce=42)
    assert h.hash() == sha256d(h.serialize())
    assert h.hash_hex() == h.hash().hex()


@print_result
def test_header_nonce_changes_hash():
    a = BlockHeader(1, NULL_HASH, "22" * 32, 100, DEFAULT_BITS, nonce=0)
    b = BlockHeader(1, NULL_HASH, "22" * 32, 100, DEFAULT_BITS, nonce=1)
    assert a.hash() != b.hash()


# Block.build

@print_result
def test_block_build_sets_merkle_root(miner):
    cb = _coinbase(miner)
    blk = Block.build(NULL_HASH, (cb,), DEFAULT_BITS)
    assert blk.header.merkle_root == blk.compute_merkle_root()


@print_result
def test_block_build_sets_nonzero_timestamp(miner):
    blk = Block.build(NULL_HASH, (_coinbase(miner),), DEFAULT_BITS)
    assert blk.header.timestamp > 0


@print_result
def test_block_build_uses_provided_timestamp(miner):
    blk = Block.build(NULL_HASH, (_coinbase(miner),), DEFAULT_BITS, timestamp=12345)
    assert blk.header.timestamp == 12345


@print_result
def test_block_build_starts_with_zero_nonce(miner):
    blk = Block.build(NULL_HASH, (_coinbase(miner),), DEFAULT_BITS)
    assert blk.header.nonce == 0


@print_result
def test_block_prev_hash_and_hash(miner):
    blk = Block.build(NULL_HASH, (_coinbase(miner),), DEFAULT_BITS)
    assert blk.prev_hash == NULL_HASH
    assert blk.hash == blk.header.hash_hex()


@print_result
def test_block_stores_transactions_as_tuple(miner):
    cb = _coinbase(miner)
    blk = Block.build(NULL_HASH, (cb,), DEFAULT_BITS)
    assert isinstance(blk.transactions, tuple)
    assert blk.transactions == (cb,)


@print_result
def test_block_to_dict_shape(miner):
    blk = Block.build(NULL_HASH, (_coinbase(miner),), DEFAULT_BITS, timestamp=1)
    d = blk.to_dict()
    assert set(d) == {"header", "transactions"}
    assert d["header"]["prev_hash"] == NULL_HASH
    assert d["header"]["merkle_root"] == blk.header.merkle_root
    assert d["header"]["timestamp"] == 1
    assert len(d["transactions"]) == 1


@print_result
def test_block_to_dict_is_json_serializable(miner):
    import json
    blk = Block.build(NULL_HASH, (_coinbase(miner),), DEFAULT_BITS, timestamp=1)
    # round-trips through json.dumps without raising
    text = json.dumps(blk.to_dict())
    assert isinstance(text, str)