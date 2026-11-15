from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from utxo_ledger import KeyPair

from chainstate import (
    ChainState,
    DEFAULT_BITS,
    DEFAULT_REWARD,
    TargetUtil,
)
from chainstate.util import HEADER_SIZE


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REPORT_FILE = DATA_DIR / "mine_demo.json"


def bits_readable(bits: int) -> str:
    """Decode a compact target's implied difficulty for the report."""
    return f"0x{bits:08x}"


def main() -> None:
    print("=" * 60)
    print("MINER DEMO: Block header hex dump")
    print("=" * 60)

    miner = KeyPair()
    chain = ChainState(bits=DEFAULT_BITS, reward=DEFAULT_REWARD,
                       genesis_pubkey=miner.public_bytes)

    print(f"\nGenesis block hash: {chain.tip.hash}")
    print(f"Genesis bits:       {bits_readable(chain.tip.header.bits)}")

    # Mine 3 more blocks
    for _ in range(3):
        blk = chain.mine_block([], miner.public_bytes)
        chain.submit_block(blk)

    tip = chain.tip
    print(f"\nActive height:      {chain.height}")
    print(f"Tip block hash:     {tip.hash}")
    print(f"Cumulative work:    {chain.total_work()}")

    # Sanity: PoW holds
    target = TargetUtil.target_from_compact(tip.header.bits)
    assert tip.header.hash_int() <= target, "tip does not satisfy PoW"

    print(f"\nTip header hex dump ({HEADER_SIZE} bytes):")
    print("-" * 68)
    print(tip.header.hex_dump())
    print("-" * 68)

    print(f"\nHeader fields:")
    h = tip.header
    print(f"  version     = {h.version}")
    print(f"  prev_hash   = {h.prev_hash}")
    print(f"  merkle_root = {h.merkle_root}")
    print(f"  timestamp   = {h.timestamp}")
    print(f"  bits        = 0x{h.bits:08x}  ({TargetUtil.target_from_compact(h.bits)})")
    print(f"  nonce       = {h.nonce}")
    print(f"  hash        = {h.hash_hex()}")
    print(f"  hash_int    = {h.hash_int()}")
    print(f"  target      = {target}")
    print(f"  satisfies   = {h.hash_int() <= target}")

    # Persist
    DATA_DIR.mkdir(exist_ok=True)
    report = {
        "bits": h.bits,
        "hex_dump": tip.header.hex_dump(),
        "header_hex": tip.header.serialize().hex(),
        "hash": h.hash_hex(),
        "hash_int": h.hash_int(),
        "target": target,
        "height": chain.height,
        "cumulative_work": chain.total_work(),
        "fields": {
            "version": h.version,
            "prev_hash": h.prev_hash,
            "merkle_root": h.merkle_root,
            "timestamp": h.timestamp,
            "bits": h.bits,
            "nonce": h.nonce,
        },
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nReport saved:       {REPORT_FILE}")

    # Also save the full active chain for A6's later inspection
    chain_file = DATA_DIR / "mine_demo_chain.json"
    chain_data = {
        "height": chain.height,
        "total_work": chain.total_work(),
        "blocks": [blk.to_dict() for blk in chain.active_chain()],
    }
    chain_file.write_text(json.dumps(chain_data, indent=2) + "\n", encoding="utf-8")
    print(f"Chain saved:        {chain_file}")


if __name__ == "__main__":
    main()