from __future__ import annotations

import pytest

from utxo_ledger import (
    KeyPair, P2PKH, PrevOutput, Transaction, TxInput, TxOutput, UTXOLedger,
)
from utxo_ledger.util import LedgerError, ValidationError
from conftest import print_result, FUNDING_TXID


# helpers

def _sign(tx_unsigned: Transaction, keypairs: list[KeyPair]) -> Transaction:
    signed = tuple(
        TxInput(i.prev_output, i.public_key,
                kp.sign(tx_unsigned.sighash_for_input(n)))
        for n, (i, kp) in enumerate(zip(tx_unsigned.inputs, keypairs))
    )
    return tx_unsigned.with_inputs(signed)


def _alice_pays_bob(alice: KeyPair, alice_lock: P2PKH, bob_lock: P2PKH,
    amount: int = 85, fee: int = 2) -> Transaction:
    """
    Build a signed two-input payment from alice to bob.
    """
    total_in = 110
    change = total_in - amount - fee
    tx0 = Transaction(
        inputs=(
            TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b""),
            TxInput(PrevOutput(FUNDING_TXID, 1), alice.public_bytes, b""),
        ),
        outputs=(
            TxOutput(amount, bob_lock.to_script()),
            TxOutput(change, alice_lock.to_script()),
        ),
    )
    return _sign(tx0, [alice, alice])


# ---------- happy path ----------

@print_result
def test_apply_happy_path(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    txid = funded_ledger.apply(tx)
    assert txid == tx.txid()
    assert funded_ledger.fee_for(txid) == 2
    assert funded_ledger.total_supply() == 108  # total_in - fee


@print_result
def test_validate_returns_txid_fee_consumed(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    txid, fee, consumed = funded_ledger.validate(tx)
    assert txid == tx.txid()
    assert fee == 2
    assert consumed == (PrevOutput(FUNDING_TXID, 0), PrevOutput(FUNDING_TXID, 1))


@print_result
def test_validate_does_not_mutate(funded_ledger, alice, alice_lock, bob_lock):
    before = funded_ledger.snapshot()
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    funded_ledger.validate(tx)
    assert funded_ledger.snapshot() == before


@print_result
def test_apply_creates_change_output(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    txid = funded_ledger.apply(tx)
    change_po = PrevOutput(txid, 1)
    assert funded_ledger.lookup(change_po).value == 23  # total_in - fee - amount


@print_result
def test_apply_creates_recipient_output(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    txid = funded_ledger.apply(tx)
    payment_po = PrevOutput(txid, 0)
    assert funded_ledger.lookup(payment_po).value == 85 # amount


# replay 

@print_result
def test_replay_rejected(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    funded_ledger.apply(tx)
    before = funded_ledger.snapshot()
    with pytest.raises(LedgerError) as ei:
        funded_ledger.apply(tx)
    assert ei.value.code == "TX_ALREADY_ACCEPTED"
    assert funded_ledger.snapshot() == before


# double spend

@print_result
def test_double_spend_rejected(funded_ledger, alice, alice_lock, bob_lock):
    funded_ledger.apply(_alice_pays_bob(alice, alice_lock, bob_lock))

    tx0 = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(40, bob_lock.to_script()),),
    )
    tx = _sign(tx0, [alice])
    before = funded_ledger.snapshot()
    with pytest.raises(ValidationError) as ei:
        funded_ledger.apply(tx)
    assert ei.value.code == "ALREADY_SPENT"
    assert funded_ledger.snapshot() == before


# structural rejections

@print_result
def test_reject_unknown_input(funded_ledger, alice, bob_lock):
    tx = Transaction(
        inputs=(TxInput(PrevOutput("f" * 64, 0), alice.public_bytes, b"\x00" * 64),),
        outputs=(TxOutput(10, bob_lock.to_script()),),
    )
    with pytest.raises(ValidationError) as ei:
        funded_ledger.validate(tx)
    assert ei.value.code == "UNKNOWN_INPUT"


@print_result
def test_reject_empty_inputs(funded_ledger, bob_lock):
    tx = Transaction(inputs=(), outputs=(TxOutput(1, bob_lock.to_script()),))
    with pytest.raises(ValidationError) as ei:
        funded_ledger.validate(tx)
    assert ei.value.code == "EMPTY_INPUTS"


@print_result
def test_reject_empty_outputs(funded_ledger, alice):
    tx = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b""),),
        outputs=(),
    )
    with pytest.raises(ValidationError) as ei:
        funded_ledger.validate(tx)
    assert ei.value.code == "EMPTY_OUTPUTS"


@print_result
def test_reject_duplicate_input(funded_ledger, alice, bob_lock):
    dup = TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b"\x00" * 64)
    tx = Transaction(
        inputs=(dup, dup),
        outputs=(TxOutput(40, bob_lock.to_script()),),
    )
    with pytest.raises(ValidationError) as ei:
        funded_ledger.validate(tx)
    assert ei.value.code == "DUPLICATE_INPUT"


# crypto rejections

@print_result
def test_reject_negative_output(funded_ledger, alice, alice_lock, bob_lock):
    """A negative output must be rejected at construction time."""
    with pytest.raises(ValueError):
        TxOutput(-10, alice_lock.to_script())


@print_result
def test_reject_excessive_creation(funded_ledger, alice, bob_lock):
    tx0 = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(10_000, bob_lock.to_script()),),
    )
    tx = _sign(tx0, [alice])
    with pytest.raises(ValidationError) as ei:
        funded_ledger.validate(tx)
    assert ei.value.code == "EXCESSIVE_CREATION"


@print_result
def test_reject_bad_signature(funded_ledger, alice, bob_lock):
    tx0 = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(40, bob_lock.to_script()),),
    )
    sig = alice.sign(tx0.sighash_for_input(0))
    tampered = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, sig),),
        outputs=(TxOutput(39, bob_lock.to_script()),),   # tampered amount
    )
    with pytest.raises(ValidationError) as ei:
        funded_ledger.validate(tampered)
    assert ei.value.code == "BAD_SIGNATURE"


@print_result
def test_reject_pubkey_mismatch(funded_ledger, bob, bob_lock):
    tx0 = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), bob.public_bytes, b""),),
        outputs=(TxOutput(40, bob_lock.to_script()),),
    )
    tx = _sign(tx0, [bob])
    with pytest.raises(ValidationError) as ei:
        funded_ledger.validate(tx)
    assert ei.value.code == "PUBKEY_MISMATCH"


@print_result
def test_reject_non_p2pkh_lock(alice, bob_lock):
    ledger = UTXOLedger()
    ledger.seed(PrevOutput("b" * 64, 0), TxOutput(50, b"\x00" * 25))
    tx0 = Transaction(
        inputs=(TxInput(PrevOutput("b" * 64, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(50, bob_lock.to_script()),),
    )
    tx = _sign(tx0, [alice])
    with pytest.raises(ValidationError) as ei:
        ledger.validate(tx)
    assert ei.value.code == "NON_P2PKH_LOCK"


# atomicity

@print_result
def test_validation_failure_leaves_state_unchanged(funded_ledger, alice, bob_lock):
    before = funded_ledger.snapshot()
    tx0 = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(10_000, bob_lock.to_script()),),
    )
    tx = _sign(tx0, [alice])
    with pytest.raises(ValidationError):
        funded_ledger.apply(tx)
    assert funded_ledger.snapshot() == before


# seeding

@print_result
def test_seed_duplicate_rejected(alice_lock):
    ledger = UTXOLedger()
    po = PrevOutput("c" * 64, 0)
    ledger.seed(po, TxOutput(10, alice_lock.to_script()))
    with pytest.raises(LedgerError) as ei:
        ledger.seed(po, TxOutput(20, alice_lock.to_script()))
    assert ei.value.code == "ALREADY_KNOWN"


# persistence

@print_result
def test_save_load_roundtrip(funded_ledger, alice, alice_lock, bob_lock, tmp_path):
    funded_ledger.apply(_alice_pays_bob(alice, alice_lock, bob_lock))
    path = tmp_path / "ledger.json"
    funded_ledger.save(path)
    reloaded = UTXOLedger.load(path)
    assert reloaded.snapshot() == funded_ledger.snapshot()


@print_result
def test_reload_preserves_replay_guard(funded_ledger, alice, alice_lock, bob_lock, tmp_path):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    funded_ledger.apply(tx)
    path = tmp_path / "ledger.json"
    funded_ledger.save(path)
    reloaded = UTXOLedger.load(path)
    with pytest.raises(LedgerError) as ei:
        reloaded.apply(tx)
    assert ei.value.code == "TX_ALREADY_ACCEPTED"


@print_result
def test_reload_preserves_spent_guard(funded_ledger, alice, alice_lock, bob_lock, tmp_path):
    funded_ledger.apply(_alice_pays_bob(alice, alice_lock, bob_lock))
    path = tmp_path / "ledger.json"
    funded_ledger.save(path)
    reloaded = UTXOLedger.load(path)
    tx0 = Transaction(
        inputs=(TxInput(PrevOutput(FUNDING_TXID, 0), alice.public_bytes, b""),),
        outputs=(TxOutput(40, bob_lock.to_script()),),
    )
    tx = _sign(tx0, [alice])
    with pytest.raises(ValidationError) as ei:
        reloaded.validate(tx)
    assert ei.value.code == "ALREADY_SPENT"


@print_result
def test_fee_recorded(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock)
    funded_ledger.apply(tx)
    assert funded_ledger.fee_for(tx.txid()) == 2


# alternate tests

@print_result
def test_apply_with_different_amount(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock, amount=50, fee=5)
    txid = funded_ledger.apply(tx)
    assert funded_ledger.lookup(PrevOutput(txid, 0)).value == 50
    assert funded_ledger.lookup(PrevOutput(txid, 1)).value == 55   # 110 - 50 - 5
    assert funded_ledger.fee_for(txid) == 5


@print_result
def test_apply_zero_change(funded_ledger, alice, alice_lock, bob_lock):
    tx = _alice_pays_bob(alice, alice_lock, bob_lock, amount=108, fee=2)
    txid = funded_ledger.apply(tx)
    assert len(tx.outputs) == 2
    # helper emits a zero-valued output. 
    # This test proves the ledger still accepts
    assert funded_ledger.lookup(PrevOutput(txid, 1)).value == 0