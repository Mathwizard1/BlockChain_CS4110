from __future__ import annotations

import functools
import json

import pytest

from merkletree.cli import MerkleTreeCLI, main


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
def test_root_from_count_writes_tree(tmp_path):
    out = tmp_path / "tree.json"
    assert main(["root", "--count", "5", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["tree_size"] == 5


@print_result
def test_root_from_csv_writes_tree(tmp_path):
    csv = tmp_path / "leaves.csv"
    csv.write_text("a\nb\nc\n", encoding="utf-8")
    out = tmp_path / "tree.json"
    assert main(["root", "--csv", str(csv), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["tree_size"] == 3


@print_result
def test_root_requires_source():
    with pytest.raises(SystemExit):
        main(["root"])


@print_result
def test_full_workflow_happy_path(tmp_path):
    tree_p = tmp_path / "tree.json"
    proof_p = tmp_path / "proof.json"
    assert main(["root", "--count", "5", "--out", str(tree_p)]) == 0
    assert main(["prove", "--tree", str(tree_p), "--index", "2",
                 "--out", str(proof_p)]) == 0
    assert main(["verify", "--tree", str(tree_p), "--proof", str(proof_p),
                 "--leaf", "int:2"]) == 0


@print_result
def test_verify_wrong_leaf_exits_1(tmp_path):
    tree_p = tmp_path / "tree.json"
    proof_p = tmp_path / "proof.json"
    main(["root", "--count", "5", "--out", str(tree_p)])
    main(["prove", "--tree", str(tree_p), "--index", "2", "--out", str(proof_p)])
    rc = main(["verify", "--tree", str(tree_p), "--proof", str(proof_p),
               "--leaf", "int:3"])
    assert rc == 1


@print_result
def test_verify_missing_tree_exits_2(tmp_path):
    proof_p = tmp_path / "proof.json"
    proof_p.write_text("{}", encoding="utf-8")
    rc = main(["verify", "--tree", str(tmp_path / "missing.json"),
               "--proof", str(proof_p), "--leaf", "str:x"])
    assert rc == 2


@print_result
def test_prove_index_out_of_range_exits_2(tmp_path):
    tree_p = tmp_path / "tree.json"
    main(["root", "--count", "3", "--out", str(tree_p)])
    assert main(["prove", "--tree", str(tree_p), "--index", "99"]) == 2


@print_result
def test_verify_bad_proof_json_exits_2(tmp_path):
    tree_p = tmp_path / "tree.json"
    proof_p = tmp_path / "proof.json"
    main(["root", "--count", "3", "--out", str(tree_p)])
    proof_p.write_text("{not json}", encoding="utf-8")
    rc = main(["verify", "--tree", str(tree_p), "--proof", str(proof_p),
               "--leaf", "int:0"])
    assert rc == 2


@print_result
def test_leaf_spec_parsing():
    parse = MerkleTreeCLI._parse_leaf
    assert parse("hex:0102") == b"\x01\x02"
    assert parse("str:hi") == b"hi"
    assert parse("int:1") == (1).to_bytes(8, "big")
    assert parse("plain") == b"plain"


@print_result
def test_leaf_spec_rejects_bad_hex():
    with pytest.raises(ValueError):
        MerkleTreeCLI._parse_leaf("hex:zz")