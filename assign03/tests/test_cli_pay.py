from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path

from wallet.cli import main
from wallet.util import read_walletdata, write_walletdata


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


def _fund(wallet_name: str, amount: int) -> None:
    p = Path("data") / wallet_name / "walletdata.bin"
    state = read_walletdata(p)
    state["balance_units"] = amount
    write_walletdata(p, state)


def _setup_two_wallets() -> None:
    assert main(["keygen", "--name", "alice"]) == 0
    assert main(["keygen", "--name", "bob"]) == 0
    _fund("alice", 5_000_000)


def _wallet_address(name: str) -> str:
    return read_walletdata(Path("data") / name / "walletdata.bin")["address"]


@print_result
def test_pay_happy_path(chain, capsys):
    _setup_two_wallets()
    capsys.readouterr()
    rc = main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1250000"])
    assert rc == 0
    tx_dir = chain / "public" / "transactions" / "txn01"
    assert (tx_dir / "tx.json").exists()
    assert (tx_dir / "sig.hex").exists()


@print_result
def test_pay_writes_canonical_tx_json(chain):
    _setup_two_wallets()
    alice_addr = _wallet_address("alice")
    bob_addr = _wallet_address("bob")
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1250000"])
    raw = (chain / "public" / "transactions" / "txn01" / "tx.json").read_bytes()
    empty_hash = hashlib.sha256(b"").hexdigest()
    expected = (
        '{"amount_units":1250000,'
        f'"memo_hash":"{empty_hash}",'
        '"network_id":"course-testnet",'
        '"nonce":0,'
        f'"recipient":"{bob_addr}",'
        f'"sender":"{alice_addr}",'
        '"version":1}'
    ).encode("utf-8")
    assert raw == expected


@print_result
def test_pay_writes_version_file(chain):
    _setup_two_wallets()
    assert not (chain / "data" / "version.txt").exists()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1"])
    assert (chain / "data" / "version.txt").read_text().strip() == "1"


@print_result
def test_pay_increments_nonce_and_version(chain):
    _setup_two_wallets()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "100"])
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "100"])
    assert (chain / "data" / "version.txt").read_text().strip() == "2"
    tx1 = json.loads((chain / "public" / "transactions" / "txn01" / "tx.json").read_text())
    tx2 = json.loads((chain / "public" / "transactions" / "txn02" / "tx.json").read_text())
    assert tx1["nonce"] == 0
    assert tx2["nonce"] == 1


@print_result
def test_pay_debits_sender_balance(chain):
    _setup_two_wallets()
    before = read_walletdata(Path("data") / "alice" / "walletdata.bin")["balance_units"]
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1000"])
    after = read_walletdata(Path("data") / "alice" / "walletdata.bin")["balance_units"]
    assert after == before - 1000


@print_result
def test_pay_insufficient_balance_exits_2(chain, capsys):
    _setup_two_wallets()
    rc = main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "999999999"])
    assert rc == 2
    assert "insufficient" in capsys.readouterr().err


@print_result
def test_pay_zero_amount_exits_2(chain):
    _setup_two_wallets()
    assert main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "0"]) == 2


@print_result
def test_pay_negative_amount_exits_2(chain):
    _setup_two_wallets()
    assert main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "-1"]) == 2


@print_result
def test_pay_missing_sender_exits_2(chain):
    assert main(["keygen", "--name", "bob"]) == 0
    assert main(["pay", "--sender", "ghost", "--recipient", "bob", "--amount", "1"]) == 2


@print_result
def test_pay_missing_recipient_exits_2(chain):
    assert main(["keygen", "--name", "alice"]) == 0
    _fund("alice", 1000)
    assert main(["pay", "--sender", "alice", "--recipient", "ghost", "--amount", "1"]) == 2


@print_result
def test_pay_publishes_sender_pubkey(chain):
    _setup_two_wallets()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1"])
    assert (chain / "public" / "alice_publickey.txt").exists()
    assert not (chain / "public" / "bob_publickey.txt").exists()


@print_result
def test_pay_publishes_only_once(chain):
    _setup_two_wallets()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1"])
    first = (chain / "public" / "alice_publickey.txt").read_text()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1"])
    second = (chain / "public" / "alice_publickey.txt").read_text()
    assert first == second


@print_result
def test_pay_memo_hash_default_is_sha256_empty(chain):
    _setup_two_wallets()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1"])
    tx = json.loads((chain / "public" / "transactions" / "txn01" / "tx.json").read_text())
    assert tx["memo_hash"] == hashlib.sha256(b"").hexdigest()


@print_result
def test_pay_with_memo_changes_hash(chain):
    _setup_two_wallets()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1", "--memo", "hi"])
    tx = json.loads((chain / "public" / "transactions" / "txn01" / "tx.json").read_text())
    assert tx["memo_hash"] == hashlib.sha256(b"hi").hexdigest()


@print_result
def test_pay_different_memos_different_hashes(chain):
    _setup_two_wallets()
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1", "--memo", "a"])
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "1", "--memo", "b"])
    t1 = json.loads((chain / "public" / "transactions" / "txn01" / "tx.json").read_text())
    t2 = json.loads((chain / "public" / "transactions" / "txn02" / "tx.json").read_text())
    assert t1["memo_hash"] != t2["memo_hash"]