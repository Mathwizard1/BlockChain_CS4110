"""Run the merkletree test suite. Any extra args are passed through to pytest."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> None:
    # Inject -s to disable output capturing so our print() statements show up.
    cmd = [sys.executable, "-m", "pytest", "-s", *sys.argv[1:]]
    result = subprocess.run(cmd, cwd=ROOT)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()