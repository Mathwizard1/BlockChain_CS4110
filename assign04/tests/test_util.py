from __future__ import annotations

from utxo_ledger.util import (
    LedgerError, ValidationError, InsufficientFunds,
    atomic_write_bytes, double_sha256, hash160, parse_json, ripemd160,
    sha256,
)
from conftest import print_result


@print_result
def test_parse_json_sorts_keys_and_strips_whitespace():
    a = parse_json({"b": 2, "a": 1})
    b = parse_json({"a": 1, "b": 2})
    assert a == b == b'{"a":1,"b":2}'


@print_result
def test_parse_json_preserves_utf8_without_ascii_escape():
    assert parse_json({"k": "é"}) == b'{"k":"\xc3\xa9"}'


@print_result
def test_parse_json_handles_nested():
    a = parse_json({"z": {"y": 1, "x": 2}, "a": [3, 2, 1]})
    assert a == b'{"a":[3,2,1],"z":{"x":2,"y":1}}'


@print_result
def test_sha256_known_vector():
    assert sha256(b"abc").hex() == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


@print_result
def test_sha256_empty():
    assert sha256(b"").hex() == (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


@print_result
def test_double_sha256_differs_from_sha256():
    assert double_sha256(b"abc") != sha256(b"abc")


@print_result
def test_ripemd160_known_vector():
    assert ripemd160(b"abc").hex() == "8eb208f7e05d987a9b044a8e98c6b087f15a0bfc"


@print_result
def test_hash160_is_20_bytes():
    assert len(hash160(b"x" * 33)) == 20


@print_result
def test_atomic_write_creates_parent_and_removes_tmp(tmp_path):
    p = tmp_path / "sub" / "out.bin"
    atomic_write_bytes(p, b"\x00\x01")
    assert p.read_bytes() == b"\x00\x01"
    assert not (tmp_path / "sub" / "out.bin.tmp").exists()


@print_result
def test_validation_error_has_code():
    e = ValidationError("BAD_SIGNATURE", "input 0")
    assert e.code == "BAD_SIGNATURE"
    assert e.detail == "input 0"
    assert "BAD_SIGNATURE" in str(e)


@print_result
def test_ledger_error_has_code():
    e = LedgerError("ALREADY_SPENT", "a:0")
    assert e.code == "ALREADY_SPENT"
    assert "a:0" in str(e)


@print_result
def test_insufficient_funds_fields():
    e = InsufficientFunds(target=87, available=50, coin_count=2)
    assert e.target == 87
    assert e.available == 50
    assert e.coin_count == 2
    assert "need 87" in str(e)