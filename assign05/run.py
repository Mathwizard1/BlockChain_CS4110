from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
DATA = ROOT / "data"
REPORT_FILE = DATA / "report.json"


def fail(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def run(script: str) -> None:
    path = SCRIPTS / script
    if not path.exists():
        fail(f"missing {path}")
    print()
    result = subprocess.run([sys.executable, str(path)], cwd=ROOT)
    if result.returncode != 0:
        fail(f"{script} exited with code {result.returncode}")


def aggregate() -> None:
    mine = DATA / "mine_demo.json"
    fork = DATA / "fork_demo.json"
    bench = DATA / "benchmark.json"
    report: dict = {}
    if mine.exists():
        report["mine"] = json.loads(mine.read_text(encoding="utf-8"))
    if fork.exists():
        report["fork"] = json.loads(fork.read_text(encoding="utf-8"))
    if bench.exists():
        report["benchmark"] = json.loads(bench.read_text(encoding="utf-8"))
    REPORT_FILE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nCombined report saved: {REPORT_FILE}")


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("all", "mine"):
        run("mine_demo.py")
    if which in ("all", "fork"):
        run("fork_demo.py")
    if which in ("all", "bench"):
        run("benchmark.py")
    if which == "all":
        aggregate()


if __name__ == "__main__":
    main()