"""Install merkletree (editable) and its test dependencies into the active venv."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def fail(msg: str):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def run(*args: str) -> None:
    print(f"==> {' '.join(args)}")
    result = subprocess.run([sys.executable, *args], cwd=ROOT)
    if result.returncode != 0:
        fail(f"command failed with exit code {result.returncode}")


def main() -> None:
    # ---- must be inside a venv --------------------------------------------
    if sys.prefix == sys.base_prefix:
        fail(
            "no active virtual environment.\n"
            "       create + activate one first, e.g.:\n"
            "         python -m venv .venv\n"
            "         .venv\\Scripts\\activate    (Windows)\n"
            "         source .venv/bin/activate  (Linux/macOS)"
        )

    # ---- expected project files -------------------------------------------
    for name in ("pyproject.toml", "requirements.txt", "src", "tests"):
        if not (ROOT / name).exists():
            fail(f"expected '{name}' next to install.py")

    print(f"==> using interpreter: {sys.executable}")

    run("-m", "pip", "install", "-r", "requirements.txt")
    run("-m", "pip", "install", "-e", ".")

    # ---- verify -----------------------------------------------------------
    code = "import merkletree; print('ok:', merkletree.__file__)"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT)
    if result.returncode != 0:
        fail("merkletree failed to import after install")

    print("\ndone. run: python test.py")


if __name__ == "__main__":
    main()