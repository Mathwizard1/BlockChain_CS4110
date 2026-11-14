import functools
import json
import unicodedata

from hashlab.util import hamming_distance, parse_json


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
def test_hamming_distance_identity():
    assert hamming_distance(0, 0) == 0
    assert hamming_distance(12345, 12345) == 0


@print_result
def test_hamming_distance_all_bits():
    assert hamming_distance(0, (1 << 256) - 1) == 256
    assert hamming_distance(0, 0xFF) == 8


@print_result
def test_hamming_distance_small_examples():
    assert hamming_distance(0b1010, 0b0101) == 4
    assert hamming_distance(0b1010, 0b1011) == 1
    assert hamming_distance(0xFFFF, 0) == 16


@print_result
def test_hamming_distance_symmetric():
    for a, b in [(0, 1), (123, 456), (2**20, 2**20 + 7)]:
        assert hamming_distance(a, b) == hamming_distance(b, a)


@print_result
def test_key_order_irrelevant():
    a = parse_json({"b": 2, "a": 1})
    b = parse_json({"a": 1, "b": 2})
    assert json.loads(a) == json.loads(b) == {"a": 1, "b": 2}


@print_result
def test_no_whitespace():
    assert b" " not in parse_json({"a": [1, 2, 3]})
    assert b"\n" not in parse_json({"a": [1, 2, 3]})


@print_result
def test_utf8_not_escaped():
    assert parse_json("é") == b'"\xc3\xa9"'
    assert parse_json({"k": "é"}) == b'{"k":"\xc3\xa9"}'


@print_result
def test_output_is_utf8():
    out = parse_json({"k": "café"})
    assert isinstance(out, bytes)
    out.decode("utf-8")


@print_result
def test_nested_sorting():
    data = {"z": {"b": 1, "a": 2}, "a": [{"y": 1, "x": 2}]}
    out = parse_json(data)
    assert out.index(b'"a"') < out.index(b'"z"')
    assert out.index(b'"x"') < out.index(b'"y"')


@print_result
def test_round_trip():
    data = {"b": [1, 2, {"y": "é", "x": None}], "a": True}
    assert json.loads(parse_json(data)) == data


@print_result
def test_int_vs_string_distinct():
    assert parse_json({"x": 1}) != parse_json({"x": "1"})


@print_result
def test_unicode_normalization_distinct():
    nfc = unicodedata.normalize("NFC", "é")
    nfd = unicodedata.normalize("NFD", "é")
    assert parse_json(nfc) != parse_json(nfd)


@print_result
def test_accepts_non_dict_roots():
    assert parse_json([3, 1, 2]) == b"[3,1,2]"
    assert parse_json("hello") == b'"hello"'
    assert parse_json(42) == b"42"
    assert parse_json(None) == b"null"
    assert parse_json(True) == b"true"