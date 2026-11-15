from __future__ import annotations

from ecdsa import SECP256k1

from utxo_ledger import KeyPair
from conftest import print_result


@print_result
def test_sign_verify_roundtrip():
    kp = KeyPair()
    msg = b"hello"
    sig = kp.sign(msg)
    assert KeyPair.verify(kp.public_bytes, msg, sig)


@print_result
def test_sign_is_deterministic():
    kp = KeyPair()
    assert kp.sign(b"hello") == kp.sign(b"hello")


@print_result
def test_verify_rejects_wrong_message():
    kp = KeyPair()
    sig = kp.sign(b"hello")
    assert not KeyPair.verify(kp.public_bytes, b"goodbye", sig)


@print_result
def test_verify_rejects_wrong_key():
    a, b = KeyPair(), KeyPair()
    sig = a.sign(b"hello")
    assert not KeyPair.verify(b.public_bytes, b"hello", sig)


@print_result
def test_verify_rejects_high_s_malleated():
    """A malleated (n - s) signature must be rejected — non-canonical."""
    kp = KeyPair()
    sig = kp.sign(b"hello")
    n = SECP256k1.order
    s = int.from_bytes(sig[32:], "big")
    malleated = sig[:32] + (n - s).to_bytes(32, "big")
    assert not KeyPair.verify(kp.public_bytes, b"hello", malleated)


@print_result
def test_verify_rejects_wrong_length_sig():
    kp = KeyPair()
    assert not KeyPair.verify(kp.public_bytes, b"hello", b"\x00" * 63)
    assert not KeyPair.verify(kp.public_bytes, b"hello", b"\x00" * 65)


@print_result
def test_public_bytes_is_canonical_uncompressed():
    kp = KeyPair()
    assert kp.public_bytes[0:1] == b"\x04"
    assert len(kp.public_bytes) == 65


@print_result
def test_from_saved_private_key(tmp_path):
    """Round-trip"""
    kp = KeyPair()
    (tmp_path / "privatekey.bin").write_bytes(kp.private_bytes)
    kp2 = KeyPair(folder=tmp_path)
    assert kp2.public_bytes == kp.public_bytes