from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .merkletree import MerkleTree
from .proof import Proof
from .util import MerkleError


class MerkleTreeCLI:
    PROG = "merkletree"
    DESCRIPTION = "Merkle tree CLI: build roots, prove inclusion, verify proofs."

    def __init__(self, argv: list[str] | None = None) -> None:
        self.argv = argv
        self.parser = self._build_parser()

    def run(self) -> int:
        args = self.parser.parse_args(self.argv)
        handler = getattr(self, f"cmd_{args.command.replace('-', '_')}")
        try:
            return handler(args)
        except MerkleError as exc:
            return self._error(exc)
        except (FileNotFoundError, OSError) as exc:
            return self._error(exc)
        except (IndexError, ValueError) as exc:
            return self._error(exc)

    def _build_parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(prog=self.PROG, description=self.DESCRIPTION)
        sub = parser.add_subparsers(dest="command", required=True)
        
        self._add_root_parser(sub)
        self._add_prove_parser(sub)
        self._add_verify_parser(sub)
        
        return parser

    def _add_root_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("root", help="build a tree and write tree.json")
        src = p.add_mutually_exclusive_group(required=True)
        src.add_argument("--count", type=int, metavar="N",
                         help="build N leaves; leaf i = 8-byte big-endian i")
        src.add_argument("--csv", type=Path, metavar="PATH",
                         help="each row's first column becomes a leaf")
        p.add_argument("--out", type=Path, default=None, metavar="PATH",
                       help="write tree.json here (default: stdout)")
        p.add_argument("--quiet", action="store_true", help="suppress visual output")

    def _add_prove_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("prove", help="build an inclusion proof from tree.json")
        p.add_argument("--tree", type=Path, required=True, metavar="PATH")
        p.add_argument("--index", type=int, required=True, metavar="I")
        p.add_argument("--out", type=Path, default=None, metavar="PATH",
                       help="write proof.json here (default: stdout)")
        p.add_argument("--quiet", action="store_true", help="suppress visual output")

    def _add_verify_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("verify", help="verify a proof against a tree root")
        p.add_argument("--tree", type=Path, required=True, metavar="PATH")
        p.add_argument("--proof", type=Path, required=True, metavar="PATH")
        p.add_argument("--leaf", required=True,
                       help="hex:... , str:... , or int:N (default str)")
        p.add_argument("--quiet", action="store_true", help="suppress visual output")

    def cmd_root(self, args: argparse.Namespace) -> int:
        if args.count is not None:
            tree = MerkleTree.from_count(args.count)
            source = f"count={args.count}"
        else:
            tree = MerkleTree.from_csv(args.csv)
            source = f"csv={args.csv}"

        self._write_or_print(json.dumps(tree.to_json(), indent=2), args.out)

        if not args.quiet:
            root_hex = (tree.root_hash or tree.empty_root()).hex()
            self._show_tree(tree)
            print(f"source : {source}")
            print(f"leaves : {len(tree)}")
            print(f"height : {tree.height}")
            print(f"root   : {root_hex}")
            if args.out:
                print(f"written: {args.out}")
        return 0

    def cmd_prove(self, args: argparse.Namespace) -> int:
        tree = self._load_tree(args.tree)
        proof = Proof.build(tree, args.index)
        
        self._write_or_print(proof.to_json_str(), args.out)
        
        if not args.quiet:
            self._show_proof(proof)
            if args.out:
                print(f"written: {args.out}")
        return 0

    def cmd_verify(self, args: argparse.Namespace) -> int:
        tree = self._load_tree(args.tree)
        proof = self._load_proof(args.proof)
        leaf = self._parse_leaf(args.leaf)
        root = tree.root_hash if tree.root_hash else tree.empty_root()
        ok = proof.verify(leaf, root)

        if not args.quiet:
            print(f"leaf_index : {proof.leaf_index}")
            print(f"tree_size  : {proof.tree_size}")
            print(f"leaf       : {leaf.hex()}")
            print(f"expected   : {root.hex()}")
            print(f"result     : {'PASS' if ok else 'FAIL'}")
            
        return 0 if ok else 1

    @staticmethod
    def _load_tree(path: Path) -> MerkleTree:
        if not path.is_file():
            raise FileNotFoundError(f"tree file not found: {path}")
        return MerkleTree.from_json_str(path.read_text(encoding="utf-8"))

    @staticmethod
    def _load_proof(path: Path) -> Proof:
        if not path.is_file():
            raise FileNotFoundError(f"proof file not found: {path}")
        return Proof.from_json_str(path.read_text(encoding="utf-8"))

    @staticmethod
    def _write_or_print(text: str, out: Path | None) -> None:
        if out is None:
            print(text)
            return
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")

    @staticmethod
    def _parse_leaf(spec: str) -> bytes:
        if ":" not in spec:
            return spec.encode("utf-8")
        kind, _, value = spec.partition(":")
        if kind == "hex":
            return bytes.fromhex(value)
        if kind == "str":
            return value.encode("utf-8")
        if kind == "int":
            return int(value).to_bytes(8, "big")
        raise ValueError(f"--leaf: unknown prefix {kind!r}")

    @staticmethod
    def _show_tree(tree: MerkleTree) -> None:
        if len(tree) == 0:
            print("(empty tree)")
            return
        print()
        for lvl in range(tree.height - 1, -1, -1):
            label = "root" if lvl == tree.height - 1 else ("leaf" if lvl == 0 else f"L{lvl}")
            hashes = "  ".join(h.hex()[:6] for h in tree.nodes_at(lvl))
            print(f"  {label:>4}  {hashes}")
        print()

    @staticmethod
    def _show_proof(proof: Proof) -> None:
        print()
        print(f"  leaf_index: {proof.leaf_index}   tree_size: {proof.tree_size}   "
              f"steps: {len(proof.siblings)}")
        for i, step in enumerate(proof.siblings):
            print(f"  {i}: {step.side:>5}  {step.hash.hex()[:16]}...")
        print()

    @staticmethod
    def _error(exc: Exception) -> int:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    return MerkleTreeCLI(argv).run()