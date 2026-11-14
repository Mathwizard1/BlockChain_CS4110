from __future__ import annotations

import hashlib

# =========================================================
# Constants (task 1: domain separation lives here)
# =========================================================

HASH_SIZE = 32
LEAF_TAG = b"\x00"
NODE_TAG = b"\x01"

TREE_JSON_VERSION = 1

# Primitives

def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def hash_leaf(data: bytes, tag= LEAF_TAG) -> bytes:
    return sha256(tag + data)


def hash_internal(left: bytes, right: bytes, tag= NODE_TAG) -> bytes:
    if len(left) != HASH_SIZE or len(right) != HASH_SIZE:
        raise ValueError(
            f"hash_internal: operands must be {HASH_SIZE} bytes each, "
            f"got {len(left)} and {len(right)}"
        )
    return sha256(tag + left + right)

# Errors

class MerkleError(Exception):
    """Base class for all package errors."""


class TreeFormatError(MerkleError, ValueError):
    """tree.json is malformed. CLI exit code 2."""


class ProofFormatError(MerkleError, ValueError):
    """proof.json is malformed. CLI exit code 2."""


class ProofVerificationError(MerkleError, ValueError):
    """Structurally-valid proof failed to verify. CLI exit code 1."""


class InputError(MerkleError, ValueError):
    """User-supplied input (CSV, leaf bytes, etc.) is malformed. CLI exit code 2."""