from __future__ import annotations

import functools
import json

from wallet.cli import main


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
def test_keygen_creates_folder(chain):
    assert main(["keygen", "--name", "alice"]) == 0
    folder = chain / "data" / "alice"
    assert folder.is_dir()
    assert (folder / "privatekey.bin").exists()
    assert (folder / "publickey.txt").exists()
    assert (folder / "walletdata.bin").exists()
    assert (folder / "privatekey.bin.WARNING").exists()


@print_result
def test_keygen_twice_exits_2(chain, capsys):
    main(["keygen", "--name", "alice"])
    rc = main(["keygen", "--name", "alice"])
    assert rc == 2
    assert "already exists" in capsys.readouterr().err


@print_result
def test_keygen_prints_warning_to_stderr(chain, capsys):
    main(["keygen", "--name", "alice"])
    err = capsys.readouterr().err
    assert "TEST-ONLY" in err
    assert "course-testnet" in err


@print_result
def test_keygen_writes_initial_zero_balance(chain):
    main(["keygen", "--name", "alice"])
    state = json.loads((chain / "data" / "alice" / "walletdata.bin").read_text())
    assert state["balance_units"] == 0
    assert state["next_nonce"] == 0
    assert state["applied_txns"] == []
    assert state["name"] == "alice"


@print_result
def test_address_command_prints_address(chain, capsys):
    main(["keygen", "--name", "alice"])
    capsys.readouterr()
    assert main(["address", "--name", "alice"]) == 0
    out = capsys.readouterr().out.strip()
    assert len(out) > 20


@print_result
def test_address_missing_wallet_exits_2(chain, capsys):
    assert main(["address", "--name", "ghost"]) == 2
    assert "not found" in capsys.readouterr().err


@print_result
def test_address_is_stable_across_calls(chain, capsys):
    main(["keygen", "--name", "alice"])
    capsys.readouterr()
    main(["address", "--name", "alice"])
    a = capsys.readouterr().out.strip()
    main(["address", "--name", "alice"])
    b = capsys.readouterr().out.strip()
    assert a == b


@print_result
def test_two_wallets_have_different_addresses(chain, capsys):
    main(["keygen", "--name", "alice"])
    main(["keygen", "--name", "bob"])
    capsys.readouterr()
    main(["address", "--name", "alice"])
    a = capsys.readouterr().out.strip()
    main(["address", "--name", "bob"])
    b = capsys.readouterr().out.strip()
    assert a != b