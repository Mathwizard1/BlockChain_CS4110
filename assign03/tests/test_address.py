from __future__ import annotations

import functools
import hashlib

import base58
import pytest

from wallet.address import Address
from wallet.keys import KeyPair
from wallet.util import ripemd160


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


@print_result
def test_address_is_deterministic():
    kp = KeyPair(None)
    a1 = Address.from_public_key(kp.public_bytes_uncompressed)
    a2 = Address.from_public_key(kp.public_bytes_uncompressed)
    assert a1 == a2


@print_result
def test_address_roundtrip_validate():
    kp = KeyPair(None)
    addr = Address.from_public_key(kp.public_bytes_uncompressed)
    assert Address.validate(addr) is True


@print_result
def test_different_keys_different_addresses():
    a = Address.from_public_key(KeyPair(None).public_bytes_uncompressed)
    b = Address.from_public_key(KeyPair(None).public_bytes_uncompressed)
    assert a != b


@print_result
def test_bad_checksum_raises():
    kp = KeyPair(None)
    addr = Address.from_public_key(kp.public_bytes_uncompressed)
    tampered = addr[:-1] + ("1" if addr[-1] != "1" else "2")
    with pytest.raises(ValueError):
        Address.validate(tampered)


@print_result
def test_malformed_alphabet_raises():
    with pytest.raises(ValueError):
        Address.validate("0OIl")


@print_result
def test_too_short_raises():
    with pytest.raises(ValueError):
        Address.validate("abc")


@print_result
def test_wrong_version_byte_rejected():
    kp = KeyPair(None)
    sha = hashlib.sha256(kp.public_bytes_uncompressed).digest()
    payload = b"\x00" + ripemd160(sha)
    wrong = base58.b58encode_check(payload).decode("ascii")
    with pytest.raises(ValueError):
        Address.validate(wrong)