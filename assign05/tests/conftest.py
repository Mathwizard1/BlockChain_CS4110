from __future__ import annotations

import functools

import pytest

from utxo_ledger import KeyPair, P2PKH, PrevOutput, TxInput, TxOutput, Transaction

from chainstate import ChainState, DEFAULT_BITS, DEFAULT_REWARD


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


# key fixtures

@pytest.fixture
def alice() -> KeyPair:
    return KeyPair()


@pytest.fixture
def bob() -> KeyPair:
    return KeyPair()


@pytest.fixture
def miner() -> KeyPair:
    return KeyPair()


@pytest.fixture
def alice_lock(alice) -> P2PKH:
    return P2PKH.for_key(alice.public_bytes)


@pytest.fixture
def bob_lock(bob) -> P2PKH:
    return P2PKH.for_key(bob.public_bytes)


# chain fixtures

@pytest.fixture
def chain(miner) -> ChainState:
    """Fresh chain with a real miner pubkey controlling genesis."""
    return ChainState(
        bits=DEFAULT_BITS,
        reward=DEFAULT_REWARD,
        genesis_pubkey=miner.public_bytes,
    )


# transaction helpers

def sign_tx(tx: Transaction, *signers: KeyPair) -> Transaction:
    """
    Attach signatures/public keys to `tx.inputs` in order.
    """
    signed_inputs = []
    for i, (inp, key) in enumerate(zip(tx.inputs, signers)):
        sig = key.sign(tx.sighash_for_input(i))
        signed_inputs.append(TxInput(
            prev_output=inp.prev_output,
            public_key=key.public_bytes,
            signature=sig,
        ))
    return tx.with_inputs(tuple(signed_inputs))


def make_payment(prev_output: PrevOutput, sender_key: KeyPair,
                 recipient_pub: bytes, value: int) -> Transaction:
    """Build a transaction paying `value` to `recipient_pub`."""
    unsigned = Transaction(
        inputs=(TxInput(prev_output=prev_output,
                        public_key=sender_key.public_bytes,
                        signature=b""),),
        outputs=(TxOutput(value=value,
                          script=P2PKH.for_key(recipient_pub).to_script()),),
    )
    return sign_tx(unsigned, sender_key)