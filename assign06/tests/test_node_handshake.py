from __future__ import annotations

import asyncio

import pytest

from conftest import connect_pair, make_node, print_result, wait_until
from blockchain.protocol import (
    ErrorMessage,
    Ping,
    Verack,
    Version,
)
from blockchain.transport import (
    InMemoryTransport,
    StreamDecoder,
    encode_frame,
)


@print_result
def test_two_nodes_complete_handshake(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            assert "n1" in a.peers
            assert "n0" in b.peers
            assert a.peers["n1"].handshake_done
            assert b.peers["n0"].handshake_done
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_handshake_rejects_wrong_protocol_version(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            ta, tb = InMemoryTransport.pair()
            asyncio.ensure_future(b.connect_via_transport(tb))
            await ta.send(encode_frame(Version(
                protocol_version=99, node_id="bad", listen_port=0,
                best_height=0, best_hash="00" * 32, best_work=0,
                nonce=1, user_agent="bad",
            )))
            decoder = StreamDecoder()
            got_verack = False
            got_error = False
            try:
                while not got_verack and not got_error:
                    chunk = await asyncio.wait_for(ta.recv(), timeout=1.0)
                    for msg in decoder.feed(chunk):
                        if isinstance(msg, Verack) and not msg.accepted:
                            got_verack = True
                        elif isinstance(msg, ErrorMessage):
                            got_error = True
            except (asyncio.TimeoutError, Exception):
                pass
            assert got_verack or got_error
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_handshake_rejects_self_connection(alice):
    async def go():
        a = make_node("n0", alice.public_bytes)
        try:
            await a.start()
            ta, tb = InMemoryTransport.pair()
            asyncio.ensure_future(a.connect_via_transport(ta))
            decoder = StreamDecoder()
            own = None
            while own is None:
                chunk = await asyncio.wait_for(tb.recv(), timeout=1.0)
                for msg in decoder.feed(chunk):
                    if isinstance(msg, Version):
                        own = msg
                        break
            await tb.send(encode_frame(Version(
                protocol_version=own.protocol_version,
                node_id="n0-echo",
                listen_port=0,
                best_height=0, best_hash="00" * 32, best_work=0,
                nonce=own.nonce,
                user_agent="echo",
            )))
            await asyncio.sleep(0.2)
            assert "n0-echo" not in a.peers
        finally:
            await a.stop()
    asyncio.run(go())


@print_result
def test_peer_id_populated_after_handshake(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            assert a.peers["n1"].peer_id == "n1"
            assert b.peers["n0"].peer_id == "n0"
            assert a.peers["n1"].version is not None
            assert a.peers["n1"].version.node_id == "n1"
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())

@print_result
def test_peer_disconnects_on_loop_exit(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            ta, tb = await connect_pair(a, b)
            assert "n1" in a.peers
            await ta.close()
            await wait_until(lambda: "n1" not in a.peers, timeout=2.0)
            assert "n1" not in a.peers
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_duplicate_version_after_handshake_is_protocol_violation(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            peer = a.peers["n1"]
            before = peer.score.value
            await b.peers["n0"].transport.send(encode_frame(Version(
                protocol_version=1, node_id="dup", listen_port=0,
                best_height=0, best_hash="00" * 32, best_work=0,
                nonce=999, user_agent="dup",
            )))
            await wait_until(lambda: peer.score.value < before, timeout=2.0)
            assert peer.score.value < before
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())