from __future__ import annotations

import functools

import pytest
from ecdsa import SECP256k1

from wallet.transaction import Transaction
from wallet.util import sha256_hex
from wallet.wallet import Wallet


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


def _tx(sender_addr: str, recipient_addr: str = "1cRecip", nonce: int = 0) -> Transaction:
    return Transaction(
        version=1,
        network_id="course-testnet",
        sender=sender_addr,
        recipient=recipient_addr,
        amount_units=1000,
        nonce=nonce,
        memo_hash="00",
    )


@print_result
def test_wallet_create_and_reload_is_stable(chain):
    w = Wallet("alice").create()
    addr = w.address
    w2 = Wallet("alice")
    assert w2.exists
    assert w2.address == addr
    assert (chain / "data" / "alice" / "privatekey.bin").exists()
    assert (chain / "data" / "alice" / "publickey.txt").exists()
    assert (chain / "data" / "alice" / "walletdata.bin").exists()


@print_result
def test_wallet_create_twice_raises(chain):
    Wallet("alice").create()
    with pytest.raises(FileExistsError):
        Wallet("alice").create()


@print_result
def test_warning_file_present(chain):
    w = Wallet("alice").create()
    text = (w.folder / "privatekey.bin.WARNING").read_text()
    assert "TEST-ONLY" in text
    assert "course-testnet" in text


@print_result
def test_sign_verify_roundtrip(chain):
    w = Wallet("alice").create()
    tx = _tx(w.address)
    sig = w.sign_tx(tx)
    assert Wallet.verify_tx(tx, sig, w._keypair.public_bytes_uncompressed) is True


@print_result
def test_verify_wrong_signer_fails(chain):
    a = Wallet("alice").create()
    b = Wallet("bob").create()
    tx = _tx(a.address)
    sig = a.sign_tx(tx)
    assert Wallet.verify_tx(tx, sig, b._keypair.public_bytes_uncompressed) is False


@print_result
def test_verify_changed_amount_fails(chain):
    w = Wallet("alice").create()
    tx = _tx(w.address)
    sig = w.sign_tx(tx)
    tampered = Transaction(
        version=tx.version, network_id=tx.network_id,
        sender=tx.sender, recipient=tx.recipient,
        amount_units=tx.amount_units + 1,
        nonce=tx.nonce, memo_hash=tx.memo_hash,
    )
    assert Wallet.verify_tx(tampered, sig, w._keypair.public_bytes_uncompressed) is False


@print_result
def test_verify_changed_network_fails(chain):
    w = Wallet("alice").create()
    tx = _tx(w.address)
    sig = w.sign_tx(tx)
    tampered = Transaction(
        version=tx.version, network_id="mainnet",
        sender=tx.sender, recipient=tx.recipient,
        amount_units=tx.amount_units, nonce=tx.nonce, memo_hash=tx.memo_hash,
    )
    assert Wallet.verify_tx(tampered, sig, w._keypair.public_bytes_uncompressed) is False


@print_result
def test_verify_changed_nonce_fails(chain):
    w = Wallet("alice").create()
    tx = _tx(w.address, nonce=3)
    sig = w.sign_tx(tx)
    tampered = Transaction(
        version=tx.version, network_id=tx.network_id,
        sender=tx.sender, recipient=tx.recipient,
        amount_units=tx.amount_units, nonce=4, memo_hash=tx.memo_hash,
    )
    assert Wallet.verify_tx(tampered, sig, w._keypair.public_bytes_uncompressed) is False


@print_result
def test_verify_rejects_high_s_signature(chain):
    w = Wallet("alice").create()
    tx = _tx(w.address)
    sig = w.sign_tx(tx)
    n = SECP256k1.order
    s = int.from_bytes(sig[32:], "big")
    s_high = n - s
    assert s_high > n // 2
    tampered = sig[:32] + s_high.to_bytes(32, "big")
    assert Wallet.verify_tx(tx, tampered, w._keypair.public_bytes_uncompressed) is False


@print_result
def test_verify_rejects_wrong_length_signature(chain):
    w = Wallet("alice").create()
    tx = _tx(w.address)
    assert Wallet.verify_tx(tx, b"\x00" * 63, w._keypair.public_bytes_uncompressed) is False


@print_result
def test_verify_rejects_malformed_pubkey(chain):
    w = Wallet("alice").create()
    tx = _tx(w.address)
    sig = w.sign_tx(tx)
    assert Wallet.verify_tx(tx, sig, b"\x03" + b"\x00" * 64) is False


@print_result
def test_memo_hash_default_matches_sha256_empty(chain):
    w = Wallet("alice").create()
    assert w.make_memo_hash(None) == sha256_hex(b"")
    assert w.make_memo_hash("hi") == sha256_hex(b"hi")