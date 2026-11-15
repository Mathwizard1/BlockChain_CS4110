from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from utxo_ledger import KeyPair

from chainstate import Miner, TargetUtil


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REPORT_FILE = DATA_DIR / "benchmark.json"

BITS_LIST = [
    0x207FFFFF,   # ~2 expected attempts
    0x1F7FFFFF,   # ~256 expected attempts
    0x1F0FFFFF,   # ~65536 expected attempts
]


def main() -> None:
    print("=" * 60)
    print("BENCHMARK: hashrate & expected vs observed attempts")
    print("=" * 60)

    miner = KeyPair()
    stats = Miner.benchmark(BITS_LIST, miner.public_bytes)

    print(f"\n{'bits':>10}  {'target':>22}  {'expected':>12}  "
          f"{'observed':>10}  {'ratio':>7}  {'hash/s':>10}")
    print("-" * 82)

    rows = []
    for s in stats:
        target = TargetUtil.target_from_compact(s.bits)
        ratio = s.attempts / s.expected_attempts
        print(f"  0x{s.bits:08x}  {target:>22}  {s.expected_attempts:>12.1f}  "
              f"{s.attempts:>10}  {ratio:>7.2f}  {s.hashrate:>10.0f}")
        rows.append({
            "bits": s.bits,
            "bits_hex": f"0x{s.bits:08x}",
            "target": target,
            "expected_attempts": s.expected_attempts,
            "observed_attempts": s.attempts,
            "ratio_observed_over_expected": ratio,
            "elapsed_s": s.elapsed,
            "hashes_per_second": s.hashrate,
        })

    print("\nReading the table:")
    print("  'expected' is 2^256 / (target+1): the theoretical mean attempt count.")
    print("  'observed' is how many nonces Miner.mine actually tried for that header.")
    print("  'ratio' ≈ 1 on average")
    print("  so ratios in [0.1, 10] are normal for one trial.")

    DATA_DIR.mkdir(exist_ok=True)
    REPORT_FILE.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(f"\nReport saved: {REPORT_FILE}")


if __name__ == "__main__":
    main()