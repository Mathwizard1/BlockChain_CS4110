from __future__ import annotations

import functools
import json

import pytest

from merkletree import MerkleTree, Proof, SiblingStep
from merkletree.util import ProofFormatError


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


def five_leaves():
    return [f"tx{i}".encode() for i in range(5)]


def eight_leaves():
    return [f"leaf{i}".encode() for i in range(8)]


@print_result
def test_single_leaf_proof_has_no_siblings():
    t = MerkleTree([b"only"])
    p = Proof.build(t, 0)
    assert p.siblings == ()
    assert p.verify(b"only", t.root_hash) # type: ignore


@print_result
def test_prove_rejects_index_out_of_range():
    t = MerkleTree(five_leaves())
    with pytest.raises(IndexError):
        Proof.build(t, 5)


@print_result
def test_prove_rejects_empty_tree():
    with pytest.raises(ValueError):
        Proof.build(MerkleTree([]), 0)


@print_result
def test_five_leaf_proof_directions():
    t = MerkleTree(five_leaves())
    p = Proof.build(t, 2)
    assert [s.side for s in p.siblings] == ["right", "left", "right"]


@print_result
def test_self_duplication_emits_no_step():
    t = MerkleTree(five_leaves())
    p = Proof.build(t, 4)
    assert len(p.siblings) == 1
    assert p.siblings[0].side == "left"


@print_result
def test_every_leaf_proves_and_verifies():
    leaves = eight_leaves()
    t = MerkleTree(leaves)
    for i, leaf in enumerate(leaves):
        assert Proof.build(t, i).verify(leaf, t.root_hash) # type: ignore


@print_result
def test_wrong_leaf_fails():
    t = MerkleTree(five_leaves())
    assert not Proof.build(t, 2).verify(b"tx3", t.root_hash) # type: ignore


@print_result
def test_wrong_root_fails():
    t = MerkleTree(five_leaves())
    assert not Proof.build(t, 2).verify(b"tx2", b"\x00" * 32)


@print_result
def test_wrong_index_fails():
    # Use 6 leaves so leaf 2 and leaf 3 have different paths
    leaves = [f"tx{i}".encode() for i in range(6)]
    t = MerkleTree(leaves)
    p = Proof.build(t, 2)
    tampered = Proof(leaf_index=3, tree_size=p.tree_size, siblings=p.siblings)
    
    # Feeding tx2 with a proof claiming it's index 3 should fail.
    assert not tampered.verify(b"tx2", t.root_hash) # type: ignore


@print_result
def test_flipped_sibling_hash_breaks_verify():
    t = MerkleTree(five_leaves())
    p = Proof.build(t, 2)
    bad = list(p.siblings)
    bad[0] = SiblingStep(side=bad[0].side, hash=b"\x00" * 32)
    tampered = Proof(leaf_index=p.leaf_index, tree_size=p.tree_size, siblings=tuple(bad))
    assert not tampered.verify(b"tx2", t.root_hash) # type: ignore


@print_result
def test_proof_from_loaded_tree_matches_live():
    leaves = five_leaves()
    live = MerkleTree(leaves)
    loaded = MerkleTree.from_json(json.loads(json.dumps(live.to_json())))
    for i in range(len(leaves)):
        assert Proof.build(loaded, i) == Proof.build(live, i)


@print_result
def test_json_roundtrip():
    t = MerkleTree(five_leaves())
    p = Proof.build(t, 2)
    p2 = Proof.from_json_str(p.to_json_str())
    assert p == p2
    assert p2.verify(b"tx2", t.root_hash) # type: ignore


@print_result
def test_json_shape_matches_assignment():
    t = MerkleTree(five_leaves())
    payload = Proof.build(t, 2).to_json()
    assert set(payload) == {"leaf_index", "tree_size", "siblings"}
    assert all(set(s) == {"side", "hash"} for s in payload["siblings"])


@print_result
def test_from_json_rejects_bad_hex():
    with pytest.raises(ProofFormatError):
        Proof.from_json({
            "leaf_index": 0, "tree_size": 2,
            "siblings": [{"side": "right", "hash": "zz" * 32}],
        })


@print_result
def test_from_json_rejects_bad_side():
    with pytest.raises(ProofFormatError):
        Proof.from_json({
            "leaf_index": 0, "tree_size": 2,
            "siblings": [{"side": "up", "hash": "00" * 32}],
        })


@print_result
def test_from_json_rejects_wrong_length():
    with pytest.raises(ProofFormatError):
        Proof.from_json({
            "leaf_index": 2, "tree_size": 5,
            "siblings": [{"side": "right", "hash": "00" * 32}],
        })


@print_result
def test_from_json_rejects_extra_keys():
    with pytest.raises(ProofFormatError):
        Proof.from_json({
            "leaf_index": 0, "tree_size": 2,
            "siblings": [{"side": "right", "hash": "00" * 32}],
            "extra": 1,
        })


@print_result
def test_from_json_rejects_bool_as_int():
    with pytest.raises(ProofFormatError):
        Proof.from_json({"leaf_index": True, "tree_size": 2, "siblings": []})


@print_result
def test_from_json_rejects_invalid_direction():
    t = MerkleTree(five_leaves())
    bad = Proof.build(t, 2).to_json()
    bad["siblings"][0]["side"] = "left"
    with pytest.raises(ProofFormatError):
        Proof.from_json(bad)


@print_result
def test_from_json_rejects_leaf_index_oob():
    with pytest.raises(ProofFormatError):
        Proof.from_json({"leaf_index": 5, "tree_size": 5, "siblings": []})