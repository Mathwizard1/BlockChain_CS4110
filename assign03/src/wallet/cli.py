from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from .address import Address
from .transaction import Transaction
from .util import (
    DATA_FOLDER,
    NETWORK_ID,
    PUBLIC_FOLDER,
    TRANSACTIONS_FOLDER,
    WARNING_TEXT,
    atomic_write_bytes,
    atomic_write_text,
    parse_json,
    read_version,
    write_version,
)
from .wallet import Wallet


class WalletCLI:
    PROG = "wallet"
    DESCRIPTION = "Wallet CLI: Educational wallet for the course-testnet chain."

    def __init__(self, argv: list[str] | None = None) -> None:
        self.argv = argv
        self.parser = self._build_parser()

    def run(self) -> int:
        args = self.parser.parse_args(self.argv)
        handler = getattr(self, f"cmd_{args.command.replace('-', '_')}")
        return handler(args)

    # ---------- parser ----------

    def _build_parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(prog=self.PROG, description=self.DESCRIPTION)
        sub = parser.add_subparsers(dest="command", required=True)
        self._add_keygen_parser(sub)
        self._add_address_parser(sub)
        self._add_pay_parser(sub)
        self._add_verify_parser(sub)
        self._add_receive_parser(sub)
        return parser

    def _add_keygen_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("keygen", help="create a new wallet folder")
        p.add_argument("--name", required=True, help="wallet name (folder under data/)")

    def _add_address_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("address", help="print a wallet's Base58Check address")
        p.add_argument("--name", required=True)

    def _add_pay_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("pay", help="sign and publish a transaction")
        p.add_argument("--sender", required=True, help="sender wallet name")
        p.add_argument("--recipient", required=True, help="recipient wallet name")
        p.add_argument("--amount", required=True, type=int, help="smallest integer unit")
        p.add_argument("--memo", default=None, help="optional memo text (hashed, never stored)")

    def _add_verify_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("verify", help="verify a signed transaction folder")
        p.add_argument("--tx-dir", required=True, help="e.g. public/transactions/txn01")
        p.add_argument("--public-key", required=True, help="path to <name>_publickey.txt")

    def _add_receive_parser(self, sub: argparse._SubParsersAction) -> None:
        p = sub.add_parser("receive", help="apply a transaction to a wallet balance")
        p.add_argument("--name", required=True)
        group = p.add_mutually_exclusive_group(required=True)
        group.add_argument("--tx-dir", help="single transaction folder")
        group.add_argument("--all", action="store_true", help="scan all published transactions")

    # ---------- commands ----------

    def cmd_keygen(self, args: argparse.Namespace) -> int:
        try:
            w = Wallet(args.name)
            w.create()
        except FileExistsError as exc:
            return self._error(exc)
        print(f"wallet: {w.name}")
        print(f"address: {w.address}")
        print(WARNING_TEXT, file=sys.stderr)
        return 0

    def cmd_address(self, args: argparse.Namespace) -> int:
        try:
            w = self._load(args.name)
        except FileNotFoundError as exc:
            return self._error(exc)
        print(w.address)
        return 0

    def cmd_pay(self, args: argparse.Namespace) -> int:
        try:
            sender = self._load(args.sender)
            recipient = self._load(args.recipient)
        except FileNotFoundError as exc:
            return self._error(exc)

        if args.amount <= 0:
            return self._error(ValueError("amount must be positive"))

        try:
            Address.validate(recipient.address)
        except ValueError as exc:
            return self._error(exc)

        state = sender.load_state()
        if args.amount > state["balance_units"]:
            return self._error(ValueError(
                f"insufficient balance: have {state['balance_units']}, need {args.amount}"
            ))

        n = read_version(DATA_FOLDER) + 1
        tx = Transaction(
            version=1,
            network_id=NETWORK_ID,
            sender=sender.address,
            recipient=recipient.address,
            amount_units=args.amount,
            nonce=state["next_nonce"],
            memo_hash=sender.make_memo_hash(args.memo),
        )
        signature = sender.sign_tx(tx)

        # crash-safe write order: tx files -> walletdata.bin -> version.txt
        tx_folder = TRANSACTIONS_FOLDER / f"txn{n:02d}"
        tx_folder.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(tx_folder / "tx.json", parse_json({
            "version": tx.version,
            "network_id": tx.network_id,
            "sender": tx.sender,
            "recipient": tx.recipient,
            "amount_units": tx.amount_units,
            "nonce": tx.nonce,
            "memo_hash": tx.memo_hash,
        }))
        atomic_write_text(tx_folder / "sig.hex", signature.hex())

        self._publish_pubkey(sender)

        state["balance_units"] -= args.amount
        state["next_nonce"] += 1
        sender.save_state(state)

        write_version(DATA_FOLDER, n)

        print(f"txn: {tx_folder}")
        print(f"nonce: {tx.nonce}")
        print(f"amount_units: {tx.amount_units}")
        return 0

    def cmd_verify(self, args: argparse.Namespace) -> int:
        tx_dir = Path(args.tx_dir)
        pub_path = Path(args.public_key)
        try:
            tx = self._read_tx(tx_dir)
            sig = self._read_signature(tx_dir)
            pub = self._read_pubkey(pub_path)
        except (FileNotFoundError, ValueError) as exc:
            return self._error(exc)

        try:
            Address.validate(tx.sender)
            Address.validate(tx.recipient)
        except ValueError as exc:
            return self._error(exc)

        if tx.network_id != NETWORK_ID:
            print(f"FAIL: wrong network_id {tx.network_id!r}", file=sys.stderr)
            return 1

        derived = Address.from_public_key(pub)
        if derived != tx.sender:
            print("FAIL: wrong signer (pubkey does not derive to sender)", file=sys.stderr)
            return 1

        if not Wallet.verify_tx(tx, sig, pub):
            print("FAIL: signature invalid or non-canonical", file=sys.stderr)
            return 1

        print("OK: signature valid")
        return 0

    def cmd_receive(self, args: argparse.Namespace) -> int:
        try:
            wallet = self._load(args.name)
        except FileNotFoundError as exc:
            return self._error(exc)

        if args.all:
            return self._receive_all(wallet)
        return self._receive_one(wallet, Path(args.tx_dir))

    # ---------- receive internals ----------

    def _receive_one(self, wallet: Wallet, tx_dir: Path) -> int:
        try:
            tx = self._read_tx(tx_dir)
            sig = self._read_signature(tx_dir)
        except (FileNotFoundError, ValueError) as exc:
            return self._error(exc)
        outcome = self._apply(wallet, tx, sig, tx_dir.name)
        print(f"{tx_dir.name}: {outcome}")
        return 0 if outcome.startswith("received") else 1

    def _receive_all(self, wallet: Wallet) -> int:
        if not TRANSACTIONS_FOLDER.is_dir():
            return self._error(ValueError(f"no transactions folder: {TRANSACTIONS_FOLDER}"))
        for folder in sorted(TRANSACTIONS_FOLDER.iterdir()):
            if not folder.is_dir():
                continue
            if not (folder / "sig.hex").exists():
                print(f"{folder.name}: in flight (no sig.hex), skipped")
                continue
            try:
                tx = self._read_tx(folder)
                sig = self._read_signature(folder)
            except (FileNotFoundError, ValueError) as exc:
                print(f"{folder.name}: error: {exc}", file=sys.stderr)
                continue
            print(f"{folder.name}: {self._apply(wallet, tx, sig, folder.name)}")
        return 0

    def _apply(self, wallet: Wallet, tx: Transaction, sig: bytes, tx_id: str) -> str:
        state = wallet.load_state()
        if tx_id in state["applied_txns"]:
            return "already received"
        if tx.recipient != wallet.address:
            return "ignored (not addressed to this wallet)"
        if tx.network_id != NETWORK_ID:
            return "rejected (wrong network)"
        pub = self._find_sender_pubkey(tx.sender)
        if pub is None:
            return "rejected (sender pubkey not published)"
        if not Wallet.verify_tx(tx, sig, pub):
            return "rejected (invalid signature)"
        state["balance_units"] += tx.amount_units
        state["applied_txns"].append(tx_id)
        wallet.save_state(state)
        return f"received +{tx.amount_units}"

    def _find_sender_pubkey(self, sender_address: str) -> bytes | None:
        if not PUBLIC_FOLDER.is_dir():
            return None
        for p in PUBLIC_FOLDER.glob("*_publickey.txt"):
            try:
                pub = self._read_pubkey(p)
                if Address.from_public_key(pub) == sender_address:
                    return pub
            except Exception:
                continue
        return None

    # ---------- helpers ----------

    def _load(self, name: str) -> Wallet:
        w = Wallet(name)
        if not w.exists:
            raise FileNotFoundError(f"wallet not found: {name}")
        return w

    def _publish_pubkey(self, wallet: Wallet) -> None:
        PUBLIC_FOLDER.mkdir(parents=True, exist_ok=True)
        dest = PUBLIC_FOLDER / f"{wallet.name}_publickey.txt"
        if not dest.exists():
            shutil.copyfile(wallet.folder / "publickey.txt", dest)

    @staticmethod
    def _read_tx(tx_dir: Path) -> Transaction:
        raw = (tx_dir / "tx.json").read_bytes()
        return Transaction.from_dict(json.loads(raw.decode("utf-8")))

    @staticmethod
    def _read_signature(tx_dir: Path) -> bytes:
        text = (tx_dir / "sig.hex").read_text(encoding="utf-8").strip()
        try:
            return bytes.fromhex(text)
        except ValueError as exc:
            raise ValueError(f"signature is not hex: {exc}") from exc

    @staticmethod
    def _read_pubkey(path: Path) -> bytes:
        text = path.read_text(encoding="utf-8").strip()
        try:
            raw = bytes.fromhex(text)
        except ValueError as exc:
            raise ValueError(f"public key is not hex: {exc}") from exc
        if not raw.startswith(b"\x04") or len(raw) != 65:
            raise ValueError("public key is not a 65-byte uncompressed secp256k1 point")
        return raw

    @staticmethod
    def _error(exc: Exception) -> int:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    return WalletCLI(argv).run()