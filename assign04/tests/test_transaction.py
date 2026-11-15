from __future__ import annotations

import pytest

from utxo_ledger import KeyPair, P2PKH, PrevOutput, Transaction, TxInput, TxOutput
from utxo_ledger.util import parse_json
from conftest import print_result


# ---------- PrevOutput ----------

@print_result
def test_prev_output_rejects_short_txid():
    with pytest.raises(ValueError):
        PrevOutput("abc", 0)


@print_result
def test_prev_output_rejects_non_hex_txid():
    with pytest.raises(ValueError):
        PrevOutput("z" * 64, 0)


@print_result
def test_prev_output_rejects_negative_index():
    with pytest.raises(ValueError):
        PrevOutput("a" * 64, -1)


@print_result
def test_prev_output_is_hashable_and_comparable():
    a = PrevOutput("a" * 64, 0)
    b = PrevOutput("a" * 64, 0)
    assert a == b
    assert hash(a) == hash(b)
    d = {a: "x"}
    assert d[b] == "x"


# ---------- TxOutput ----------

@print_result
def test_tx_output_rejects_negative_value():
    with pytest.raises(ValueError):
        TxOutput(-1, b"\x00" * 25)


@print_result
def test_tx_output_accepts_zero():
    o = TxOutput(0, b"\x00" * 25)
    assert o.value == 0


# ---------- Transaction ----------

def _build_signed_tx(alice: KeyPair, alice_lock: P2PKH,
                     bob_lock: P2PKH) -> Transaction:
    """Two-input payment alice → bob, signed."""
    tx0 = Transaction(
        inputs=(
            TxInput(PrevOutput("a" * 64, 0), alice.public_bytes, b""),
            TxInput(PrevOutput("a" * 64, 1), alice.public_bytes, b""),
        ),
        outputs=(
            TxOutput(85, bob_lock.to_script()),
            TxOutput(23, alice_lock.to_script()),
        ),
    )
    signed = tuple(
        TxInput(i.prev_output, i.public_key,
                alice.sign(tx0.sighash_for_input(n)))
        for n, i in enumerate(tx0.inputs)
    )
    return tx0.with_inputs(signed)


@print_result
def test_txid_is_64_hex_chars(alice, alice_lock, bob_lock):
    tx = _build_signed_tx(alice, alice_lock, bob_lock)
    txid = tx.txid()
    assert len(txid) == 64
    int(txid, 16)  # parses as hex


@print_result
def test_txid_is_stable_for_equal_transactions(alice, alice_lock, bob_lock):
    a = _build_signed_tx(alice, alice_lock, bob_lock)
    b = _build_signed_tx(alice, alice_lock, bob_lock)
    assert a.txid() == b.txid()


@print_result
def test_txid_ignores_signature_values(alice, alice_lock, bob_lock):
    """txid covers (prev_outputs, pubkeys, outputs) — not signature bytes."""
    unsigned = Transaction(
        inputs=(
            TxInput(PrevOutput("a" * 64, 0), alice.public_bytes, b""),
            TxInput(PrevOutput("a" * 64, 1), alice.public_bytes, b""),
        ),
        outputs=(
            TxOutput(85, bob_lock.to_script()),
            TxOutput(23, alice_lock.to_script()),
        ),
    )
    signed = _build_signed_tx(alice, alice_lock, bob_lock)
    assert unsigned.txid() == signed.txid()


@print_result
def test_txid_changes_when_output_changes(alice, alice_lock, bob_lock):
    a = _build_signed_tx(alice, alice_lock, bob_lock)
    tampered = a.with_inputs(a.inputs).with_inputs(a.inputs)  # same shape
    # actually change an output:
    tampered = Transaction(
        inputs=a.inputs,
        outputs=(
            TxOutput(84, bob_lock.to_script()),
            TxOutput(24, alice_lock.to_script()),
        ),
    )
    assert a.txid() != tampered.txid()


@print_result
def test_sighash_differs_per_input(alice, alice_lock, bob_lock):
    tx = _build_signed_tx(alice, alice_lock, bob_lock)
    assert tx.sighash_for_input(0) != tx.sighash_for_input(1)


@print_result
def test_sighash_out_of_range_raises(alice, alice_lock, bob_lock):
    tx = _build_signed_tx(alice, alice_lock, bob_lock)
    with pytest.raises(IndexError):
        tx.sighash_for_input(2)
    with pytest.raises(IndexError):
        tx.sighash_for_input(-1)


@print_result
def test_transaction_is_immutable(alice, alice_lock, bob_lock):
    tx = _build_signed_tx(alice, alice_lock, bob_lock)
    with pytest.raises(Exception):
        tx.inputs = ()   # type: ignore # frozen dataclass cannot reassign


@print_result
def test_with_inputs_returns_new_instance(alice, alice_lock, bob_lock):
    tx0 = Transaction(
        inputs=(TxInput(PrevOutput("a" * 64, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(40, bob_lock.to_script()),),
    )
    sig = alice.sign(tx0.sighash_for_input(0))
    tx1 = tx0.with_inputs((
        TxInput(PrevOutput("a" * 64, 0), alice.public_bytes, sig),
    ))
    assert tx0 is not tx1
    assert tx0.inputs[0].signature == b""
    assert tx1.inputs[0].signature == sig


@print_result
def test_transaction_to_dict_from_dict_roundtrip(alice, alice_lock, bob_lock):
    tx = _build_signed_tx(alice, alice_lock, bob_lock)
    assert Transaction.from_dict(tx.to_dict()).to_dict() == tx.to_dict()


@print_result
def test_prev_output_dict_roundtrip():
    po = PrevOutput("a" * 64, 3)
    assert PrevOutput.from_dict(po.to_dict()) == po


@print_result
def test_tx_output_dict_roundtrip():
    o = TxOutput(123, b"\x76\xa9\x14" + b"\x00" * 20 + b"\x88\xac")
    assert TxOutput.from_dict(o.to_dict()) == o