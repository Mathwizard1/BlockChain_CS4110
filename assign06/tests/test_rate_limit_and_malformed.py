from __future__ import annotations

import asyncio
import json

from conftest import connect_pair, make_node, print_result, wait_until
from blockchain.protocol import Ping
from blockchain.transport import encode_frame
from blockchain.util import (
    LENGTH_PREFIX_BYTES,
    MAX_MESSAGE_SIZE,
    PEER_BURST,
)


@print_result
def test_rate_limit_drops_messages_and_penalizes(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            peer = a.peers["n1"]
            before = peer.score.value
            frame = encode_frame(Ping(nonce=1))
            for _ in range(PEER_BURST + 50):
                await b.peers["n0"].transport.send(frame)
            await wait_until(
                lambda: peer.score.value < before, timeout=3.0,
            )
            assert peer.score.value < before
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_malformed_json_closes_connection(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            bad_payload = b"{not valid json"
            frame = (
                len(bad_payload).to_bytes(LENGTH_PREFIX_BYTES, "big") + bad_payload
            )
            await b.peers["n0"].transport.send(frame)
            await wait_until(lambda: "n1" not in a.peers, timeout=2.0)
            assert "n1" not in a.peers
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_oversize_frame_closes_connection(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            oversize_header = (MAX_MESSAGE_SIZE + 1).to_bytes(
                LENGTH_PREFIX_BYTES, "big",
            )
            await b.peers["n0"].transport.send(oversize_header)
            await wait_until(lambda: "n1" not in a.peers, timeout=2.0)
            assert "n1" not in a.peers
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_banned_peer_is_disconnected(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            peer = a.peers["n1"]
            peer.score.penalize(-10000)
            await b.peers["n0"].transport.send(encode_frame(Ping(nonce=1)))
            await wait_until(lambda: "n1" not in a.peers, timeout=2.0)
            assert "n1" not in a.peers
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_duplicate_ping_does_not_break_connection(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            peer = a.peers["n1"]
            frame = encode_frame(Ping(nonce=42))
            for _ in range(10):
                await b.peers["n0"].transport.send(frame)
            await asyncio.sleep(0.2)
            assert "n1" in a.peers
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())


@print_result
def test_invalid_tx_bytes_penalize_peer(alice, bob):
    async def go():
        a = make_node("n0", alice.public_bytes)
        b = make_node("n1", bob.public_bytes)
        try:
            await a.start()
            await b.start()
            await connect_pair(a, b)
            peer = a.peers["n1"]
            before = peer.score.value
            bad_tx_msg = {
                "msg_type": "tx",
                "txid": "aa" * 32,
                "tx": {"inputs": "not-a-list", "outputs": []},
            }
            payload = json.dumps(bad_tx_msg).encode("utf-8")
            frame = len(payload).to_bytes(LENGTH_PREFIX_BYTES, "big") + payload
            await b.peers["n0"].transport.send(frame)
            await wait_until(lambda: peer.score.value < before, timeout=2.0)
            assert peer.score.value < before
        finally:
            await a.stop()
            await b.stop()
    asyncio.run(go())