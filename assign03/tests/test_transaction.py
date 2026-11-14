from __future__ import annotations

import functools

import pytest

from wallet.transaction import Transaction


def print_result(func):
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


def _sample(**overrides) -> Transaction:
    base = dict(
        version=1,
        network_id="course-testnet",
        sender="1cSenderAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        recipient="1cRecipBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
        amount_units=1250000,
        nonce=7,
        memo_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    )
    base.update(overrides)
    return Transaction(**base)


@print_result
def test_signing_payload_is_deterministic():
    assert _sample().signing_payload() == _sample().signing_payload()


@print_result
def test_signing_payload_key_order_independent():
    fields = {
        "version": 1,
        "network_id": "course-testnet",
        "sender": "1cA",
        "recipient": "1cB",
        "amount_units": 1,
        "nonce": 0,
        "memo_hash": "00",
    }
    reordered = dict(reversed(list(fields.items())))
    assert (
        Transaction(**fields).signing_payload()
        == Transaction(**reordered).signing_payload()
    )


@print_result
def test_signing_payload_changes_with_amount():
    assert _sample().signing_payload() != _sample(amount_units=1).signing_payload()


@print_result
def test_signing_payload_changes_with_network():
    assert _sample().signing_payload() != _sample(network_id="mainnet").signing_payload()


@print_result
def test_signing_payload_changes_with_nonce():
    assert _sample().signing_payload() != _sample(nonce=8).signing_payload()


@print_result
def test_signing_payload_changes_with_memo_hash():
    assert _sample().signing_payload() != _sample(memo_hash="aa").signing_payload()


@print_result
def test_from_dict_roundtrip():
    tx = _sample()
    assert Transaction.from_dict(dict(
        version=tx.version, network_id=tx.network_id, sender=tx.sender,
        recipient=tx.recipient, amount_units=tx.amount_units,
        nonce=tx.nonce, memo_hash=tx.memo_hash,
    )) == tx


@print_result
def test_transaction_is_frozen():
    with pytest.raises(Exception):
        _sample().amount_units = 0  # type: ignore[misc]