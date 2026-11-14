import base64
import functools
import hashlib

import pytest

from hashlab.cli import HashlabCLI, main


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


def run(argv, capsys):
    rc = HashlabCLI(argv).run()
    out, err = capsys.readouterr()
    return rc, out, err


@print_result
def test_text_prints_bytes_and_hex(capsys):
    text = "Alice pays Bob 10"
    rc, out, err = run(["text", text], capsys)
    assert rc == 0
    assert err == ""
    assert f"byte_length: {len(text)}" in out
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert f"SHA256_b16: {expected}" in out


@print_result
def test_text_base64(capsys):
    rc, out, _ = run(["text", "abc", "-b", "64"], capsys)
    assert rc == 0
    expected = base64.b64encode(hashlib.sha256(b"abc").digest()).decode()
    assert f"SHA256_b64: {expected}" in out


@print_result
def test_hex_valid(capsys):
    rc, out, _ = run(["hex", "616263"], capsys)
    assert rc == 0
    expected = hashlib.sha256(b"abc").hexdigest()
    assert f"SHA256_b16: {expected}" in out


@print_result
def test_hex_rejects_malformed(capsys):
    rc, out, err = run(["hex", "zzz"], capsys)
    assert rc == 2
    assert out == ""
    assert "invalid hex" in err


@print_result
def test_hex_rejects_odd_length(capsys):
    rc, _, err = run(["hex", "abc"], capsys)
    assert rc == 2
    assert "invalid hex" in err


@print_result
def test_file_without_trailing_newline(tmp_path, capsys):
    p = tmp_path / "a.txt"
    p.write_bytes(b"hello")
    rc, out, _ = run(["file", str(p)], capsys)
    assert rc == 0
    assert f"SHA256_b16: {hashlib.sha256(b'hello').hexdigest()}" in out


@print_result
def test_file_with_trailing_newline_differs(tmp_path, capsys):
    p1 = tmp_path / "a.txt"; p1.write_bytes(b"hello")
    p2 = tmp_path / "b.txt"; p2.write_bytes(b"hello\n")
    _, out1, _ = run(["file", str(p1)], capsys)
    _, out2, _ = run(["file", str(p2)], capsys)
    assert out1 != out2


@print_result
def test_file_missing(capsys):
    rc, out, err = run(["file", "/no/such/file"], capsys)
    assert rc == 2
    assert "not a file" in err


@print_result
def test_canonical_json_key_order_irrelevant(capsys):
    rc1, out1, _ = run(["canonical-json", '{"b":2,"a":1}'], capsys)
    rc2, out2, _ = run(["canonical-json", '{"a": 1, "b": 2}'], capsys)
    assert rc1 == rc2 == 0
    assert out1 == out2


@print_result
def test_canonical_json_matches_manual(capsys):
    rc, out, _ = run(["canonical-json", '{"a":1,"b":2}'], capsys)
    assert rc == 0
    expected = hashlib.sha256(b'{"a":1,"b":2}').hexdigest()
    assert f"SHA256_b16: {expected}" in out


@print_result
def test_canonical_json_rejects_invalid(capsys):
    rc, _, err = run(["canonical-json", "{not json"], capsys)
    assert rc == 2
    assert "invalid JSON" in err


@print_result
def test_avalanche_text(capsys):
    rc, out, _ = run(["avalanche", "--text", "Alice pays Bob 10", "--bit", "7"], capsys)
    assert rc == 0
    line = out.strip()
    assert line.startswith("changed_bits_in_digest: ")
    assert 0 < int(line.split(": ")[1]) <= 256


@print_result
def test_avalanche_hex(capsys):
    rc, out, _ = run(["avalanche", "--hex", "00", "--bit", "0"], capsys)
    assert rc == 0
    a = int.from_bytes(hashlib.sha256(b"\x00").digest(), "big")
    b = int.from_bytes(hashlib.sha256(b"\x01").digest(), "big")
    assert int(out.strip().split(": ")[1]) == (a ^ b).bit_count()


@print_result
def test_avalanche_out_of_range(capsys):
    rc, _, err = run(["avalanche", "--text", "hi", "--bit", "999"], capsys)
    assert rc == 2
    assert "bit_index" in err


@print_result
def test_compare_command(capsys):
    rc, out, _ = run(["compare", "--text", "x", "--bit", "0"], capsys)
    assert rc == 0
    a = int.from_bytes(hashlib.sha256(b"x").digest(), "big")
    b = int.from_bytes(hashlib.sha256(b"y").digest(), "big")
    assert f"hamming_distance: {(a ^ b).bit_count()}" in out


@print_result
def test_avalanche_requires_source(capsys):
    with pytest.raises(SystemExit):
        HashlabCLI(["avalanche", "--bit", "0"]).run()
    capsys.readouterr()


@print_result
def test_main_dispatch(capsys):
    rc = main(["text", "abc"])
    out, _ = capsys.readouterr()
    assert rc == 0
    assert "SHA256_b16:" in out