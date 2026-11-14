from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from .merkletree import MerkleTree
from .util import (
    HASH_SIZE,
    ProofFormatError,
    ProofVerificationError,
    hash_internal,
    hash_leaf,
)

Side = Literal["left", "right"]


# =========================================================
# Value object
# =========================================================

@dataclass(frozen=True)
class SiblingStep:
    side: Side
    hash: bytes

    def to_json(self) -> dict:
        return {"side": self.side, "hash": self.hash.hex()}

    @classmethod
    def from_json(cls, item: object, *, field: str) -> "SiblingStep":
        if not isinstance(item, dict):
            raise ProofFormatError(f"{field}: expected object")
        if set(item) != {"side", "hash"}:
            raise ProofFormatError(
                f"{field}: expected keys 'side','hash', got {sorted(item)}"
            )
        side = item["side"]
        if side not in ("left", "right"):
            raise ProofFormatError(
                f"{field}.side: must be 'left' or 'right', got {side!r}"
            )
        raw = item["hash"]
        if not isinstance(raw, str) or len(raw) != HASH_SIZE * 2:
            raise ProofFormatError(
                f"{field}.hash: expected {HASH_SIZE * 2} hex chars"
            )
        try:
            h = bytes.fromhex(raw)
        except ValueError as e:
            raise ProofFormatError(f"{field}.hash: not valid hex ({e})") from e
        return cls(side=side, hash=h)


# =========================================================
# Proof
# =========================================================

@dataclass(frozen=True)
class Proof:
    leaf_index: int
    tree_size: int
    siblings: tuple[SiblingStep, ...]

    # ---------- build ----------

    @classmethod
    def build(cls, tree: MerkleTree, leaf_index: int) -> "Proof":
        n = len(tree)
        if n == 0:
            raise ValueError("cannot build a proof for an empty tree")
        if not (0 <= leaf_index < n):
            raise IndexError(f"leaf_index {leaf_index} out of range for {n} leaves")

        siblings: list[SiblingStep] = []
        idx = leaf_index

        for level in range(tree.height - 1):
            current = tree.nodes_at(level)
            if idx % 2 == 0:
                sibling_idx = idx + 1
                side: Side = "right"
            else:
                sibling_idx = idx - 1
                side = "left"

            # Duplicated-last-node: sibling does not exist, no step.
            if sibling_idx < len(current):
                siblings.append(SiblingStep(side=side, hash=current[sibling_idx]))

            idx //= 2

        return cls(leaf_index=leaf_index, tree_size=n, siblings=tuple(siblings))

    # ---------- verify ----------

    def verify(self, leaf: bytes, expected_root: bytes) -> bool:
        if len(expected_root) != HASH_SIZE:
            raise ProofVerificationError(
                f"expected_root must be {HASH_SIZE} bytes, got {len(expected_root)}"
            )
        try:
            got = self._recompute_root(leaf)
        except ProofVerificationError:
            return False
        return got == expected_root

    def _recompute_root(self, leaf: bytes) -> bytes:
        h = hash_leaf(leaf)
        idx = self.leaf_index
        level_size = self.tree_size
        steps = iter(self.siblings)

        while level_size > 1:
            is_duplicated = (idx % 2 == 0) and (idx == level_size - 1)
            if is_duplicated:
                h = hash_internal(h, h)
            else:
                step = next(steps, None)
                if step is None:
                    raise ProofVerificationError(
                        f"proof too short at level_size={level_size}"
                    )

                expected_side = "right" if idx % 2 == 0 else "left"
                if step.side != expected_side:
                    raise ProofVerificationError(
                        f"invalid direction at level_size={level_size}: "
                        f"expected {expected_side}, got {step.side}"
                    )
                
                if step.side == "right":
                    h = hash_internal(h, step.hash)
                else:
                    h = hash_internal(step.hash, h)

            idx //= 2
            level_size = (level_size + 1) // 2

        if any(True for _ in steps):
            raise ProofVerificationError("proof has unused sibling steps")
        return h

    # ---------- serialization ----------

    def to_json(self) -> dict:
        return {
            "leaf_index": self.leaf_index,
            "tree_size": self.tree_size,
            "siblings": [s.to_json() for s in self.siblings],
        }

    def to_json_str(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.to_json(), indent=indent)

    @classmethod
    def from_json(cls, payload: object) -> "Proof":
        if not isinstance(payload, dict):
            raise ProofFormatError(
                f"top-level must be object, got {type(payload).__name__}"
            )
        if set(payload) != {"leaf_index", "tree_size", "siblings"}:
            raise ProofFormatError(
                f"top-level keys must be leaf_index, tree_size, siblings; "
                f"got {sorted(payload)}"
            )

        leaf_index = cls._parse_int(payload["leaf_index"], "leaf_index", minimum=0)
        tree_size = cls._parse_int(payload["tree_size"], "tree_size", minimum=1)
        if leaf_index >= tree_size:
            raise ProofFormatError(
                f"leaf_index {leaf_index} >= tree_size {tree_size}"
            )

        raw = payload["siblings"]
        if not isinstance(raw, list):
            raise ProofFormatError(
                f"siblings: expected list, got {type(raw).__name__}"
            )
        siblings = tuple(
            SiblingStep.from_json(item, field=f"siblings[{i}]")
            for i, item in enumerate(raw)
        )

        proof = cls(leaf_index=leaf_index, tree_size=tree_size, siblings=siblings)
        proof._validate_shape()
        return proof

    @classmethod
    def from_json_str(cls, text: str) -> "Proof":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as e:
            raise ProofFormatError(f"invalid JSON: {e}") from e
        return cls.from_json(payload)

    # ---------- internal validation ----------

    def _validate_shape(self) -> None:
        expected = self._expected_sides()
        if len(self.siblings) != len(expected):
            raise ProofFormatError(
                f"siblings: got {len(self.siblings)}, expected {len(expected)} "
                f"for leaf_index={self.leaf_index}, tree_size={self.tree_size}"
            )
        for i, (actual, wanted) in enumerate(zip(self.siblings, expected)):
            if actual.side != wanted:
                raise ProofFormatError(
                    f"siblings[{i}].side: expected {wanted!r}, got {actual.side!r}"
                )

    def _expected_sides(self) -> list[Side]:
        sides: list[Side] = []
        idx = self.leaf_index
        n = self.tree_size
        while n > 1:
            is_duplicated = (idx % 2 == 0) and (idx == n - 1)
            if not is_duplicated:
                sides.append("right" if idx % 2 == 0 else "left")
            idx //= 2
            n = (n + 1) // 2
        return sides

    @staticmethod
    def _parse_int(value: object, field: str, *, minimum: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ProofFormatError(
                f"{field}: expected integer, got {type(value).__name__}"
            )
        if value < minimum:
            raise ProofFormatError(f"{field}: must be >= {minimum}, got {value}")
        return value