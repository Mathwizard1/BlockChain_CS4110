from __future__ import annotations

import pytest

from chainstate import Block
from utxo_ledger import P2PKH, PrevOutput, Transaction, TxInput, TxOutput

from conftest import print_result
from blockchain.protocol import (
    BlockMessage,
    ErrorMessage,
    GetData,
    GetPeers,
    Inv,
    InvItem,
    MESSAGE_CLASSES,
    Peers,
    Ping,
    Pong,
    TxMessage,
    Verack,
    Version,
    block_from_dict,
    block_header_from_dict,
    decode_message,
    tx_wire_size,
)
from blockchain.util import ProtocolError


# ---- helpers ----

def _make_version(**overrides) -> Version:
    fields = dict(
        protocol_version=1,
        node_id="n0",
        listen_port=0,
        best_height=0,
        best_hash="00" * 32,
        best_work=0,
        nonce=12345,
        user_agent="ua",
    )
    fields.update(overrides)
    return Version(**fields)


def _make_tx(alice, value: int = 100) -> Transaction:
    """A signed tx with a synthetic (nonexistent) input.

    Not valid against any ledger, but round-trips cleanly through
    to_dict() / Transaction.from_dict(). Validation is tested in
    test_mempool.py where a real UTXOLedger is available.
    """
    script = P2PKH.for_key(alice.public_bytes).to_script()
    unsigned = Transaction(
        inputs=(TxInput(
            prev_output=PrevOutput("aa" * 32, 0),
            public_key=alice.public_bytes,
            signature=b"",
        ),),
        outputs=(TxOutput(value=value, script=script),),
    )
    sig = alice.sign(unsigned.sighash_for_input(0))
    return unsigned.with_inputs((TxInput(
        prev_output=unsigned.inputs[0].prev_output,
        public_key=alice.public_bytes,
        signature=sig,
    ),))


# ---- InvItem ----

@print_result
def test_invitem_rejects_bad_kind():
    with pytest.raises(ProtocolError) as exc:
        InvItem("nope", "aa" * 32)
    assert exc.value.code == "BAD_INV_KIND"


@print_result
def test_invitem_rejects_bad_id_length():
    with pytest.raises(ProtocolError) as exc:
        InvItem("tx", "aa")
    assert exc.value.code == "BAD_INV_ID"


@print_result
def test_invitem_rejects_non_hex_id():
    with pytest.raises(ProtocolError) as exc:
        InvItem("tx", "zz" * 32)
    assert exc.value.code == "BAD_INV_ID"


@print_result
def test_invitem_roundtrip():
    item = InvItem("block", "ab" * 32)
    assert InvItem.from_dict(item.to_dict()) == item


@print_result
def test_invitem_from_dict_rejects_non_dict():
    with pytest.raises(ProtocolError):
        InvItem.from_dict("nope")


# ---- Version ----

@print_result
def test_version_roundtrip():
    v = _make_version()
    assert Version.from_dict(v.to_dict()) == v


@print_result
def test_version_from_dict_missing_field():
    d = _make_version().to_dict()
    del d["node_id"]
    with pytest.raises(ProtocolError) as exc:
        Version.from_dict(d)
    assert exc.value.code == "BAD_VERSION"


@print_result
def test_version_from_dict_non_dict():
    with pytest.raises(ProtocolError):
        Version.from_dict([])


# ---- Verack / Ping / Pong ----

@print_result
def test_verack_roundtrip():
    v = Verack(node_id="n1", accepted=True, reason="")
    assert Verack.from_dict(v.to_dict()) == v


@print_result
def test_verack_rejected_carries_reason():
    v = Verack(node_id="n1", accepted=False, reason="bad version")
    d = v.to_dict()
    assert d["accepted"] is False
    assert d["reason"] == "bad version"


@print_result
def test_ping_pong_roundtrip():
    p = Ping(nonce=99)
    assert Ping.from_dict(p.to_dict()) == p
    q = Pong(nonce=99)
    assert Pong.from_dict(q.to_dict()) == q


@print_result
def test_ping_rejects_missing_nonce():
    with pytest.raises(ProtocolError):
        Ping.from_dict({"msg_type": "ping"})


# ---- GetPeers / Peers ----

@print_result
def test_getpeers_roundtrip():
    g = GetPeers()
    assert GetPeers.from_dict(g.to_dict()) == g


@print_result
def test_peers_roundtrip():
    p = Peers(addrs=(("127.0.0.1", 9000), ("127.0.0.1", 9001)))
    assert Peers.from_dict(p.to_dict()) == p


@print_result
def test_peers_rejects_bad_port():
    with pytest.raises(ProtocolError):
        Peers(addrs=(("127.0.0.1", 0),))


@print_result
def test_peers_rejects_empty_host():
    with pytest.raises(ProtocolError):
        Peers(addrs=(("", 9000),))


# ---- Inv / GetData ----

@print_result
def test_inv_roundtrip():
    inv = Inv(items=(InvItem("tx", "aa" * 32), InvItem("block", "bb" * 32)))
    assert Inv.from_dict(inv.to_dict()) == inv


@print_result
def test_getdata_roundtrip():
    gd = GetData(items=(InvItem("tx", "cc" * 32),))
    assert GetData.from_dict(gd.to_dict()) == gd


@print_result
def test_inv_rejects_non_list_items():
    with pytest.raises(ProtocolError):
        Inv.from_dict({"msg_type": "inv", "items": "nope"})


# ---- TxMessage / BlockMessage ----

@print_result
def test_txmessage_roundtrip(alice):
    tx = _make_tx(alice)
    msg = TxMessage(txid=tx.txid(), tx=tx.to_dict())
    assert TxMessage.from_dict(msg.to_dict()) == msg


@print_result
def test_txmessage_rejects_bad_txid():
    with pytest.raises(ProtocolError) as exc:
        TxMessage(txid="nope", tx={})
    assert exc.value.code == "BAD_TXID"


@print_result
def test_txmessage_rejects_non_dict_tx():
    with pytest.raises(ProtocolError):
        TxMessage(txid="aa" * 32, tx="not a dict")


@print_result
def test_blockmessage_roundtrip_via_real_block(alice):
    tx = _make_tx(alice)
    block = Block.build("00" * 32, (tx,), bits=0x207FFFFF, timestamp=1)
    msg = BlockMessage(block=block.to_dict())
    decoded = BlockMessage.from_dict(msg.to_dict())
    assert decoded.block == block.to_dict()


@print_result
def test_blockmessage_rejects_non_dict():
    with pytest.raises(ProtocolError):
        BlockMessage(block="nope")


# ---- ErrorMessage ----

@print_result
def test_errormessage_roundtrip():
    e = ErrorMessage(code="BAD", detail="why", fatal=True)
    assert ErrorMessage.from_dict(e.to_dict()) == e


# ---- decode_message ----

@print_result
def test_decode_message_dispatches_by_msg_type():
    v = _make_version()
    decoded = decode_message(v.to_dict())
    assert isinstance(decoded, Version)
    assert decoded == v


@print_result
def test_decode_message_rejects_unknown_type():
    with pytest.raises(ProtocolError) as exc:
        decode_message({"msg_type": "nope"})
    assert exc.value.code == "UNKNOWN_MSG_TYPE"


@print_result
def test_decode_message_rejects_missing_msg_type():
    with pytest.raises(ProtocolError) as exc:
        decode_message({"something": 1})
    assert exc.value.code == "BAD_MSG_TYPE"


@print_result
def test_decode_message_rejects_non_dict():
    with pytest.raises(ProtocolError):
        decode_message("nope")


@print_result
def test_all_message_classes_are_registered():
    for cls in (Version, Verack, Ping, Pong, GetPeers, Peers,
                Inv, GetData, TxMessage, BlockMessage, ErrorMessage):
        assert cls.msg_type in MESSAGE_CLASSES
        assert MESSAGE_CLASSES[cls.msg_type] is cls


# ---- block_header_from_dict / block_from_dict ----

@print_result
def test_block_header_from_dict_matches_constructed(alice):
    block = Block.build("11" * 32, (_make_tx(alice),), bits=0x207FFFFF, timestamp=1)
    header_d = {
        "version": block.header.version,
        "prev_hash": block.header.prev_hash,
        "merkle_root": block.header.merkle_root,
        "timestamp": block.header.timestamp,
        "bits": block.header.bits,
        "nonce": block.header.nonce,
    }
    rebuilt = block_header_from_dict(header_d)
    assert rebuilt.serialize() == block.header.serialize()


@print_result
def test_block_from_dict_matches_serialized(alice):
    tx = _make_tx(alice)
    block = Block.build("11" * 32, (tx,), bits=0x207FFFFF, timestamp=1)
    rebuilt = block_from_dict(block.to_dict())
    assert rebuilt.to_dict() == block.to_dict()


@print_result
def test_block_from_dict_rejects_non_dict():
    with pytest.raises(ProtocolError):
        block_from_dict("nope")


@print_result
def test_block_header_from_dict_rejects_missing_field():
    with pytest.raises(ProtocolError) as exc:
        block_header_from_dict({"version": 1})
    assert exc.value.code == "BAD_HEADER"


# ---- tx_wire_size ----

@print_result
def test_tx_wire_size_is_deterministic(alice):
    tx = _make_tx(alice)
    assert tx_wire_size(tx) == tx_wire_size(tx)


@print_result
def test_tx_wire_size_grows_with_outputs(alice):
    script = P2PKH.for_key(alice.public_bytes).to_script()
    base = _make_tx(alice)
    tx2 = Transaction(
        inputs=base.inputs,
        outputs=base.outputs + (TxOutput(value=2, script=script),),
    )
    assert tx_wire_size(tx2) > tx_wire_size(base)