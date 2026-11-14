from __future__ import annotations

import functools

import pytest

from wallet.util import (
    NETWORK_ID,
    VERSION_BYTE,
    atomic_write_bytes,
    parse_json,
    ripemd160,
    sha256_hex,
)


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
def test_ripemd160_known_vector():
    assert ripemd160(b"abc").hex() == "8eb208f7e05d987a9b044a8e98c6b087f15a0bfc"


@print_result
def test_sha256_hex_empty():
    assert sha256_hex(b"") == (
        "e3b0c44298fc1c149afbf4c8996fb924"
        "27ae41e4649b934ca495991b7852b855"
    )


@print_result
def test_atomic_write_bytes(tmp_path):
    p = tmp_path / "f.bin"
    atomic_write_bytes(p, b"\x00\x01")
    assert p.read_bytes() == b"\x00\x01"
    assert not (tmp_path / "f.bin.tmp").exists()


@print_result
def test_constants_are_defined():
    assert NETWORK_ID == "course-testnet"
    assert VERSION_BYTE == b"\x1c"