from __future__ import annotations

import functools
from pathlib import Path

import pytest

from wallet.keys import KeyPair, PRIVATE_FILE, PUBLIC_FILE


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
def test_generate_yields_32_byte_private_key():
    kp = KeyPair(None)
    assert len(kp.private_bytes) == 32


@print_result
def test_generate_yields_65_byte_uncompressed_pubkey():
    kp = KeyPair(None)
    assert len(kp.public_bytes_uncompressed) == 65
    assert kp.public_bytes_uncompressed[:1] == b"\x04"


@print_result
def test_two_generations_differ():
    a = KeyPair(None).private_bytes
    b = KeyPair(None).private_bytes
    assert a != b


@print_result
def test_save_and_reload_roundtrip(chain):
    kp = KeyPair(None)
    folder = chain / "keys"
    folder.mkdir()
    (folder / PRIVATE_FILE).write_bytes(kp.private_bytes)
    (folder / PUBLIC_FILE).write_text(kp.public_bytes_uncompressed.hex(), encoding="utf-8")

    reloaded = KeyPair(folder)
    assert reloaded.private_bytes == kp.private_bytes
    assert reloaded.public_bytes_uncompressed == kp.public_bytes_uncompressed


@print_result
def test_load_missing_private_file_raises(chain):
    folder = chain / "empty"
    folder.mkdir()
    with pytest.raises(FileNotFoundError):
        KeyPair(folder)


@print_result
def test_load_corrupt_private_file_raises(chain):
    folder = chain / "bad"
    folder.mkdir()
    (folder / PRIVATE_FILE).write_bytes(b"\x00" * 5)  # wrong length
    with pytest.raises(Exception):
        KeyPair(folder)


@print_result
def test_private_key_is_not_all_zeros():
    kp = KeyPair(None)
    assert any(b != 0 for b in kp.private_bytes)