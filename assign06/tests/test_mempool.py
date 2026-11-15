from __future__ import annotations

import time

import pytest

from chainstate import Block, Coinbase
from utxo_ledger import P2PKH, PrevOutput, Transaction, TxInput, TxOutput
from utxo_ledger.util import ValidationError

from conftest import FUNDING_TXID, print_result
from blockchain.mempool import Mempool, Verdict
from blockchain.protocol import tx_wire_size
from blockchain.util import MEMPOOL_POLICY_DEFAULT


def _signed_spend(
    key,
    utxo,
    prev_out: PrevOutput,
    outputs: list[tuple[int, bytes]],
    fee: int = 0,
) -> Transaction:
    prev = utxo.lookup(prev_out)
    assert prev is not None
    total_out = sum(v for v, _ in outputs) + fee
    assert total_out <= prev.value, "spend exceeds input value"

    unsigned = Transaction(
        inputs=(TxInput(prev_output=prev_out,
                        public_key=key.public_bytes, signature=b""),),
        outputs=tuple(TxOutput(value=v, script=s) for v, s in outputs),
    )
    sig = key.sign(unsigned.sighash_for_input(0))
    return unsigned.with_inputs((TxInput(
        prev_output=prev_out,
        public_key=key.public_bytes,
        signature=sig,
    ),))


def _alice_pay_bob(alice, bob, utxo, prev_index: int = 0, fee: int = 1) -> Transaction:
    prev = utxo.lookup(PrevOutput(FUNDING_TXID, prev_index))
    bob_script = P2PKH.for_key(bob.public_bytes).to_script()
    return _signed_spend(
        alice, utxo,
        prev_out=PrevOutput(FUNDING_TXID, prev_index),
        outputs=[(prev.value - fee, bob_script)],
        fee=fee,
    )


# ---- construction / policy ----

@print_result
def test_default_policy_is_reject():
    m = Mempool()
    assert m._policy == "reject"
    assert MEMPOOL_POLICY_DEFAULT == "reject"


@print_result
def test_invalid_policy_rejected():
    with pytest.raises(Exception):
        Mempool(policy="wat")


@print_result
def test_empty_mempool_properties():
    m = Mempool()
    assert len(m) == 0
    assert m.total_bytes() == 0
    assert "abc" not in m
    assert m.entries() == ()
    assert m.ordered() == ()
    assert m.txids() == frozenset()


# ---- add: happy path ----

@print_result
def test_add_valid_tx(alice, bob, funded_ledger):
    m = Mempool()
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    result = m.add(tx, funded_ledger, peer_id="p1")
    assert result.verdict == Verdict.ACCEPTED
    assert result.txid == tx.txid()
    assert len(m) == 1
    assert tx.txid() in m
    assert m.total_bytes() > 0
    entry = m.get(tx.txid())
    assert entry is not None
    assert entry.fee == 5
    assert entry.peer_id == "p1"
    assert entry.size == m.total_bytes()


# ---- duplicate suppression ----

@print_result
def test_duplicate_is_rejected(alice, bob, funded_ledger):
    m = Mempool()
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    first = m.add(tx, funded_ledger)
    assert first.verdict == Verdict.ACCEPTED
    second = m.add(tx, funded_ledger)
    assert second.verdict == Verdict.DUPLICATE
    assert len(m) == 1


@print_result
def test_duplicate_does_not_refresh_ttl(alice, bob, funded_ledger):
    m = Mempool()
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    m.add(tx, funded_ledger)
    before = m.get(tx.txid()).received_at
    m.add(tx, funded_ledger)
    after = m.get(tx.txid()).received_at
    assert before == after


# ---- coinbase rejection ----

@print_result
def test_coinbase_is_rejected(alice):
    cb = Coinbase.build(1, 50_000, alice.public_bytes, extra=b"x")
    m = Mempool()
    result = m.add(cb, utxo=None)
    assert result.verdict == Verdict.COINBASE


# ---- validation propagation ----

@print_result
def test_invalid_tx_propagates_exception(alice, bob, funded_ledger):
    prev = funded_ledger.lookup(PrevOutput(FUNDING_TXID, 0))
    bob_script = P2PKH.for_key(bob.public_bytes).to_script()
    unsigned = Transaction(
        inputs=(TxInput(prev_output=PrevOutput(FUNDING_TXID, 0),
                        public_key=alice.public_bytes, signature=b"\x00" * 64),),
        outputs=(TxOutput(value=prev.value - 1, script=bob_script),),
    )
    m = Mempool()
    with pytest.raises(ValidationError):
        m.add(unsigned, funded_ledger)
    assert len(m) == 0


@print_result
def test_unknown_input_propagates(alice, bob, funded_ledger):
    prev = funded_ledger.lookup(PrevOutput(FUNDING_TXID, 0))
    bob_script = P2PKH.for_key(bob.public_bytes).to_script()
    unsigned = Transaction(
        inputs=(TxInput(prev_output=PrevOutput("ff" * 32, 0),
                        public_key=alice.public_bytes, signature=b"\x00" * 64),),
        outputs=(TxOutput(value=prev.value - 1, script=bob_script),),
    )
    m = Mempool()
    with pytest.raises(ValidationError) as exc:
        m.add(unsigned, funded_ledger)
    assert exc.value.code == "UNKNOWN_INPUT"


# ---- conflict handling ----

@print_result
def test_conflict_is_rejected_by_default(alice, bob, carol, funded_ledger):
    m = Mempool()
    tx1 = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    assert m.add(tx1, funded_ledger).verdict == Verdict.ACCEPTED
    tx2 = _alice_pay_bob(alice, carol, funded_ledger, prev_index=0, fee=5)
    result = m.add(tx2, funded_ledger)
    assert result.verdict == Verdict.CONFLICT
    assert tx1.txid() in m
    assert tx2.txid() not in m


@print_result
def test_rbf_replaces_lower_fee_rate(alice, bob, carol, funded_ledger):
    m = Mempool(policy="rbf")
    tx1 = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=1)
    assert m.add(tx1, funded_ledger).verdict == Verdict.ACCEPTED
    tx2 = _alice_pay_bob(alice, carol, funded_ledger, prev_index=0, fee=10)
    result = m.add(tx2, funded_ledger)
    assert result.verdict == Verdict.REPLACED
    assert result.replaced == (tx1.txid(),)
    assert tx1.txid() not in m
    assert tx2.txid() in m


@print_result
def test_rbf_rejects_lower_fee_rate(alice, bob, carol, funded_ledger):
    m = Mempool(policy="rbf")
    tx1 = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=10)
    assert m.add(tx1, funded_ledger).verdict == Verdict.ACCEPTED
    tx2 = _alice_pay_bob(alice, carol, funded_ledger, prev_index=0, fee=1)
    result = m.add(tx2, funded_ledger)
    assert result.verdict == Verdict.CONFLICT
    assert tx1.txid() in m


# ---- fee-rate ordering ----

@print_result
def test_ordered_sorts_by_fee_rate_then_txid(alice, bob, funded_ledger):
    m = Mempool()
    low = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=1)
    high = _alice_pay_bob(alice, bob, funded_ledger, prev_index=1, fee=50)
    m.add(low, funded_ledger)
    m.add(high, funded_ledger)
    ordered = m.ordered()
    assert ordered[0].txid() == high.txid()
    assert ordered[1].txid() == low.txid()


@print_result
def test_ordered_is_deterministic(alice, bob, funded_ledger):
    m = Mempool()
    a = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    b = _alice_pay_bob(alice, bob, funded_ledger, prev_index=1, fee=5)
    m.add(a, funded_ledger)
    m.add(b, funded_ledger)
    assert m.ordered() == m.ordered()


# ---- select_for_block ----

@print_result
def test_select_for_block_respects_fee_rate_priority(alice, bob, funded_ledger):
    m = Mempool()
    low = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=1)
    high = _alice_pay_bob(alice, bob, funded_ledger, prev_index=1, fee=50)
    m.add(low, funded_ledger)
    m.add(high, funded_ledger)
    selected = m.select_for_block()
    assert selected[0].txid() == high.txid()


@print_result
def test_select_for_block_respects_max_txs(alice, bob, funded_ledger):
    m = Mempool(max_block_txs=1)
    a = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    b = _alice_pay_bob(alice, bob, funded_ledger, prev_index=1, fee=10)
    m.add(a, funded_ledger)
    m.add(b, funded_ledger)
    selected = m.select_for_block()
    assert len(selected) == 1
    assert selected[0].txid() == b.txid()


# ---- remove_mined ----

@print_result
def test_remove_mined_drops_txids(alice, bob, funded_ledger):
    m = Mempool()
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    m.add(tx, funded_ledger)
    assert m.remove_mined([tx.txid()]) == 1
    assert len(m) == 0
    assert m.total_bytes() == 0


@print_result
def test_remove_mined_unknown_is_noop():
    m = Mempool()
    assert m.remove_mined(["aa" * 32, "bb" * 32]) == 0


# ---- expiry ----

@print_result
def test_expire_removes_old_entries(alice, bob, funded_ledger):
    m = Mempool(ttl_seconds=0.05)
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    m.add(tx, funded_ledger)
    assert len(m) == 1
    time.sleep(0.1)
    assert m.expire() == 1
    assert len(m) == 0


@print_result
def test_expire_leaves_recent_entries(alice, bob, funded_ledger):
    m = Mempool(ttl_seconds=10.0)
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    m.add(tx, funded_ledger)
    assert m.expire() == 0
    assert len(m) == 1


# ---- size cap ----

@print_result
def test_full_verdict_when_cap_cannot_evict_enough(alice, bob, funded_ledger):
    m = Mempool(max_bytes=1)
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    result = m.add(tx, funded_ledger)
    assert result.verdict == Verdict.FULL


@print_result
def test_size_cap_evicts_lower_fee_rate(alice, bob, funded_ledger):
    first = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=1)
    first_size = tx_wire_size(first)
    m = Mempool(max_bytes=first_size + 10)
    assert m.add(first, funded_ledger).verdict == Verdict.ACCEPTED
    second = _alice_pay_bob(alice, bob, funded_ledger, prev_index=1, fee=50)
    result = m.add(second, funded_ledger)
    assert result.verdict == Verdict.ACCEPTED
    assert first.txid() not in m
    assert second.txid() in m


# ---- reorg rescan ----

@print_result
def test_re_add_from_blocks_skips_coinbase(alice, funded_ledger):
    cb = Coinbase.build(1, 50_000, alice.public_bytes, extra=b"x")
    block = Block.build("00" * 32, (cb,), bits=0x207FFFFF, timestamp=1)
    m = Mempool()
    assert m.re_add_from_blocks([block], funded_ledger) == 0
    assert len(m) == 0


@print_result
def test_re_add_from_blocks_skips_invalid(alice, bob, funded_ledger):
    prev = funded_ledger.lookup(PrevOutput(FUNDING_TXID, 0))
    bob_script = P2PKH.for_key(bob.public_bytes).to_script()
    unsigned = Transaction(
        inputs=(TxInput(prev_output=PrevOutput("ff" * 32, 0),
                        public_key=alice.public_bytes, signature=b"\x00" * 64),),
        outputs=(TxOutput(value=prev.value - 1, script=bob_script),),
    )
    block = Block.build("00" * 32, (unsigned,), bits=0x207FFFFF, timestamp=1)
    m = Mempool()
    assert m.re_add_from_blocks([block], funded_ledger) == 0
    assert len(m) == 0


@print_result
def test_re_add_from_blocks_readds_valid(alice, bob, funded_ledger):
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    cb = Coinbase.build(1, 50_000, alice.public_bytes, extra=b"x")
    block = Block.build("00" * 32, (cb, tx), bits=0x207FFFFF, timestamp=1)
    m = Mempool()
    assert m.re_add_from_blocks([block], funded_ledger) == 1
    assert tx.txid() in m


@print_result
def test_re_add_from_blocks_skips_already_mempooled(alice, bob, funded_ledger):
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    m = Mempool()
    m.add(tx, funded_ledger)
    cb = Coinbase.build(1, 50_000, alice.public_bytes, extra=b"x")
    block = Block.build("00" * 32, (cb, tx), bits=0x207FFFFF, timestamp=1)
    assert m.re_add_from_blocks([block], funded_ledger) == 0
    assert len(m) == 1


# ---- cleared state ----

@print_result
def test_clear_empties_everything(alice, bob, funded_ledger):
    m = Mempool()
    tx = _alice_pay_bob(alice, bob, funded_ledger, prev_index=0, fee=5)
    m.add(tx, funded_ledger)
    m.clear()
    assert len(m) == 0
    assert m.total_bytes() == 0
    assert m.txids() == frozenset()