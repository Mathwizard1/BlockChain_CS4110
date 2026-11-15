from __future__ import annotations

from utxo_ledger import KeyPair, P2PKH
from utxo_ledger.util import hash160
from conftest import print_result


@print_result
def test_for_key_matches_hash160():
    kp = KeyPair()
    lock = P2PKH.for_key(kp.public_bytes)
    assert lock.key_hash == hash160(kp.public_bytes)


@print_result
def test_script_roundtrip():
    kp = KeyPair()
    lock = P2PKH.for_key(kp.public_bytes)
    parsed = P2PKH.from_script(lock.to_script())
    assert parsed == lock


@print_result
def test_script_has_canonical_shape():
    kp = KeyPair()
    script = P2PKH.for_key(kp.public_bytes).to_script()
    assert len(script) == 25
    assert script[:3] == b"\x76\xa9\x14"   # OP_DUP OP_HASH160 PUSH20
    assert script[23:] == b"\x88\xac"      # OP_EQUALVERIFY OP_CHECKSIG


@print_result
def test_from_script_rejects_wrong_length():
    assert P2PKH.from_script(b"\x00" * 24) is None
    assert P2PKH.from_script(b"\x00" * 26) is None


@print_result
def test_from_script_rejects_bad_prefix():
    kp = KeyPair()
    script = bytearray(P2PKH.for_key(kp.public_bytes).to_script())
    script[0] = 0x00
    assert P2PKH.from_script(bytes(script)) is None


@print_result
def test_from_script_rejects_bad_suffix():
    kp = KeyPair()
    script = bytearray(P2PKH.for_key(kp.public_bytes).to_script())
    script[-1] = 0x00
    assert P2PKH.from_script(bytes(script)) is None


@print_result
def test_matches_key_true_for_owner():
    kp = KeyPair()
    lock = P2PKH.for_key(kp.public_bytes)
    assert lock.matches_key(kp.public_bytes)


@print_result
def test_matches_key_false_for_other():
    a, b = KeyPair(), KeyPair()
    lock = P2PKH.for_key(a.public_bytes)
    assert not lock.matches_key(b.public_bytes)


@print_result
def test_different_keys_yield_different_locks():
    a, b = KeyPair(), KeyPair()
    assert P2PKH.for_key(a.public_bytes) != P2PKH.for_key(b.public_bytes)