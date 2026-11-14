import os
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def run_cli(*args: str):
    """Invoke the hashlab CLI and print its output."""
    print(f"\n$ hashlab {' '.join(args)}")
    cmd = [sys.executable, "-m", "hashlab", *args]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    
    if res.stdout.strip():
        print(res.stdout.strip())
    if res.stderr.strip():
        print(f"[stderr] {res.stderr.strip()}")


def main() -> None:
    DATA.mkdir(exist_ok=True)

    print("\n=== Task 1 & 2: text, hex, file modes + base64 ===")
    run_cli("text", "Alice pays Bob 10")
    run_cli("hex", "616263", "-b", "64")
    
    file_path = DATA / "hello.txt"
    file_path.write_bytes(b"hello")
    run_cli("file", str(file_path))

    print("\n=== Task 3: avalanche & compare ===")
    run_cli("avalanche", "--text", "Alice pays Bob 10", "--bit", "7")
    run_cli("compare", "--text", "Alice pays Bob 10", "--bit", "7")
    run_cli("compare", "--text", "Alice pays Bob 10")  # no bit flip (distance 0)

    print("\n=== Task 4: canonical-json ===")
    run_cli("canonical-json", '{"b": 2, "a": 1}')
    run_cli("canonical-json", '{"a": 1, "b": 2}')

    print("\n=== Task 5: visually similar inputs ===")
    run_cli("text", "line")
    run_cli("text", "line\n")
    
    nfc = unicodedata.normalize("NFC", "é")
    nfd = unicodedata.normalize("NFD", "é")
    run_cli("text", nfc)
    run_cli("text", nfd)
    
    run_cli("canonical-json", '{"x":1}')
    run_cli("canonical-json", '{"x":"1"}')

    print("\n=== Task 6: Large File (100 MB) ===")
    large_file = DATA / "large.bin"
    if not large_file.exists():
        print("\nCreating 100 MB file...")
        with open(large_file, "wb") as f:
            for _ in range(100):
                f.write(os.urandom(1024 * 1024))
    run_cli("file", str(large_file))

    print("\n=== Task 7: malformed hex ===")
    run_cli("hex", "zzz")

if __name__ == "__main__":
    main()