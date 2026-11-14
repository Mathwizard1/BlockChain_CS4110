from __future__ import annotations

import functools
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


def _balance(name: str) -> int:
    return read_walletdata(Path("data") / name / "walletdata.bin")["balance_units"]


def _setup_payment(chain, amount: int = 1000):
    main(["keygen", "--name", "alice"])
    main(["keygen", "--name", "bob"])
    _fund("alice", 5_000_000)
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", str(amount)])
    return chain / "public" / "transactions" / "txn01"


@print_result
def test_receive_single_applies(chain, capsys):
    tx_dir = _setup_payment(chain, 1000)
    before = _balance("bob")
    rc = main(["receive", "--name", "bob", "--tx-dir", str(tx_dir)])
    assert rc == 0
    assert _balance("bob") == before + 1000
    assert "received +1000" in capsys.readouterr().out


@print_result
def test_receive_twice_does_not_double_apply(chain, capsys):
    tx_dir = _setup_payment(chain, 1000)
    main(["receive", "--name", "bob", "--tx-dir", str(tx_dir)])
    bal = _balance("bob")
    capsys.readouterr()
    main(["receive", "--name", "bob", "--tx-dir", str(tx_dir)])
    assert _balance("bob") == bal
    assert "already received" in capsys.readouterr().out


@print_result
def test_receive_tracks_applied_txns(chain):
    tx_dir = _setup_payment(chain, 1000)
    main(["receive", "--name", "bob", "--tx-dir", str(tx_dir)])
    state = read_walletdata(Path("data") / "bob" / "walletdata.bin")
    assert tx_dir.name in state["applied_txns"]


@print_result
def test_receive_all_applies_once(chain):
    _setup_payment(chain, 500)
    before = _balance("bob")
    rc = main(["receive", "--name", "bob", "--all"])
    assert rc == 0
    assert _balance("bob") == before + 500
    main(["receive", "--name", "bob", "--all"])
    assert _balance("bob") == before + 500


@print_result
def test_receive_all_multiple_txns(chain, capsys):
    main(["keygen", "--name", "alice"])
    main(["keygen", "--name", "bob"])
    _fund("alice", 5_000_000)
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "100"])
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "200"])
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "300"])
    before = _balance("bob")
    capsys.readouterr()
    assert main(["receive", "--name", "bob", "--all"]) == 0
    out = capsys.readouterr().out
    assert _balance("bob") == before + 600
    assert "received +100" in out
    assert "received +200" in out
    assert "received +300" in out


@print_result
def test_receive_ignores_tx_not_addressed_to_me(chain, capsys):
    main(["keygen", "--name", "alice"])
    main(["keygen", "--name", "bob"])
    main(["keygen", "--name", "carol"])
    _fund("alice", 5_000_000)
    main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "100"])
    tx_dir = chain / "public" / "transactions" / "txn01"
    before = _balance("carol")
    main(["receive", "--name", "carol", "--tx-dir", str(tx_dir)])
    assert _balance("carol") == before


@print_result
def test_receive_missing_tx_dir_exits_2(chain, capsys):
    main(["keygen", "--name", "bob"])
    assert main(["receive", "--name", "bob", "--tx-dir", str(chain / "nope")]) == 2


@print_result
def test_receive_missing_wallet_exits_2(chain):
    tx_dir = _setup_payment(chain)
    assert main(["receive", "--name", "ghost", "--tx-dir", str(tx_dir)]) == 2


@print_result
def test_receive_all_skips_in_flight_tx(chain, capsys):
    tx_dir = _setup_payment(chain, 500)
    (tx_dir / "sig.hex").unlink()  # simulate in-flight
    before = _balance("bob")
    assert main(["receive", "--name", "bob", "--all"]) == 0
    assert _balance("bob") == before


@print_result
def test_receive_rejects_tampered_amount(chain, capsys):
    tx_dir = _setup_payment(chain, 500)
    data = json.loads((tx_dir / "tx.json").read_text())
    data["amount_units"] = 999_999
    (tx_dir / "tx.json").write_text(json.dumps(data))
    before = _balance("bob")
    rc = main(["receive", "--name", "bob", "--tx-dir", str(tx_dir)])
    assert rc == 1
    assert _balance("bob") == before


@print_result
def test_receive_rejects_bad_signature(chain, capsys):
    tx_dir = _setup_payment(chain, 500)
    sig_path = tx_dir / "sig.hex"
    sig = bytearray(bytes.fromhex(sig_path.read_text().strip()))
    sig[0] ^= 0xFF
    sig_path.write_text(sig.hex())
    before = _balance("bob")
    rc = main(["receive", "--name", "bob", "--tx-dir", str(tx_dir)])
    assert rc == 1
    assert _balance("bob") == before


@print_result
def test_receive_persists_after_reload(chain):
    tx_dir = _setup_payment(chain, 500)
    main(["receive", "--name", "bob", "--tx-dir", str(tx_dir)])
    bal = _balance("bob")
    # simulate fresh process: reload state from disk
    state = read_walletdata(Path("data") / "bob" / "walletdata.bin")
    assert state["balance_units"] == bal
    assert "txn01" in state["applied_txns"]