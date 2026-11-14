import base64
import functools
import hashlib
import os
import random
import unicodedata

import pytest

from hashlab.hashlab import Hashlab
from hashlab.util import hamming_distance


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


_RAW_VECTORS = [
    b"",
    b"abc",
    b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
    b"Alice pays Bob 10",
]

KNOWN = {data: hashlib.sha256(data).hexdigest() for data in _RAW_VECTORS}


@print_result
def test_hash_matches_hashlib_hex():
    for data, expected_hex in KNOWN.items():
        assert Hashlab.hash(data)._encoded() == expected_hex


@print_result
def test_hash_matches_hashlib_int():
    for data, expected_hex in KNOWN.items():
        assert Hashlab.hash(data).digest == int(expected_hex, 16)


@print_result
def test_hash_matches_hashlib_base64():
    for data, expected_hex in KNOWN.items():
        expected_b64 = base64.b64encode(bytes.fromhex(expected_hex)).decode("ascii")
        assert Hashlab.hash(data, base=64)._encoded() == expected_b64


@print_result
def test_byte_length_is_input_length():
    assert Hashlab.hash(b"").byte_length == 0
    assert Hashlab.hash(b"abc").byte_length == 3
    assert Hashlab.hash(b"\x00" * 1000).byte_length == 1000


@print_result
def test_invalid_base_rejected():
    with pytest.raises(ValueError):
        Hashlab.Hashlab_Hash(byte_length=1, digest=0, base=32)


@print_result
def test_digest_too_large_rejected():
    with pytest.raises(ValueError):
        Hashlab.Hashlab_Hash(byte_length=1, digest=1 << 256, base=16)


@print_result
def test_hash_object_is_frozen():
    h = Hashlab.hash(b"abc")
    with pytest.raises(Exception):
        h.digest = 0 # type: ignore


@print_result
def test_file_matches_bytes_hash(tmp_path):
    p = tmp_path / "payload.bin"
    payload = os.urandom(10_000)
    p.write_bytes(payload)
    assert Hashlab.file(p).digest == Hashlab.hash(payload).digest
    assert Hashlab.file(p).byte_length == len(payload)


@print_result
def test_file_streams_in_chunks(tmp_path, monkeypatch):
    p = tmp_path / "big.bin"
    total = Hashlab.CHUNK_SIZE * 4 + 17
    p.write_bytes(b"x" * total)

    read_sizes = []
    real_open = open

    class SpyFile:
        def __init__(self, fh):
            self._fh = fh
        def __enter__(self):
            return self
        def __exit__(self, *a):
            self._fh.close()
        def read(self, n):
            chunk = self._fh.read(n)
            read_sizes.append(n)
            return chunk

    def fake_open(path, mode="r", *a, **kw):
        return SpyFile(real_open(path, mode, *a, **kw))

    monkeypatch.setattr("builtins.open", fake_open)
    Hashlab.file(p)
    assert all(n == Hashlab.CHUNK_SIZE for n in read_sizes)


@print_result
def test_flip_bit_roundtrip():
    data = b"\x00\x00"
    once = Hashlab._flip_bit(data, 0)
    assert once == b"\x01\x00"
    assert Hashlab._flip_bit(once, 0) == data


@print_result
def test_flip_bit_addresses_correct_bit():
    for bit in [0, 1, 7, 8, 15]:
        data = b"\x00\x00"
        flipped = Hashlab._flip_bit(data, bit)
        assert flipped[bit // 8] == 1 << (bit % 8)


@print_result
def test_flip_bit_bounds():
    with pytest.raises(ValueError):
        Hashlab._flip_bit(b"\x00", -1)
    with pytest.raises(ValueError):
        Hashlab._flip_bit(b"\x00", 8)


@print_result
def test_avalanche_differs_from_original():
    data = b"Alice pays Bob 10"
    flipped = Hashlab.avalanche(data, 7)
    original = Hashlab.hash(data)
    assert flipped.digest != original.digest
    assert 0 < hamming_distance(flipped.digest, original.digest) <= 256


@print_result
def test_trailing_newline_changes_hash():
    assert Hashlab.hash(b"line").digest != Hashlab.hash(b"line\n").digest


@print_result
def test_unicode_normalization_changes_hash():
    nfc = unicodedata.normalize("NFC", "é").encode()
    nfd = unicodedata.normalize("NFD", "é").encode()
    assert Hashlab.hash(nfc).digest != Hashlab.hash(nfd).digest


@print_result
def test_int_vs_string_changes_hash():
    assert Hashlab.hash(b"1").digest != Hashlab.hash(b'"1"').digest


@print_result
def test_random_inputs_match_hashlib():
    for seed in range(5):
        rng = random.Random(seed)
        data = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 200)))
        expected = int.from_bytes(hashlib.sha256(data).digest(), "big")
        assert Hashlab.hash(data).digest == expected