from __future__ import annotations

import asyncio
import functools

import pytest

from utxo_ledger import KeyPair, P2PKH, PrevOutput, TxOutput, UTXOLedger

from blockchain.blockchain import Node
from blockchain.transport import InMemoryTransport


FUNDING_TXID = "a" * 64


def print_result(func):
    """Decorator: print PASSED / FAILED around a test."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            result = func(*args, **kwargs)
            print(f"\n  -> {func.__name__} PASSED")
            return result
        except Exception as e:
            print(f"\n  -> {func.__name__} FAILED")
            raise e
    return wrapper


@pytest.fixture
def alice() -> KeyPair:
    return KeyPair()


@pytest.fixture
def bob() -> KeyPair:
    return KeyPair()


@pytest.fixture
def carol() -> KeyPair:
    return KeyPair()


@pytest.fixture
def alice_lock(alice) -> P2PKH:
    return P2PKH.for_key(alice.public_bytes)


@pytest.fixture
def bob_lock(bob) -> P2PKH:
    return P2PKH.for_key(bob.public_bytes)


@pytest.fixture
def funded_ledger(alice_lock) -> UTXOLedger:
    """Ledger seeded with alice's two coins: 40 and 70 (total 110)."""
    ledger = UTXOLedger()
    ledger.seed(PrevOutput(FUNDING_TXID, 0),
                TxOutput(40, alice_lock.to_script()))
    ledger.seed(PrevOutput(FUNDING_TXID, 1),
                TxOutput(70, alice_lock.to_script()))
    return ledger


# ---- Node helpers used by test_node_*.py ----


def make_node(node_id: str, pubkey: bytes, **kwargs) -> Node:
    """Synchronous Node constructor."""
    return Node(node_id, miner_pubkey=pubkey, **kwargs)


async def connect_pair(a: Node, b: Node, *,
                       latency_ms: float = 0.0) -> tuple[InMemoryTransport,
                                                          InMemoryTransport]:
    """Wire two Nodes together and wait for both handshakes to complete."""
    ta, tb = InMemoryTransport.pair()
    ta.latency_ms = latency_ms
    tb.latency_ms = latency_ms
    asyncio.ensure_future(a.connect_via_transport(ta))
    asyncio.ensure_future(b.connect_via_transport(tb))
    deadline = asyncio.get_running_loop().time() + 2.0
    while asyncio.get_running_loop().time() < deadline:
        if a.peers and b.peers:
            return ta, tb
        await asyncio.sleep(0.01)
    raise TimeoutError("handshake did not complete within 2s")


async def wait_until(predicate, *, timeout: float = 2.0,
                     interval: float = 0.01) -> bool:
    """Poll `predicate` until true or timeout."""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return False