import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ecdsa import SECP256k1


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PUBLIC = ROOT / "public"


def run_cli(*args: str) -> int:
    print(f"\n$ wallet {' '.join(args)}")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    res = subprocess.run(
        [sys.executable, "-m", "wallet", *args],
        capture_output=True, text=True, env=env,
    )
    if res.stdout.strip():
        print(res.stdout.strip())
    if res.stderr.strip():
        print(f"[stderr] {res.stderr.strip()}")
    print(f"[exit] {res.returncode}")
    return res.returncode


def read_walletdata(name: str) -> dict:
    return json.loads((DATA / name / "walletdata.bin").read_text())


def set_balance(name: str, amount: int) -> None:
    """Demo-only: seed a wallet's balance so pay has funds (no faucet command)."""
    p = DATA / name / "walletdata.bin"
    state = json.loads(p.read_text())
    state["balance_units"] = amount
    p.write_text(json.dumps(state, separators=(",", ":")))


def main() -> None:
    DATA.mkdir(exist_ok=True)
    PUBLIC.mkdir(exist_ok=True)

    # ---- 1. Generate three wallets ----
    run_cli("keygen", "--name", "alice")
    run_cli("keygen", "--name", "bob")
    run_cli("keygen", "--name", "carol")

    # ---- 2. Show files on disk + the private-key warning ----
    for name in ("alice", "bob", "carol"):
        folder = DATA / name
        print(f"\n[{name}] files: {sorted(f.name for f in folder.iterdir())}")
    print("\nalice privatekey.bin.WARNING:")
    print((DATA / "alice" / "privatekey.bin.WARNING").read_text().strip())

    # ---- 3. Derive and show addresses ----
    run_cli("address", "--name", "alice")
    run_cli("address", "--name", "bob")
    run_cli("address", "--name", "carol")

    # ---- 4. Alice pays Bob, then Alice pays Carol ----
    set_balance("alice", 5_000_000)
    run_cli("pay", "--sender", "alice", "--recipient", "bob",
            "--amount", "1250000", "--memo", "invoice-001")
    run_cli("pay", "--sender", "alice", "--recipient", "carol",
            "--amount", "50000")

    tx1 = PUBLIC / "transactions" / "txn01"
    tx2 = PUBLIC / "transactions" / "txn02"
    print("\ntxn01/tx.json bytes:")
    print((tx1 / "tx.json").read_bytes())
    print("\ntxn01/tx.json decoded:")
    print(json.dumps(json.loads((tx1 / "tx.json").read_text()), indent=2))
    print("\ntxn01/sig.hex:")
    print((tx1 / "sig.hex").read_text().strip())

    # ---- 5. Bob receives both payments ----
    run_cli("receive", "--name", "bob", "--tx-dir", str(tx1))
    print(f"bob balance: {read_walletdata('bob')['balance_units']}")
    run_cli("receive", "--name", "carol", "--all")
    print(f"carol balance: {read_walletdata('carol')['balance_units']}")

    # ---- 6. Third-party verification using only public data ----
    print("\nThird-party verify: only txNN/ + public/ are used.")
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))

    # ---- 7. Rejections ----
    print("\nRejection: changed amount")
    orig = (tx1 / "tx.json").read_bytes()
    d = json.loads(orig); d["amount_units"] += 1
    (tx1 / "tx.json").write_text(json.dumps(d))
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))
    (tx1 / "tx.json").write_bytes(orig)

    print("\nRejection: wrong network")
    d = json.loads(orig); d["network_id"] = "mainnet"
    (tx1 / "tx.json").write_text(json.dumps(d))
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))
    (tx1 / "tx.json").write_bytes(orig)

    print("\nRejection: wrong signer (verify against bob's pubkey)")
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(DATA / "bob" / "publickey.txt"))

    print("\nRejection: replayed nonce (receive txn01 twice)")
    run_cli("receive", "--name", "bob", "--tx-dir", str(tx1))
    print(f"bob balance after double-receive: {read_walletdata('bob')['balance_units']}")

    print("\nRejection: malformed address")
    d = json.loads(orig); d["recipient"] = "0OIl-not-base58"
    (tx1 / "tx.json").write_text(json.dumps(d))
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))
    (tx1 / "tx.json").write_bytes(orig)

    print("\nRejection: invalid checksum")
    d = json.loads(orig); a = d["recipient"]
    d["recipient"] = a[:-1] + ("1" if a[-1] != "1" else "2")
    (tx1 / "tx.json").write_text(json.dumps(d))
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))
    (tx1 / "tx.json").write_bytes(orig)

    print("\nRejection: non-canonical (high-S) signature")
    n = SECP256k1.order
    sig_path = tx1 / "sig.hex"
    sig_hex = sig_path.read_text().strip()
    sig = bytes.fromhex(sig_hex)
    s = int.from_bytes(sig[32:], "big")
    sig_path.write_text((sig[:32] + (n - s).to_bytes(32, "big")).hex())
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))
    sig_path.write_text(sig_hex)

    # ---- 8. Acceptance: same transaction, different JSON formatting ----
    print("\nAcceptance: reformatted JSON (indent + reversed key order) still verifies")
    d = json.loads(orig)
    (tx1 / "tx.json").write_text(json.dumps(dict(reversed(list(d.items()))), indent=2))
    print((tx1 / "tx.json").read_bytes())
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))
    (tx1 / "tx.json").write_bytes(orig)

    # ---- 9. Acceptance: verify with only public data ----
    print("\nAcceptance: data/alice moved away, verify still succeeds with public data only")
    backup = ROOT / "_alice_backup"
    shutil.move(str(DATA / "alice"), str(backup))
    run_cli("verify", "--tx-dir", str(tx1),
            "--public-key", str(PUBLIC / "alice_publickey.txt"))
    shutil.move(str(backup), str(DATA / "alice"))

    print("\nDone.")


if __name__ == "__main__":
    main()