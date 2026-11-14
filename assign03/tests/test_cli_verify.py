from __future__ import annotations

import functools
import json
from pathlib import Path

from ecdsa import SECP256k1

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


def _setup(chain):
    assert main(["keygen", "--name", "alice"]) == 0
    assert main(["keygen", "--name", "bob"]) == 0
    _fund("alice", 5_000_000)
    assert main(["pay", "--sender", "alice", "--recipient", "bob", "--amount", "100"]) == 0
    return chain / "public" / "transactions" / "txn01", chain / "public" / "alice_publickey.txt"


@print_result
def test_verify_good_signature(chain, capsys):
    tx_dir, pub = _setup(chain)
    rc = main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)])
    assert rc == 0
    assert "OK" in capsys.readouterr().out


@print_result
def test_verify_changed_amount_fails(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    data["amount_units"] += 1
    (tx_dir / "tx.json").write_text(json.dumps(data))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 1


@print_result
def test_verify_changed_network_fails(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    data["network_id"] = "mainnet"
    (tx_dir / "tx.json").write_text(json.dumps(data))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 1


@print_result
def test_verify_changed_nonce_fails(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    data["nonce"] += 1
    (tx_dir / "tx.json").write_text(json.dumps(data))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 1


@print_result
def test_verify_changed_memo_hash_fails(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    data["memo_hash"] = "00" * 32
    (tx_dir / "tx.json").write_text(json.dumps(data))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 1


@print_result
def test_verify_wrong_signer_fails(chain):
    tx_dir, _ = _setup(chain)
    from wallet.wallet import Wallet
    bob_pub = chain / "bob_pub.txt"
    bob_pub.write_text(Wallet("bob")._keypair.public_bytes_uncompressed.hex())
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(bob_pub)]) == 1


@print_result
def test_verify_bad_signature_fails(chain):
    tx_dir, pub = _setup(chain)
    sig_path = tx_dir / "sig.hex"
    sig = bytearray(bytes.fromhex(sig_path.read_text().strip()))
    sig[0] ^= 0xFF
    sig_path.write_text(sig.hex())
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 1


@print_result
def test_verify_high_s_signature_fails(chain):
    tx_dir, pub = _setup(chain)
    sig_path = tx_dir / "sig.hex"
    sig = bytes.fromhex(sig_path.read_text().strip())
    n = SECP256k1.order
    s = int.from_bytes(sig[32:], "big")
    tampered = sig[:32] + (n - s).to_bytes(32, "big")
    sig_path.write_text(tampered.hex())
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 1


@print_result
def test_verify_truncated_signature_exits_2(chain):
    tx_dir, pub = _setup(chain)
    sig_path = tx_dir / "sig.hex"
    sig = bytes.fromhex(sig_path.read_text().strip())
    sig_path.write_text(sig[:10].hex())
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 1


@print_result
def test_verify_malformed_address_in_tx_exits_2(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    data["recipient"] = "0OIl"
    (tx_dir / "tx.json").write_text(json.dumps(data))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 2


@print_result
def test_verify_bad_checksum_address_in_tx_exits_2(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    addr = data["recipient"]
    data["recipient"] = addr[:-1] + ("1" if addr[-1] != "1" else "2")
    (tx_dir / "tx.json").write_text(json.dumps(data))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 2


@print_result
def test_verify_missing_tx_file_exits_2(chain):
    pub = chain / "public" / "alice_publickey.txt"
    pub.parent.mkdir(parents=True, exist_ok=True)
    pub.write_text("04" + "00" * 64)
    assert main(["verify", "--tx-dir", str(chain / "nope"), "--public-key", str(pub)]) == 2


@print_result
def test_verify_invalid_pubkey_hex_exits_2(chain):
    tx_dir, _ = _setup(chain)
    bad_pub = chain / "bad_pub.txt"
    bad_pub.write_text("zz")
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(bad_pub)]) == 2


@print_result
def test_verify_pubkey_wrong_length_exits_2(chain):
    tx_dir, _ = _setup(chain)
    short_pub = chain / "short_pub.txt"
    short_pub.write_text("04" + "00" * 32)  # 33 bytes, not 65
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(short_pub)]) == 2


@print_result
def test_verify_accepts_same_json_different_whitespace(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    reordered = dict(reversed(list(data.items())))
    (tx_dir / "tx.json").write_text(json.dumps(reordered, indent=2))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 0


@print_result
def test_verify_accepts_same_json_no_whitespace(chain):
    tx_dir, pub = _setup(chain)
    data = json.loads((tx_dir / "tx.json").read_text())
    (tx_dir / "tx.json").write_text(json.dumps(data, separators=(",", ":")))
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 0


@print_result
def test_verify_independent_of_original_wallet(chain):
    """Verification only needs public data — delete the sender's wallet folder and verify."""
    import shutil
    tx_dir, pub = _setup(chain)
    shutil.rmtree(chain / "data" / "alice")
    assert main(["verify", "--tx-dir", str(tx_dir), "--public-key", str(pub)]) == 0