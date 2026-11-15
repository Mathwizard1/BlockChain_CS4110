from __future__ import annotations

import pytest

from utxo_ledger import (
    LedgerError, PrevOutput, Transaction, TxOutput, UTXOLedger, P2PKH,
)
from utxo_ledger.util import MAX_MONEY

from chainstate import Coinbase
from chainstate.util import (
    COINBASE_INDEX,
    NULL_HASH,
    ValidationError,
)
from conftest import print_result


@print_result
def test_is_coinbase_true_for_built_coinbase(miner):
    cb = Coinbase.build(0, 1000, miner.public_bytes)
    assert Coinbase.is_coinbase(cb)


@print_result
def test_is_coinbase_false_for_empty_tx():
    assert not Coinbase.is_coinbase(Transaction(inputs=(), outputs=()))


@print_result
def test_is_coinbase_false_for_normal_payment(miner):
    # A tx with a real PrevOutput is not a coinbase
    from conftest import make_payment
    tx = make_payment(PrevOutput("aa" * 32, 0), miner, miner.public_bytes, 100)
    assert not Coinbase.is_coinbase(tx)


# build

@print_result
def test_build_returns_single_input_single_output(miner):
    cb = Coinbase.build(7, 500, miner.public_bytes)
    assert len(cb.inputs) == 1
    assert len(cb.outputs) == 1


@print_result
def test_build_input_has_null_outpoint(miner):
    cb = Coinbase.build(7, 500, miner.public_bytes)
    po = cb.inputs[0].prev_output
    assert po.txid == NULL_HASH
    assert po.index == COINBASE_INDEX


@print_result
def test_build_input_has_empty_signature(miner):
    cb = Coinbase.build(7, 500, miner.public_bytes)
    assert cb.inputs[0].signature == b""


@print_result
def test_build_input_public_key_encodes_height(miner):
    cb = Coinbase.build(42, 500, miner.public_bytes)
    assert cb.inputs[0].public_key.startswith(b"h=42;")


@print_result
def test_build_extra_changes_txid(miner):
    a = Coinbase.build(1, 500, miner.public_bytes, extra=b"A")
    b = Coinbase.build(1, 500, miner.public_bytes, extra=b"B")
    assert a.txid() != b.txid()


@print_result
def test_build_height_changes_txid(miner):
    a = Coinbase.build(1, 500, miner.public_bytes)
    b = Coinbase.build(2, 500, miner.public_bytes)
    assert a.txid() != b.txid()


@print_result
def test_build_output_script_is_p2pkh(miner):
    cb = Coinbase.build(1, 500, miner.public_bytes)
    p2pkh = P2PKH.from_script(cb.outputs[0].script)
    assert p2pkh is not None
    assert p2pkh.matches_key(miner.public_bytes)


@print_result
def test_build_output_value_is_reward(miner):
    cb = Coinbase.build(1, 12345, miner.public_bytes)
    assert cb.outputs[0].value == 12345


@print_result
def test_build_rejects_negative_reward(miner):
    with pytest.raises(ValidationError):
        Coinbase.build(1, -1, miner.public_bytes)


@print_result
def test_build_rejects_reward_over_max_money(miner):
    with pytest.raises(ValidationError):
        Coinbase.build(1, MAX_MONEY + 1, miner.public_bytes)


@print_result
def test_build_rejects_height_out_of_range(miner):
    with pytest.raises(ValidationError):
        Coinbase.build(1 << 32, 500, miner.public_bytes)


# validate

@print_result
def test_validate_accepts_well_formed_coinbase(miner):
    cb = Coinbase.build(1, 500, miner.public_bytes)
    Coinbase.validate(cb, reward=1000)  # no raise


@print_result
def test_validate_rejects_non_coinbase(miner):
    from conftest import make_payment
    tx = make_payment(PrevOutput("aa" * 32, 0), miner, miner.public_bytes, 100)
    with pytest.raises(ValidationError):
        Coinbase.validate(tx, reward=1000)


@print_result
def test_validate_rejects_excess_reward(miner):
    cb = Coinbase.build(1, 500, miner.public_bytes)
    with pytest.raises(ValidationError):
        Coinbase.validate(cb, reward=499)


@print_result
def test_validate_accepts_equal_reward(miner):
    cb = Coinbase.build(1, 500, miner.public_bytes)
    Coinbase.validate(cb, reward=500)  # no raise


# seed

@print_result
def test_seed_inserts_outputs(miner):
    cb = Coinbase.build(1, 500, miner.public_bytes)
    ledger = UTXOLedger()
    Coinbase.seed(ledger, cb)
    assert len(ledger.list_utxos()) == 1
    po, out = ledger.list_utxos()[0]
    assert po.txid == cb.txid()
    assert po.index == 0
    assert out.value == 500


@print_result
def test_seed_twice_raises(miner):
    cb = Coinbase.build(1, 500, miner.public_bytes)
    ledger = UTXOLedger()
    Coinbase.seed(ledger, cb)
    with pytest.raises(LedgerError):
        Coinbase.seed(ledger, cb)