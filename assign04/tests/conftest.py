from __future__ import annotations

import functools

import pytest

from utxo_ledger import KeyPair, P2PKH, PrevOutput, TxOutput, UTXOLedger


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