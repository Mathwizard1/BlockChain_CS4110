"""Install utxo-ledger (editable) then chainstate (editable) into the active venv.

Editable install of utxo-ledger needed.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UTXO_LEDGER_ROOT = (ROOT.parent / "assign04").resolve()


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
    for name in ("pyproject.toml", "requirements.txt", "src/chainstate", "tests"):
        if not (ROOT / name).exists():
            fail(f"expected '{name}' next to install.py")

    # ---- utxo_ledger must exist and be installable -------------------
    if not (UTXO_LEDGER_ROOT / "pyproject.toml").exists():
        fail(f"expected utxo_ledger project at {UTXO_LEDGER_ROOT}")

    print(f"==> using interpreter: {sys.executable}")

    # ---- 1) install utxo_ledger editable ----------------------
    run("-m", "pip", "install", "-e", str(UTXO_LEDGER_ROOT), cwd=ROOT)

    # ---- 2) install this project's deps + this project editable ----------
    run("-m", "pip", "install", "-r", "requirements.txt")
    run("-m", "pip", "install", "-e", ".")

    # ---- verify ----------------------------------------------------------
    code = (
        "import utxo_ledger, chainstate; "
        "from utxo_ledger import ("
        "    UTXOLedger, Transaction, TxInput, TxOutput, PrevOutput, "
        "    P2PKH, KeyPair, "
        "); "
        "from chainstate import ("
        "    ChainState, Block, BlockHeader, Coinbase, Miner, "
        "    TargetUtil, ValidationError, "
        "); "
        "print('utxo_ledger:', utxo_ledger.__file__); "
        "print('chainstate :', chainstate.__file__)"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT)
    if result.returncode != 0:
        fail("chainstate package failed to import after install")

    print("\ndone. run: python test.py")


if __name__ == "__main__":
    main()