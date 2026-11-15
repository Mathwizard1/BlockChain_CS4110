from __future__ import annotations

import pytest

from utxo_ledger import PrevOutput, TxInput, TxOutput, Transaction

from chainstate import (
    Block,
    ChainState,
    Coinbase,
    DEFAULT_BITS,
    DEFAULT_REWARD,
    Miner,
    NULL_HASH,
    TargetUtil,
    ValidationError,
)
from conftest import make_payment, print_result


# helpers

def _chain(miner, bits: int = DEFAULT_BITS) -> ChainState:
    return ChainState(bits=bits, reward=DEFAULT_REWARD,
                      genesis_pubkey=miner.public_bytes)


def _forced_chain(miner, bits: int) -> ChainState:
    """
    Build a chain whose subsequent blocks will use `bits`, by mutating
    the instance attribute after genesis. Genesis itself is mined at
    DEFAULT_BITS so every branch shares the same genesis block hash.
    """
    c = _chain(miner, bits=DEFAULT_BITS)
    c.bits = bits
    return c


@print_result
def test_genesis_height_zero(chain):
    assert chain.height == 0


@print_result
def test_genesis_tip_hash_matches_active_tip(chain):
    assert chain.tip.hash == chain.active_tip


@print_result
def test_genesis_has_one_utxo(chain):
    assert len(chain.utxo.list_utxos()) == 1


@print_result
def test_genesis_utxo_pays_reward_to_miner(chain, miner):
    from utxo_ledger import P2PKH
    utxos = chain.utxo.list_utxos()
    _, out = utxos[0]
    lock = P2PKH.from_script(out.script)
    assert lock is not None
    assert lock.matches_key(miner.public_bytes)
    assert out.value == DEFAULT_REWARD


@print_result
def test_genesis_cumulative_work_matches_target(chain):
    expected = TargetUtil.work_of_target(chain.tip.header.bits)
    assert chain.total_work() == expected


@print_result
def test_genesis_prev_hash_is_null(chain):
    assert chain.tip.prev_hash == NULL_HASH


@print_result
def test_mine_block_does_not_submit(chain, miner):
    h_before = chain.height
    tip_before = chain.active_tip
    chain.mine_block([], miner.public_bytes)
    assert chain.height == h_before
    assert chain.active_tip == tip_before


@print_result
def test_mine_block_returns_valid_pow(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    target = TargetUtil.target_from_compact(blk.header.bits)
    assert blk.header.hash_int() <= target


@print_result
def test_mine_block_links_to_tip(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    assert blk.prev_hash == chain.tip.hash


@print_result
def test_mine_block_height_in_coinbase_tag(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    cb = blk.transactions[0]
    assert cb.inputs[0].public_key.startswith(b"h=1;")


@print_result
def test_mine_block_includes_provided_transactions(chain, miner, bob):
    cb_po = chain.utxo.list_utxos()[0][0]
    tx = make_payment(cb_po, miner, bob.public_bytes, 10_000)
    blk = chain.mine_block([tx], miner.public_bytes)
    assert len(blk.transactions) == 2  # coinbase + payment


@print_result
def test_submit_valid_block_advances_tip(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    assert chain.submit_block(blk) is True
    assert chain.height == 1
    assert chain.active_tip == blk.hash
    assert chain.tip.hash == blk.hash


@print_result
def test_submit_duplicate_returns_false(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    assert chain.submit_block(blk) is True
    assert chain.submit_block(blk) is False
    assert chain.height == 1


@print_result
def test_submit_two_blocks_in_sequence(chain, miner):
    for _ in range(3):
        blk = chain.mine_block([], miner.public_bytes)
        assert chain.submit_block(blk)
    assert chain.height == 3


@print_result
def test_active_chain_length_matches_height(chain, miner):
    for _ in range(3):
        chain.submit_block(chain.mine_block([], miner.public_bytes))
    assert len(chain.active_chain()) == chain.height + 1  # +1 for genesis


@print_result
def test_submit_payment_block_creates_recipient_coin(chain, miner, bob):
    cb_po = chain.utxo.list_utxos()[0][0]
    tx = make_payment(cb_po, miner, bob.public_bytes, 10_000)
    blk = chain.mine_block([tx], miner.public_bytes)
    assert chain.submit_block(blk)
    bob_coins = [u for _, u in chain.utxo.list_utxos() if u.value == 10_000]
    assert len(bob_coins) == 1


@print_result
def test_submit_payment_spends_sender_coin(chain, miner, bob):
    cb_po = chain.utxo.list_utxos()[0][0]
    genesis_cb_txid = cb_po.txid
    tx = make_payment(cb_po, miner, bob.public_bytes, 10_000)
    blk = chain.mine_block([tx], miner.public_bytes)
    assert chain.submit_block(blk)
    # The original genesis coinbase outpoint must no longer be live
    still_live = [po for po, _ in chain.utxo.list_utxos()
                  if po.txid == genesis_cb_txid]
    assert still_live == []


# rejection: invalid PoW

@print_result
def test_reject_invalid_pow(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    target = TargetUtil.target_from_compact(blk.header.bits)
    # Advance the nonce until PoW is guaranteed broken.
    for _ in range(32):
        blk.header.nonce = (blk.header.nonce + 1) & 0xFFFFFFFF
        if blk.header.hash_int() > target:
            break
    else:
        pytest.skip("could not find a bad nonce in 32 tries (astronomically unlikely)")
    assert blk.header.hash_int() > target
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


# rejection: incorrect Merkle root

@print_result
def test_reject_wrong_merkle_root(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    blk.header.merkle_root = "ff" * 32
    Miner.mine(blk.header)  # re-mine so PoW is valid on the tampered header
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


# rejection: excess coinbase value

@print_result
def test_reject_excess_coinbase(chain, miner):
    tip = chain.tip
    bad_cb = Coinbase.build(1, DEFAULT_REWARD + 1, miner.public_bytes,
                            extra=b"overflow")
    bad = Block.build(tip.hash, (bad_cb,), DEFAULT_BITS, timestamp=1)
    Miner.mine(bad.header)
    with pytest.raises(ValidationError):
        chain.submit_block(bad)
    assert chain.height == 0


# rejection: coinbase structure

@print_result
def test_reject_non_coinbase_first_tx(chain, miner, bob):
    cb_po = chain.utxo.list_utxos()[0][0]
    tx = make_payment(cb_po, miner, bob.public_bytes, 10_000)
    blk = Block.build(chain.tip.hash, (tx,), DEFAULT_BITS, timestamp=1)
    Miner.mine(blk.header)
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


@print_result
def test_reject_multiple_coinbases(chain, miner):
    cb1 = Coinbase.build(1, DEFAULT_REWARD, miner.public_bytes, extra=b"a")
    cb2 = Coinbase.build(1, DEFAULT_REWARD, miner.public_bytes, extra=b"b")
    blk = Block.build(chain.tip.hash, (cb1, cb2), DEFAULT_BITS, timestamp=1)
    Miner.mine(blk.header)
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


@print_result
def test_reject_empty_block(chain):
    blk = Block.build(chain.tip.hash, (), DEFAULT_BITS, timestamp=1)
    Miner.mine(blk.header)
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


# rejection: invalid transactions

@print_result
def test_reject_double_spend_across_blocks(chain, miner, bob):
    cb_po = chain.utxo.list_utxos()[0][0]
    tx1 = make_payment(cb_po, miner, bob.public_bytes, 10_000)
    blk1 = chain.mine_block([tx1], miner.public_bytes)
    assert chain.submit_block(blk1)

    # Attempt to spend the same genesis coin a second time
    tx2 = make_payment(cb_po, miner, bob.public_bytes, 20_000)
    blk2 = chain.mine_block([tx2], miner.public_bytes)
    with pytest.raises(ValidationError):
        chain.submit_block(blk2)
    assert chain.height == 1


@print_result
def test_reject_unknown_input(chain, miner, bob):
    # Reference an outpoint that doesn't exist
    bogus = PrevOutput(txid="aa" * 32, index=0)
    tx = Transaction(
        inputs=(TxInput(prev_output=bogus,
                        public_key=miner.public_bytes,
                        signature=miner.sign(b"\x00")),),
        outputs=(TxOutput(value=1,
                          script=Coinbase.build(1, 1, bob.public_bytes)
                                 .outputs[0].script),),
    )
    blk = chain.mine_block([tx], miner.public_bytes)
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


@print_result
def test_reject_bad_signature(chain, miner, bob):
    cb_po = chain.utxo.list_utxos()[0][0]
    # Build a payment, then tamper with the signature
    tx = make_payment(cb_po, miner, bob.public_bytes, 10_000)
    bad_sig = bytes([tx.inputs[0].signature[0] ^ 0xFF]) + tx.inputs[0].signature[1:]
    bad_input = TxInput(prev_output=tx.inputs[0].prev_output,
                        public_key=tx.inputs[0].public_key,
                        signature=bad_sig)
    bad_tx = tx.with_inputs((bad_input,))
    blk = chain.mine_block([bad_tx], miner.public_bytes)
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


@print_result
def test_reject_unknown_parent(chain, miner):
    blk = Block.build("ab" * 32,
                      (Coinbase.build(1, DEFAULT_REWARD, miner.public_bytes),),
                      DEFAULT_BITS, timestamp=1)
    Miner.mine(blk.header)
    with pytest.raises(ValidationError):
        chain.submit_block(blk)
    assert chain.height == 0


# acceptance: shorter higher-work beats longer lower-work

@print_result
def test_longer_low_work_loses_to_shorter_high_work(miner):
    easy_bits = 0x207FFFFF
    hard_bits = 0x1E7FFFFF

    a = _chain(miner, bits=easy_bits)
    a1 = a.mine_block([], miner.public_bytes); a.submit_block(a1)
    a2 = a.mine_block([], miner.public_bytes); a.submit_block(a2)

    b = _forced_chain(miner, bits=hard_bits)
    b1 = b.mine_block([], miner.public_bytes); b.submit_block(b1)

    # Sanity: A has 2 blocks, B has 1, but B has more work.
    work_a = a.total_work()
    work_b = b.total_work()
    assert a.height == 2 and b.height == 1
    assert work_b > work_a

    node = _chain(miner, bits=easy_bits)
    node.submit_block(a1)
    node.submit_block(a2)
    assert node.active_tip == a2.hash

    # Submit B's hard block — node must reorg
    assert node.submit_block(b1) is True
    assert node.active_tip == b1.hash
    assert node.height == 1
    assert node.total_work() == work_b


# acceptance: reorg flips status

@print_result
def test_reorg_flips_status(miner):
    easy = 0x207FFFFF
    hard = 0x1E7FFFFF

    a = _chain(miner, bits=easy)
    a1 = a.mine_block([], miner.public_bytes); a.submit_block(a1)
    a2 = a.mine_block([], miner.public_bytes); a.submit_block(a2)

    b = _forced_chain(miner, bits=hard)
    b1 = b.mine_block([], miner.public_bytes); b.submit_block(b1)

    node = _chain(miner, bits=easy)
    node.submit_block(a1); node.submit_block(a2)
    node.submit_block(b1)

    stale = {blk.hash for blk in node.stale_blocks()}
    assert a1.hash in stale
    assert a2.hash in stale
    assert b1.hash not in stale


# acceptance: reorg produces correct UTXO

@print_result
def test_reorg_preserves_correct_utxo(miner, bob):
    easy = 0x207FFFFF
    hard = 0x1E7FFFFF

    a = _chain(miner, bits=easy)
    a_genesis_po = a.utxo.list_utxos()[0][0]
    bob_payment = make_payment(a_genesis_po, miner, bob.public_bytes, 10_000)
    a1 = a.mine_block([bob_payment], miner.public_bytes); a.submit_block(a1)
    a2 = a.mine_block([], miner.public_bytes); a.submit_block(a2)

    # Sanity on branch A's state
    a_bob_coins = [u for _, u in a.utxo.list_utxos() if u.value == 10_000]
    assert len(a_bob_coins) == 1

    b = _forced_chain(miner, bits=hard)
    b1 = b.mine_block([], miner.public_bytes); b.submit_block(b1)

    node = _chain(miner, bits=easy)
    node.submit_block(a1); node.submit_block(a2)
    assert [u for _, u in node.utxo.list_utxos() if u.value == 10_000]

    # Reorg to B
    assert node.submit_block(b1) is True
    assert node.active_tip == b1.hash

    post = [u for _, u in node.utxo.list_utxos() if u.value == 10_000]
    assert post == []

    # The genesis coinbase coin is unspent again, because branch B never
    # spent it.
    genesis_live = [po for po, _ in node.utxo.list_utxos()
                    if po.txid == a_genesis_po.txid
                    and po.index == a_genesis_po.index]
    assert len(genesis_live) == 1


@print_result
def test_reorg_utxo_matches_winning_branch(miner):
    """
    The UTXO after a reorg must be byte-identical to what the winner
    branch computes on its own.
    """
    easy = 0x207FFFFF
    hard = 0x1E7FFFFF

    a = _chain(miner, bits=easy)
    a1 = a.mine_block([], miner.public_bytes); a.submit_block(a1)

    b = _forced_chain(miner, bits=hard)
    b1 = b.mine_block([], miner.public_bytes); b.submit_block(b1)
    b2 = b.mine_block([], miner.public_bytes); b.submit_block(b2)

    node = _chain(miner, bits=easy)
    node.submit_block(a1)
    node.submit_block(b1)
    node.submit_block(b2)

    assert node.active_tip == b2.hash
    # Compare UTXO snapshots (sorted form, since dicts are unordered)
    node_snap = sorted((po.txid, po.index, out.value, out.script)
                       for po, out in node.utxo.list_utxos())
    b_snap = sorted((po.txid, po.index, out.value, out.script)
                    for po, out in b.utxo.list_utxos())
    assert node_snap == b_snap


# acceptance: failed blocks leave active chain untouched 

@print_result
def test_failed_submit_leaves_chain_unchanged(chain, miner):
    # Advance to height 1 legitimately
    good = chain.mine_block([], miner.public_bytes)
    assert chain.submit_block(good)

    snapshot_tip = chain.active_tip
    snapshot_height = chain.height
    snapshot_work = chain.total_work()
    snapshot_utxo = sorted((po.txid, po.index, out.value, out.script)
                           for po, out in chain.utxo.list_utxos())

    # Now try 3 different invalid blocks — each must reject cleanly.
    # All three failure modes below are deterministic.

    # Wrong Merkle root
    bad_merkle = chain.mine_block([], miner.public_bytes)
    bad_merkle.header.merkle_root = "ff" * 32
    Miner.mine(bad_merkle.header)
    with pytest.raises(ValidationError):
        chain.submit_block(bad_merkle)

    # Excess coinbase value
    tip = chain.tip
    bad_cb = Coinbase.build(2, DEFAULT_REWARD + 1, miner.public_bytes,
                            extra=b"boom")
    bad_block = Block.build(tip.hash, (bad_cb,), DEFAULT_BITS, timestamp=1)
    Miner.mine(bad_block.header)
    with pytest.raises(ValidationError):
        chain.submit_block(bad_block)

    # First tx is not a coinbase
    a_live_coin = chain.utxo.list_utxos()[0][0]
    bad_first = Block.build(
        tip.hash,
        (make_payment(a_live_coin, miner, miner.public_bytes, 1_000),),
        DEFAULT_BITS, timestamp=1,
    )
    Miner.mine(bad_first.header)
    with pytest.raises(ValidationError):
        chain.submit_block(bad_first)

    # Chain state must be identical to before the three failed submissions
    assert chain.active_tip == snapshot_tip
    assert chain.height == snapshot_height
    assert chain.total_work() == snapshot_work
    assert sorted((po.txid, po.index, out.value, out.script)
                  for po, out in chain.utxo.list_utxos()) == snapshot_utxo


# queries

@print_result
def test_tip_property(chain, miner):
    blk = chain.mine_block([], miner.public_bytes)
    chain.submit_block(blk)
    assert chain.tip is not None
    assert chain.tip.hash == blk.hash


@print_result
def test_stale_blocks_empty_on_linear_chain(chain, miner):
    for _ in range(2):
        chain.submit_block(chain.mine_block([], miner.public_bytes))
    assert chain.stale_blocks() == []


@print_result
def test_total_work_accumulates(chain, miner):
    w0 = chain.total_work()
    blk = chain.mine_block([], miner.public_bytes)
    chain.submit_block(blk)
    w1 = chain.total_work()
    assert w1 > w0
    assert w1 == w0 + TargetUtil.work_of_target(blk.header.bits)