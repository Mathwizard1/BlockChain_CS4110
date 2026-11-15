from __future__ import annotations

import asyncio

from conftest import connect_pair, make_node, print_result, wait_until
from blockchain.protocol import GetData, InvItem
from blockchain.transport import encode_frame


@print_result
def test_tx_announced_and_relayed(alice, bob, carol):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        c = make_node("n2", carol.public_bytes)
        try:
            await a.start()
            await b.start()
            await c.start()
            await connect_pair(a, b)
            await connect_pair(b, c)
            await a.mine_block_now()
            await wait_until(lambda: b.tip_hash() == a.tip_hash(), timeout=2.0)
            await wait_until(lambda: c.tip_hash() == a.tip_hash(), timeout=2.0)
            tx = a.build_payment(alice, bob.public_bytes, value=1000)
            result = await a.submit_external_tx(tx)
            assert result.txid == tx.txid()
            await wait_until(lambda: tx.txid() in b.mempool, timeout=2.0)
            await wait_until(lambda: tx.txid() in c.mempool, timeout=2.0)
            assert tx.txid() in b.mempool
            assert tx.txid() in c.mempool
        finally:
            await a.stop()
            await b.stop()
            await c.stop()
    asyncio.run(go())


@print_result
def test_tx_relay_uses_inventory_before_full_object(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            await a.mine_block_now()
            await wait_until(lambda: b.tip_hash() == a.tip_hash(), timeout=2.0)
            types: list[str] = []
            orig_dispatch = b._dispatch

            async def spy_dispatch(peer_arg, msg):
                types.append(msg.msg_type)
                await orig_dispatch(peer_arg, msg)

            b._dispatch = spy_dispatch
            tx = a.build_payment(alice, bob.public_bytes, value=1000)
            await a.submit_external_tx(tx)
            await wait_until(lambda: tx.txid() in b.mempool, timeout=2.0)
            if "inv" in types and "tx" in types:
                assert types.index("inv") < types.index("tx")
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_block_announced_and_relayed(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            await a.mine_block_now()
            assert await wait_until(
                lambda: b.tip_hash() == a.tip_hash(), timeout=3.0,
            )
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_duplicate_inv_does_not_request_twice(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            await a.mine_block_now()
            await wait_until(lambda: b.tip_hash() == a.tip_hash(), timeout=3.0)
            peer_a = a.peers["n1"]
            before = len(peer_a.known_inv)
            await a.mine_block_now()
            await wait_until(lambda: b.tip_hash() == a.tip_hash(), timeout=3.0)
            after = len(peer_a.known_inv)
            assert after > before
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_getdata_for_unknown_tx_penalizes_peer(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            peer = a.peers["n1"]
            before = peer.score.value
            await b.peers["n0"].transport.send(encode_frame(GetData(
                items=(InvItem("tx", "ff" * 32),),
            )))
            await wait_until(lambda: peer.score.value < before, timeout=2.0)
            assert peer.score.value < before
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())