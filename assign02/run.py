import os
import subprocess
import sys
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def run_cli(*args: str):
    """Invoke the merkletree CLI and print its output."""
    print(f"\n$ merkletree {' '.join(args)}")
    cmd = [sys.executable, "-m", "merkletree", *args]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    
    if res.stdout.strip():
        print(res.stdout.strip())
    if res.stderr.strip():
        print(f"[stderr] {res.stderr.strip()}")


def profile_task(name: str, *args: str):
    """Runs a CLI command, times it, and prints the execution time."""
    cmd = [sys.executable, "-m", "merkletree", *args]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    
    start = time.perf_counter()
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    elapsed = time.perf_counter() - start
    
    if res.returncode != 0:
        print(f"  [{name}] FAILED: {res.stderr.strip()}")
    else:
        print(f"  [{name}] took {elapsed:.4f} seconds")
    return elapsed


def main() -> None:
    DATA.mkdir(exist_ok=True)
    
    # --- Setup Sample CSV ---
    csv_path = DATA / "txns.csv"
    csv_path.write_text("Alice pays Bob 10\nBob pays Charlie 5\nCharlie pays Dave 2\nDave pays Alice 1\nAlice pays Eve 3\n", encoding="utf-8")

    print("\n" + "="*50)
    print("TASK 2: Construct root from 0, 1, odd, and even leaves")
    print("="*50)
    run_cli("root", "--count", "0", "--out", str(DATA / "tree_0.json"))
    run_cli("root", "--count", "1", "--out", str(DATA / "tree_1.json"))
    run_cli("root", "--count", "5", "--out", str(DATA / "tree_5.json"))
    run_cli("root", "--csv", str(csv_path), "--out", str(DATA / "tree_csv.json"))

    print("\n" + "="*50)
    print("TASK 3 & 4: Generate proof and verify")
    print("="*50)
    run_cli("prove", "--tree", str(DATA / "tree_5.json"), "--index", "2", "--out", str(DATA / "proof.json"))
    run_cli("verify", "--tree", str(DATA / "tree_5.json"), "--proof", str(DATA / "proof.json"), "--leaf", "int:2")
    run_cli("verify", "--tree", str(DATA / "tree_5.json"), "--proof", str(DATA / "proof.json"), "--leaf", "int:3")

    print("\n" + "="*50)
    print("TASK 5: Malformed Proofs (Rejections)")
    print("="*50)
    
    bad_proof = DATA / "bad_proof.json"
    
    # 1. Bad hex
    payload = json.loads((DATA / "proof.json").read_text())
    payload["siblings"][0]["hash"] = "zzzzzz"
    bad_proof.write_text(json.dumps(payload), encoding="utf-8")
    run_cli("verify", "--tree", str(DATA / "tree_5.json"), "--proof", str(bad_proof), "--leaf", "int:2")

    # 2. Invalid direction
    payload = json.loads((DATA / "proof.json").read_text())
    payload["siblings"][0]["side"] = "up"
    bad_proof.write_text(json.dumps(payload), encoding="utf-8")
    run_cli("verify", "--tree", str(DATA / "tree_5.json"), "--proof", str(bad_proof), "--leaf", "int:2")

    # 3. Unnecessarily long
    payload = json.loads((DATA / "proof.json").read_text())
    payload["siblings"].append({"side": "left", "hash": "00"*32})
    bad_proof.write_text(json.dumps(payload), encoding="utf-8")
    run_cli("verify", "--tree", str(DATA / "tree_5.json"), "--proof", str(bad_proof), "--leaf", "int:2")

    print("\n" + "="*50)
    print("TASK 6: Performance Report (8, 1024, 100,000 leaves)")
    print("="*50)
    
    # 8 leaves
    print("\n[8 Leaves]")
    profile_task("Construction (8)", "root", "--count", "8", "--out", str(DATA / "tree_8.json"), "--quiet")
    profile_task("Proof Gen (8)", "prove", "--tree", str(DATA / "tree_8.json"), "--index", "7", "--out", str(DATA / "proof_8.json"), "--quiet")
    proof_8_size = (DATA / "proof_8.json").stat().st_size
    print(f"  Proof Size: {proof_8_size} bytes")

    # 1024 leaves
    print("\n[1,024 Leaves]")
    profile_task("Construction (1024)", "root", "--count", "1024", "--out", str(DATA / "tree_1024.json"), "--quiet")
    profile_task("Proof Gen (1024)", "prove", "--tree", str(DATA / "tree_1024.json"), "--index", "1023", "--out", str(DATA / "proof_1024.json"), "--quiet")
    proof_1024_size = (DATA / "proof_1024.json").stat().st_size
    print(f"  Proof Size: {proof_1024_size} bytes")

    # 100,000 leaves
    print("\n[100,000 Leaves]")
    profile_task("Construction (100k)", "root", "--count", "100000", "--out", str(DATA / "tree_100k.json"), "--quiet")
    profile_task("Proof Gen (100k)", "prove", "--tree", str(DATA / "tree_100k.json"), "--index", "99999", "--out", str(DATA / "proof_100k.json"), "--quiet")
    proof_100k_size = (DATA / "proof_100k.json").stat().st_size
    print(f"  Proof Size: {proof_100k_size} bytes")

    print("\n" + "="*50)
    print("Verifying the 100k proof to ensure correctness...")
    run_cli("verify", "--tree", str(DATA / "tree_100k.json"), "--proof", str(DATA / "proof_100k.json"), "--leaf", "int:99999")
    print("\nDone. Check the 'data/' folder for all generated JSON files.")


if __name__ == "__main__":
    main()