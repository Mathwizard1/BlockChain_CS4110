from __future__ import annotations

import functools
import json

import pytest

from merkletree import MerkleTree, hash_internal, hash_leaf
from merkletree.util import TreeFormatError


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
def test_empty_tree_has_no_root():
    t = MerkleTree([])
    assert t.root_hash is None
    assert len(t) == 0
    assert t.height == 0


@print_result
def test_single_leaf_root_is_leaf_hash():
    t = MerkleTree([b"only"])
    assert t.root_hash == hash_leaf(b"only")
    assert t.height == 1


@print_result
def test_two_leaves_root_is_internal():
    t = MerkleTree([b"a", b"b"])
    assert t.root_hash == hash_internal(hash_leaf(b"a"), hash_leaf(b"b"))


@print_result
def test_odd_count_duplicates_last():
    t = MerkleTree([b"a", b"b", b"c"])
    ha, hb, hc = hash_leaf(b"a"), hash_leaf(b"b"), hash_leaf(b"c")
    expected = hash_internal(hash_internal(ha, hb), hash_internal(hc, hc))
    assert t.root_hash == expected


@print_result
def test_root_is_deterministic():
    leaves = [b"tx0", b"tx1", b"tx2"]
    assert MerkleTree(leaves).root_hash == MerkleTree(leaves).root_hash


@print_result
def test_from_count_leaf_encoding():
    t = MerkleTree.from_count(3)
    assert t.leaves == tuple((i).to_bytes(8, "big") for i in range(3))


@print_result
def test_from_csv(tmp_path):
    p = tmp_path / "leaves.csv"
    p.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    assert MerkleTree.from_csv(p).leaves == (b"alpha", b"beta", b"gamma")


@print_result
def test_from_csv_short_row_raises(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("a,b\nc\n", encoding="utf-8")
    with pytest.raises(ValueError):
        MerkleTree.from_csv(p, column=1)


@print_result
def test_json_roundtrip_preserves_levels():
    t = MerkleTree([b"tx0", b"tx1", b"tx2", b"tx3", b"tx4"])
    loaded = MerkleTree.from_json(json.loads(json.dumps(t.to_json())))
    assert loaded.root_hash == t.root_hash
    for lvl in range(t.height):
        assert loaded.nodes_at(lvl) == t.nodes_at(lvl)


@print_result
def test_empty_tree_json_roundtrip():
    loaded = MerkleTree.from_json(MerkleTree([]).to_json())
    assert loaded.root_hash is None


@print_result
def test_from_json_rejects_bad_version():
    t = MerkleTree([b"a", b"b"])
    payload = t.to_json()
    payload["version"] = 999
    with pytest.raises(TreeFormatError):
        MerkleTree.from_json(payload)


@print_result
def test_from_json_rejects_missing_keys():
    t = MerkleTree([b"a", b"b"])
    payload = t.to_json()
    del payload["root"]
    with pytest.raises(TreeFormatError):
        MerkleTree.from_json(payload)


@print_result
def test_from_json_rejects_tampered_root():
    t = MerkleTree([b"a", b"b"])
    payload = t.to_json()
    payload["root"] = "00" * 32
    with pytest.raises(TreeFormatError):
        MerkleTree.from_json(payload)


@print_result
def test_from_json_rejects_bad_hex():
    t = MerkleTree([b"a", b"b"])
    payload = t.to_json()
    payload["levels"][0][0] = "zz" * 32
    with pytest.raises(TreeFormatError):
        MerkleTree.from_json(payload)


@print_result
def test_from_json_rejects_wrong_level_size():
    t = MerkleTree([b"a", b"b", b"c"])
    payload = t.to_json()
    payload["levels"][1] = payload["levels"][1][:1]
    with pytest.raises(TreeFormatError):
        MerkleTree.from_json(payload)