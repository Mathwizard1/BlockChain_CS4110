from __future__ import annotations

import argparse
import json
import sys

from pathlib import Path

from .hashlab import Hashlab
from .util import hamming_distance, parse_json


class HashlabCLI:
    PROG = "hashlab"
    DESCRIPTION = "SHA-256 hashing with avalanche and canonical-JSON support."

    def __init__(self, argv: list[str] | None = None) -> None:
        self.argv = argv
        self.parser = self._build_parser()

    def run(self) -> int:
        args = self.parser.parse_args(self.argv)
        handler = getattr(self, f"cmd_{args.command.replace('-', '_')}")
        return handler(args)

    def _build_parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog=self.PROG,
            description=self.DESCRIPTION,
        )
        sub = parser.add_subparsers(dest="command", required=True)
        self._add_hash_like(sub, "text", "hash a literal string (UTF-8)")
        self._add_hash_like(sub, "hex", "hash a hex-encoded byte string")
        self._add_hash_like(sub, "file", "hash a file as a stream")
        self._add_hash_like(sub, "canonical-json", "hash the canonical JSON form")
        self._add_avalanche_parser(sub)
        self._add_compare_parser(sub)
        return parser

    def _add_hash_like(self, sub: argparse._SubParsersAction, name: str, help_text: str) -> None:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("input", help="the input to hash")
        p.add_argument(
            "-b", "--base",
            type=int,
            choices=Hashlab._VALID_BASES,
            default=16,
            help="digest display base (default: 16)",
        )

    def _add_avalanche_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("avalanche", help="flip one input bit and report the Hamming distance")
        src = p.add_mutually_exclusive_group(required=True)
        src.add_argument("--text", help="literal string input")
        src.add_argument("--hex", dest="hex_input", help="hex-encoded bytes")
        src.add_argument("--file", help="file path input")
        p.add_argument("--bit", type=int, required=True)
        p.add_argument("-b", "--base", type=int, choices=Hashlab._VALID_BASES, default=16)

    def _add_compare_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("compare", help="compare hashes with and without a flipped bit")
        src = p.add_mutually_exclusive_group(required=True)
        src.add_argument("--text", help="literal string input")
        src.add_argument("--hex", dest="hex_input", help="hex-encoded bytes")
        src.add_argument("--file", help="file path input")
        p.add_argument("--bit", type=int, help="optional bit to flip")

    def cmd_text(self, args: argparse.Namespace) -> int:
        print(repr(Hashlab.hash(args.input.encode("utf-8"), base=args.base)))
        return 0

    def cmd_hex(self, args: argparse.Namespace) -> int:
        try:
            data = self._parse_hex_bytes(args.input)
        except ValueError as exc:
            return self._error(exc)
        print(repr(Hashlab.hash(data, base=args.base)))
        return 0

    def cmd_file(self, args: argparse.Namespace) -> int:
        path = Path(args.input)
        if not path.is_file():
            return self._error(ValueError(f"not a file: {path}"))
        print(repr(Hashlab.file(path, base=args.base)))
        return 0

    def cmd_canonical_json(self, args: argparse.Namespace) -> int:
        try:
            payload = json.loads(args.input)
        except json.JSONDecodeError as exc:
            return self._error(ValueError(f"invalid JSON: {exc}"))
        print(repr(Hashlab.hash(parse_json(payload), base=args.base)))
        return 0

    def cmd_avalanche(self, args: argparse.Namespace) -> int:
        try:
            data = self._avalanche_input(args)
            flipped = Hashlab._flip_bit(data, args.bit)
        except ValueError as exc:
            return self._error(exc)

        original = Hashlab._hash(data)
        changed = Hashlab._hash(flipped)
        print(f"changed_bits_in_digest: {hamming_distance(original, changed)}")
        return 0

    def cmd_compare(self, args: argparse.Namespace) -> int:
        try:
            data = self._avalanche_input(args)
            if args.bit is not None:
                flipped = Hashlab._flip_bit(data, args.bit)
            else:
                flipped = data
        except ValueError as exc:
            return self._error(exc)

        original = Hashlab._hash(data)
        changed = Hashlab._hash(flipped)
        dist = hamming_distance(original, changed)
        
        print(f"original_sha256: {Hashlab.hash(data)}")
        if args.bit is not None:
            print(f"flipped_sha256:  {Hashlab.hash(flipped)}")
        print(f"hamming_distance: {dist}")
        return 0

    def _avalanche_input(self, args: argparse.Namespace) -> bytes:
        if args.text is not None:
            return args.text.encode("utf-8")
        if args.hex_input is not None:
            return self._parse_hex_bytes(args.hex_input)
        return Path(args.file).read_bytes()

    @staticmethod
    def _parse_hex_bytes(text: str) -> bytes:
        try:
            return bytes.fromhex(text)
        except ValueError as exc:
            raise ValueError(f"invalid hex: {text!r}") from exc

    @staticmethod
    def _error(exc: Exception) -> int:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    return HashlabCLI(argv).run()