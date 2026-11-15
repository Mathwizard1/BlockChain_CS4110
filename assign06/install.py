"""Install utxo-ledger (editable), chainstate (editable) then blockchain (editable).

Editable installs of utxo-ledger and chainstate needed.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UTXO_LEDGER_ROOT = (ROOT.parent / "assign04").resolve()
CHAINSTATE_ROOT = (ROOT.parent / "assign05").resolve()


def fail(msg: str):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def run(*args: str, cwd: Path = ROOT) -> None:
    print(f"==> {' '.join(args)}")
    result = subprocess.run([sys.executable, *args], cwd=cwd)
    if result.returncode != 0:
        fail(f"command failed with exit code {result.returncode}")


def main() -> None:
    # ---- must be inside a venv --------------------------------------------
    if sys.prefix == sys.base_prefix:
        fail(
            "no active virtual environment.\n"
            "      create + activate one first, e.g.:\n"
            "        python -m venv .venv\n"
            "        .venv\\Scripts\\activate    (Windows)\n"
            "        source .venv/bin/activate  (Linux/macOS)"
        )

    # ---- expected project files -------------------------------------------
    for name in ("pyproject.toml", "requirements.txt", "src/blockchain", "tests", "run.py"):
        if not (ROOT / name).exists():
            fail(f"expected '{name}' next to install.py")

    # ---- utxo_ledger and chainstate must exist and be installable ---------
    if not (UTXO_LEDGER_ROOT / "pyproject.toml").exists():
        fail(f"expected utxo_ledger project at {UTXO_LEDGER_ROOT}")
    if not (CHAINSTATE_ROOT / "pyproject.toml").exists():
        fail(f"expected chainstate project at {CHAINSTATE_ROOT}")

    print(f"==> using interpreter: {sys.executable}")

    # ---- 1) install utxo_ledger editable ----------------------------------
    run("-m", "pip", "install", "-e", str(UTXO_LEDGER_ROOT), cwd=ROOT)

    # ---- 2) install chainstate editable -----------------------------------
    run("-m", "pip", "install", "-e", str(CHAINSTATE_ROOT), cwd=ROOT)

    # ---- 3) install this project's deps + this project editable -----------
    run("-m", "pip", "install", "-r", "requirements.txt")
    run("-m", "pip", "install", "-e", ".")

    # ---- verify -----------------------------------------------------------
    code = (
        "import utxo_ledger, chainstate, blockchain; "
        "from utxo_ledger import ("
        "    UTXOLedger, Transaction, TxInput, TxOutput, PrevOutput, "
        "    P2PKH, KeyPair, "
        "); "
        "from chainstate import ("
        "    ChainState, Block, BlockHeader, Coinbase, Miner, "
        "    TargetUtil, ValidationError, "
        "); "
        "from blockchain import ("
        "    Node, SubmitOutcome, Mempool, MempoolEntry, Verdict, AddResult, "
        "    Peer, PeerScore, TokenBucket, "
        "); "
        "print('utxo_ledger:', utxo_ledger.__file__); "
        "print('chainstate :', chainstate.__file__); "
        "print('blockchain :', blockchain.__file__)"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT)
    if result.returncode != 0:
        fail("blockchain package failed to import after install")

    print("\ndone. run: python test.py")


if __name__ == "__main__":
    main()