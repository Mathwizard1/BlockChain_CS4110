from __future__ import annotations

import functools
import hashlib

import pytest

from merkletree.util import (
    HASH_SIZE,
    LEAF_TAG,
    NODE_TAG,
    hash_leaf,
    hash_internal,
    MerkleError,
    TreeFormatError,
    ProofFormatError,
    ProofVerificationError,
    InputError,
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
def test_hash_leaf_matches_manual():
    for data in [b"", b"abc", b"tx0", b"Alice pays Bob 10"]:
        expected = hashlib.sha256(LEAF_TAG + data).digest()
        assert hash_leaf(data) == expected


@print_result
def test_hash_internal_matches_manual():
    left = b"\x11" * HASH_SIZE
    right = b"\x22" * HASH_SIZE
    expected = hashlib.sha256(NODE_TAG + left + right).digest()
    assert hash_internal(left, right) == expected


@print_result
def test_leaf_and_internal_differ():
    payload = b"x" * HASH_SIZE
    assert hash_leaf(payload) != hash_internal(payload, payload)


@print_result
def test_hash_internal_rejects_wrong_sizes():
    with pytest.raises(ValueError, match="operands must be"):
        hash_internal(b"\x00" * 31, b"\x00" * 32)
        
    with pytest.raises(ValueError, match="operands must be"):
        hash_internal(b"\x00" * 32, b"\x00" * 33)


@print_result
def test_known_digests():
    assert hash_leaf(b"").hex() == hashlib.sha256(b"\x00").hexdigest()
    assert hash_leaf(b"abc").hex() == hashlib.sha256(b"\x00abc").hexdigest()


@print_result
def test_error_hierarchy():
    errors = [TreeFormatError, ProofFormatError, ProofVerificationError, InputError]
    for err_cls in errors:
        assert issubclass(err_cls, MerkleError)
        assert issubclass(err_cls, ValueError)


@print_result
def test_error_instantiation():
    with pytest.raises(MerkleError):
        raise TreeFormatError("malformed tree")
        
    with pytest.raises(ValueError):
        raise ProofFormatError("malformed proof")
        
    with pytest.raises(InputError):
        raise InputError("bad user input")