from __future__ import annotations

import csv
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .util import (
    HASH_SIZE,
    TREE_JSON_VERSION,
    TreeFormatError,
    hash_internal,
    hash_leaf,
)

# Nodes

class MerkleNode(ABC):
    __slots__ = ("hash",)

    def __init__(self, hash_value: bytes) -> None:
        self.hash = hash_value

    @classmethod
    @abstractmethod
    def from_data(cls, data: bytes) -> "MerkleNode": ...


@dataclass(frozen=False, eq=False)
class LeafNode(MerkleNode):
    __slots__ = ("data",)

    def __init__(self, data: bytes) -> None:
        self.data = bytes(data)
        super().__init__(hash_leaf(self.data))

    @classmethod
    def from_data(cls, data: bytes) -> "LeafNode":
        return cls(data)


@dataclass(frozen=False, eq=False)
class InternalNode(MerkleNode):
    __slots__ = ("left", "right")

    def __init__(self, left: MerkleNode, right: MerkleNode) -> None:
        self.left = left
        self.right = right
        super().__init__(hash_internal(left.hash, right.hash))

    @classmethod
    def from_data(cls, data: bytes) -> "MerkleNode":
        raise TypeError("InternalNode cannot be built from raw data")

# Tree

class MerkleTree:
    """Immutable Merkle tree.

    Stores per-level hashes as raw bytes, not nodes.
    """

    def __init__(self, leaves: Sequence[bytes]) -> None:
        self._leaves: tuple[bytes, ...] = tuple(bytes(x) for x in leaves)
        self._levels: list[list[bytes]] = self._build()
        self._root: bytes | None = (
            self._levels[-1][0] if self._levels else None
        )

    # ---------- public ----------

    @property
    def root_hash(self) -> bytes | None:
        return self._root

    @property
    def leaves(self) -> tuple[bytes, ...]:
        return self._leaves

    def __len__(self) -> int:
        if self._levels:
            return len(self._levels[0])
        return len(self._leaves)

    @property
    def height(self) -> int:
        return len(self._levels)

    def nodes_at(self, level: int) -> list[bytes]:
        if not (0 <= level < len(self._levels)):
            raise IndexError(f"level {level} out of range")
        return self._levels[level]

    @staticmethod
    def empty_root() -> bytes:
        return hash_leaf(b"")

    # ---------- build ----------

    def _build(self) -> list[list[bytes]]:
        if not self._leaves:
            return []

        nodes: list[MerkleNode] = [LeafNode(d) for d in self._leaves]
        levels: list[list[bytes]] = [[n.hash for n in nodes]]

        while len(nodes) > 1:
            parents: list[MerkleNode] = []
            for i in range(0, len(nodes), 2):
                left = nodes[i]
                right = nodes[i + 1] if (i + 1) < len(nodes) else left
                parents.append(InternalNode(left, right))
            nodes = parents
            levels.append([n.hash for n in nodes])

        return levels

    # ---------- construction helpers ----------

    @classmethod
    def from_count(cls, n: int) -> MerkleTree:
        """Leaf i = raw bytes of i, big-endian 8 bytes."""
        if isinstance(n, bool) or not isinstance(n, int):
            raise TypeError(f"from_count: n must be int, got {type(n).__name__}")
        if n < 0:
            raise ValueError(f"from_count: n must be >= 0, got {n}")
        return cls([i.to_bytes(8, "big") for i in range(n)])

    @classmethod
    def from_csv(cls, path: str | Path, *, column: int = 0) -> MerkleTree:
        """Each row's `column`-th cell (as UTF-8 bytes) becomes one leaf.

        Row order defines leaf order. Empty lines are skipped. The header,
        if present, is treated as data — pass a pre-trimmed file if needed.
        """
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"CSV not found: {p}")
        leaves: list[bytes] = []
        with p.open(newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row_num, row in enumerate(reader, start=1):
                if not row:
                    continue
                if column >= len(row):
                    raise ValueError(
                        f"{p}:{row_num}: row has {len(row)} columns, "
                        f"wanted column {column}"
                    )
                leaves.append(row[column].encode("utf-8"))
        return cls(leaves)

    # ---------- serialization ----------

    def to_json(self) -> dict:
        return {
            "version": TREE_JSON_VERSION,
            "tree_size": len(self._leaves),
            "height": self.height,
            "root": (self._root or MerkleTree.empty_root()).hex(),
            "levels": [[h.hex() for h in level] for level in self._levels],
        }

    @classmethod
    def from_json(cls, payload: dict) -> MerkleTree:
        if not isinstance(payload, dict):
            raise TreeFormatError(
                f"top-level must be object, got {type(payload).__name__}"
            )
        required = {"version", "tree_size", "height", "root", "levels"}
        if set(payload) != required:
            raise TreeFormatError(
                f"tree.json keys must be {sorted(required)}, got {sorted(payload)}"
            )
        if payload["version"] != TREE_JSON_VERSION:
            raise TreeFormatError(
                f"unsupported version {payload['version']!r}, "
                f"expected {TREE_JSON_VERSION}"
            )

        tree_size = payload["tree_size"]
        height = payload["height"]
        if not isinstance(tree_size, int) or isinstance(tree_size, bool) or tree_size < 0:
            raise TreeFormatError("tree_size must be a non-negative int")
        if not isinstance(height, int) or isinstance(height, bool) or height < 0:
            raise TreeFormatError("height must be a non-negative int")

        raw_levels = payload["levels"]
        if not isinstance(raw_levels, list):
            raise TreeFormatError("levels must be a list")

        # Empty tree: special shape.
        if tree_size == 0:
            if raw_levels != [] or height != 0:
                raise TreeFormatError("empty tree must have levels=[] and height=0")
            obj = cls.__new__(cls)
            obj._leaves = ()
            obj._levels = []
            obj._root = None
            return obj

        if not raw_levels:
            raise TreeFormatError(f"non-empty tree (size={tree_size}) has no levels")
        if height != len(raw_levels):
            raise TreeFormatError(
                f"height field {height} != len(levels) {len(raw_levels)}"
            )

        levels: list[list[bytes]] = []
        for li, level in enumerate(raw_levels):
            if not isinstance(level, list):
                raise TreeFormatError(f"levels[{li}] must be a list")
            parsed: list[bytes] = []
            for hi, h in enumerate(level):
                if not isinstance(h, str) or len(h) != HASH_SIZE * 2:
                    raise TreeFormatError(
                        f"levels[{li}][{hi}]: expected {HASH_SIZE * 2} hex chars"
                    )
                try:
                    parsed.append(bytes.fromhex(h))
                except ValueError as e:
                    raise TreeFormatError(
                        f"levels[{li}][{hi}]: not valid hex ({e})"
                    ) from e
            levels.append(parsed)

        # Structural checks — cheap, catches hand-edited files before prove() runs.
        if len(levels[0]) != tree_size:
            raise TreeFormatError(
                f"levels[0] has {len(levels[0])} hashes, tree_size says {tree_size}"
            )
        for li in range(1, len(levels)):
            want = (len(levels[li - 1]) + 1) // 2
            if len(levels[li]) != want:
                raise TreeFormatError(
                    f"levels[{li}] has {len(levels[li])} nodes, expected {want} "
                    f"from levels[{li - 1}]"
                )
        if len(levels[-1]) != 1:
            raise TreeFormatError("top level must contain exactly one hash")
        if payload["root"] != levels[-1][0].hex():
            raise TreeFormatError("root field does not match levels[-1][0]")

        obj = cls.__new__(cls)
        obj._leaves = ()          # not needed for proving
        obj._levels = levels
        obj._root = levels[-1][0]
        return obj

    @classmethod
    def from_json_str(cls, text: str) -> MerkleTree:
        import json
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as e:
            raise TreeFormatError(f"invalid JSON: {e}") from e
        return cls.from_json(payload)