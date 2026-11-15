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
)


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REPORT_FILE = DATA_DIR / "fork_demo.json"

EASY_BITS = 0x207FFFFF     # branch A
HARD_BITS = 0x1E7FFFFF     # branch B (harder → more work per block)


def _label_map(*block_lists):
    """
    Build a dict: coinbase_txid -> label.
    Accepts the genesis block plus each branch's block list.
    """
    labels: dict[str, str] = {}
    for tag, blocks in block_lists:
        for blk in blocks:
            cb = blk.transactions[0]
            labels[cb.txid()] = tag
    return labels


def _utxo_summary(chain, labels: dict[str, str]):
    """
    Human-readable UTXO set with an origin label per coin.
    """
    rows = []
    for po, out in chain.utxo.list_utxos():
        label = labels.get(po.txid, "external")
        rows.append({
            "label": label,
            "txid_short": po.txid[:12] + "…",
            "index": po.index,
            "value": out.value,
        })
    return rows


def _diagram(branch_blocks: dict[str, list], active_tip: str,
             genesis_hash: str) -> str:
    """
    Draw the branch tree:

        genesis <hash>
         ├── A1 <h>… ── A2 <h>… (stale)
         └── B1 <h>… (ACTIVE)
    """
    lines = [f"  genesis {genesis_hash[:10]}…"]
    names = list(branch_blocks.keys())
    for i, name in enumerate(names):
        prefix = "   └──" if i == len(names) - 1 else "   ├──"
        parts = []
        for height, blk in enumerate(branch_blocks[name], start=1):
            marker = " (ACTIVE)" if blk.hash == active_tip else " (stale)"
            parts.append(f"[{name}{height} {blk.hash[:8]}…{marker}]")
        lines.append(f"{prefix} " + " ── ".join(parts))
    return "\n".join(lines)


def main() -> None:
    print("=" * 60)
    print("FORK DEMO: competing branches, most-work rule, reorg")
    print("=" * 60)

    miner_a = KeyPair()
    miner_b = KeyPair()

    # Both branches share genesis by using the same genesis_pubkey.
    genesis_pubkey = miner_a.public_bytes

    def fresh_chain(bits):
        c = ChainState(bits=DEFAULT_BITS, reward=DEFAULT_REWARD,
                       genesis_pubkey=genesis_pubkey)
        c.bits = bits
        return c

    branch_a = fresh_chain(EASY_BITS)
    branch_b = fresh_chain(HARD_BITS)

    genesis_hash = branch_a.tip.hash
    assert genesis_hash == branch_b.tip.hash, \
        "genesis hash must match across branches"

    print(f"\nShared genesis: {genesis_hash}")

    # ---- Branch A: 2 easy blocks ----
    a_objs = []
    for i in range(2):
        blk = branch_a.mine_block([], miner_a.public_bytes)
        branch_a.submit_block(blk)
        a_objs.append(blk)
        print(f"  A{i + 1}: {blk.hash[:16]}…  height={branch_a.height} "
              f"cumwork={branch_a.total_work()}")

    # ---- Branch B: 1 hard block ----
    b_objs = []
    blk = branch_b.mine_block([], miner_b.public_bytes)
    branch_b.submit_block(blk)
    b_objs.append(blk)
    print(f"  B1: {blk.hash[:16]}…  height={branch_b.height} "
          f"cumwork={branch_b.total_work()}")

    print(f"\nBefore reorg:")
    print(f"  A: height={branch_a.height}  cumulative_work={branch_a.total_work()}")
    print(f"  B: height={branch_b.height}  cumulative_work={branch_b.total_work()}")

    # ---- Fresh node that has only seen branch A ----
    node = fresh_chain(EASY_BITS)
    for blk in a_objs:
        node.submit_block(blk)
    print(f"\nNode tip (before B):   {node.active_tip[:16]}…  "
          f"height={node.height}  cumwork={node.total_work()}")

    # Labels for the *before* UTXO state: genesis + A1 + A2
    labels_before = _label_map(
        ("genesis coinbase", [branch_a.blocks[genesis_hash].block]),
        ("A1 coinbase", [a_objs[0]]),
        ("A2 coinbase", [a_objs[1]]),
    )
    utxo_before = _utxo_summary(node, labels_before)
    work_a = node.total_work()

    # ---- Node receives branch B's hard block ----
    print(f"\nNode receives branch B's hard block...")
    became_tip = node.submit_block(b_objs[0])
    if not became_tip:
        raise RuntimeError("fork-choice failed: harder block did not become tip")

    # Labels for the *after* UTXO state: genesis + B1
    labels_after = _label_map(
        ("genesis coinbase", [branch_a.blocks[genesis_hash].block]),
        ("B1 coinbase", [b_objs[0]]),
    )
    utxo_after = _utxo_summary(node, labels_after)
    work_b = node.total_work()

    print(f"  accepted: {became_tip}")
    print(f"  node tip (after B):    {node.active_tip[:16]}…  "
          f"height={node.height}  cumwork={node.total_work()}")

    # ---- Branch diagram ----
    print(f"\nBranch diagram:")
    diagram = _diagram(
        {"A": a_objs, "B": b_objs},
        node.active_tip,
        genesis_hash,
    )
    print(diagram)

    # ---- Stale blocks ----
    print(f"\nStale blocks after reorg:")
    for blk in node.stale_blocks():
        print(f"  {blk.hash[:16]}…  height={node.blocks[blk.hash].height}")

    # ---- UTXO diff (labelled) ----
    print(f"\nUTXO BEFORE reorg ({len(utxo_before)} coin(s)):")
    for row in utxo_before:
        print(f"  {row['label']:<20s}  {row['txid_short']}:{row['index']}  "
              f"value={row['value']}")

    print(f"\nUTXO AFTER reorg ({len(utxo_after)} coin(s)):")
    for row in utxo_after:
        print(f"  {row['label']:<20s}  {row['txid_short']}:{row['index']}  "
              f"value={row['value']}")

    # ---- Work comparison ----
    print(f"\nWork comparison:")
    print(f"  A cumulative_work = {work_a}   (height={len(a_objs)}, easy bits)")
    print(f"  B cumulative_work = {work_b}   (height={len(b_objs)}, hard bits)")
    print(f"  B is heavier by   = {work_b - work_a}")
    print(f"  Winner: branch B (shorter but higher work)")

    # ---- Persist ----
    DATA_DIR.mkdir(exist_ok=True)
    report = {
        "genesis_hash": genesis_hash,
        "branches": {
            "A": {
                "bits": EASY_BITS,
                "height": len(a_objs),
                "cumulative_work": work_a,
                "blocks": [
                    {
                        "hash": blk.hash,
                        "height": node.blocks[blk.hash].height,
                        "status": node.blocks[blk.hash].status,
                    }
                    for blk in a_objs
                ],
            },
            "B": {
                "bits": HARD_BITS,
                "height": len(b_objs),
                "cumulative_work": work_b,
                "blocks": [
                    {
                        "hash": blk.hash,
                        "height": node.blocks[blk.hash].height,
                        "status": node.blocks[blk.hash].status,
                    }
                    for blk in b_objs
                ],
            },
        },
        "active_tip": node.active_tip,
        "utxo_before": utxo_before,
        "utxo_after": utxo_after,
        "diagram": diagram,
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nReport saved: {REPORT_FILE}")


if __name__ == "__main__":
    main()