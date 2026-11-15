from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from utxo_ledger import KeyPair

from blockchain.blockchain import Node
from blockchain.transport import InMemoryTransport
from blockchain.util import configure_logging


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = DATA / "logs"
REPORTS = DATA / "reports"
REPORT_JSON = REPORTS / "convergence.json"
REPORT_TXT = REPORTS / "convergence.txt"


def banner(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


async def wait_until(predicate, *, timeout: float = 5.0, interval: float = 0.05) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return False


async def connect_ring(nodes: list[Node], latency_ms: float) -> dict[tuple[str, str], list[InMemoryTransport]]:
    pairs: dict[tuple[str, str], list[InMemoryTransport]] = {}
    n = len(nodes)
    for i in range(n):
        a, b = nodes[i], nodes[(i + 1) % n]
        ta, tb = InMemoryTransport.pair()
        ta.latency_ms = latency_ms
        tb.latency_ms = latency_ms
        asyncio.ensure_future(a.connect_via_transport(ta))
        asyncio.ensure_future(b.connect_via_transport(tb))
        pairs[(a.node_id, b.node_id)] = [ta, tb]
    deadline = asyncio.get_running_loop().time() + 5.0
    while asyncio.get_running_loop().time() < deadline:
        if all(len(n.peers) == 2 for n in nodes):
            return pairs
        await asyncio.sleep(0.05)
    raise TimeoutError("ring handshake did not complete")


async def bootstrap_coinbases(nodes: list[Node]) -> None:
    for node in nodes:
        await node.mine_block_now()
        await asyncio.sleep(0.5)
    ok = await wait_until(lambda: len({n.tip_hash() for n in nodes}) == 1, timeout=10.0)
    if not ok:
        raise RuntimeError("bootstrap: nodes failed to converge")


def snapshot(nodes: list[Node]) -> dict[str, dict]:
    return {
        n.node_id: {
            "height": n.tip_height(),
            "tip": n.tip_hash(),
            "total_work": n.total_work(),
            "active_chain": list(n.active_chain_hashes()),
            "stale_blocks": list(n.stale_block_hashes()),
            "mempool": sorted(n.mempool.txids()),
        }
        for n in nodes
    }


def set_partition(pairs: dict[tuple[str, str], list[InMemoryTransport]],
                  group_a: set[str], block: bool) -> None:
    for (a_id, b_id), transports in pairs.items():
        crossing = (a_id in group_a) != (b_id in group_a)
        if crossing:
            for t in transports:
                t.blocked = block


async def wait_for_convergence(nodes: list[Node], *, timeout: float = 10.0,
                               stable_rounds: int = 5) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    stable = 0
    last: tuple[str, ...] | None = None
    while loop.time() < deadline:
        current = tuple(sorted(n.tip_hash() for n in nodes))
        if len(set(current)) == 1 and last == current:
            stable += 1
            if stable >= stable_rounds:
                return True
        else:
            stable = 0
        last = current
        await asyncio.sleep(0.1)
    return False


def emit_task_map() -> None:
    banner("Assignment 6 — deliverables mapped to this run")
    rows = [
        ("Task 1: versioned messages (handshake, discovery, inv, getdata, tx, block, ping, error)",
         "protocol.py + handshake; verified in test_protocol.py, test_node_handshake.py"),
        ("Task 2: length-prefixed framing with max size",
         "transport.py StreamDecoder/encode_frame; verified in test_transport.py"),
        ("Task 3: mempool with validation, dedupe, fee-rate, expiry, conflict",
         "mempool.py; verified in test_mempool.py"),
        ("Task 4: inventory before full object relay",
         "blockchain.py _handle_inv/_handle_getdata/_announce_inv; verified in test_node_relay.py"),
        ("Task 5: rate limit, timeouts, malformed handling, peer scoring",
         "peer.py + blockchain.py _serve_peer/_ping_loop; verified in test_peer.py, test_rate_limit_and_malformed.py"),
        ("Task 6: latency, partition, reconnection, eventual convergence",
         "this run — see phases below"),
        ("Task 7: structured logs (node_id, peer_id, object_id, event, ts)",
         f"per-node JSON lines in {LOGS.relative_to(ROOT)}/; verified in test_util.py"),
    ]
    for task, where in rows:
        print(f"\n  {task}\n    -> {where}")


async def run_scenario() -> dict:
    banner("Setup: 5 nodes, ring topology, in-memory transport with 5ms latency")
    keys = [KeyPair() for _ in range(5)]
    nodes = [Node(f"n{i}", miner_pubkey=keys[i].public_bytes) for i in range(5)]
    for n in nodes:
        await n.start()
        configure_logging(n.node_id, log_path=LOGS / f"{n.node_id}.jsonl")
    pairs = await connect_ring(nodes, latency_ms=5.0)
    print(f"  ring connected: {len(nodes)} nodes, {len(pairs)} links, latency=5ms")

    banner("Bootstrap: one coinbase per node so every key holds a spendable coin")
    await bootstrap_coinbases(nodes)
    print(f"  bootstrap converged: height={nodes[0].tip_height()}, tip={nodes[0].tip_hash()[:16]}…")

    banner("Phase 1: partition {n0,n1} | {n2,n3,n4}")
    group_a = {"n0", "n1"}
    set_partition(pairs, group_a, block=True)
    await asyncio.sleep(0.3)
    pre_partition = snapshot(nodes)
    print(f"  partition active: cross-group links blocked")

    banner("Phase 2: side A mines 1 block with tA")
    tA = nodes[0].build_payment(keys[0], keys[4].public_bytes, value=1000)
    add_tA = await nodes[0].submit_external_tx(tA)
    await asyncio.sleep(0.2)
    blockA = await nodes[0].mine_block_now()
    await asyncio.sleep(0.5)
    print(f"  tA txid:        {tA.txid()[:24]}…")
    print(f"  tA verdict:     {add_tA.verdict.value}")
    print(f"  block A:        {blockA.hash[:24]}… (height {nodes[0].tip_height()})")

    banner("Phase 3: side B mines 2 blocks with tB1, tB2")
    tB1 = nodes[2].build_payment(keys[2], keys[4].public_bytes, value=1000)
    await nodes[2].submit_external_tx(tB1)
    await asyncio.sleep(0.2)
    blockB1 = await nodes[2].mine_block_now()
    await asyncio.sleep(0.5)
    tB2 = nodes[3].build_payment(keys[3], keys[4].public_bytes, value=1000)
    await nodes[3].submit_external_tx(tB2)
    await asyncio.sleep(0.2)
    blockB2 = await nodes[3].mine_block_now()
    await asyncio.sleep(0.5)
    print(f"  block B1:       {blockB1.hash[:24]}… (height {nodes[2].tip_height()})")
    print(f"  block B2:       {blockB2.hash[:24]}… (height {nodes[3].tip_height()})")

    pre_heal = snapshot(nodes)

    banner("Pre-heal state")
    for node_id, snap in pre_heal.items():
        print(f"  {node_id}: height={snap['height']}  work={snap['total_work']}  "
              f"mempool={len(snap['mempool'])}  stale={len(snap['stale_blocks'])}")
    a_side = [n for n in nodes if n.node_id in group_a]
    b_side = [n for n in nodes if n.node_id not in group_a]
    a_work = a_side[0].total_work()
    b_work = b_side[0].total_work()
    print(f"  side A work: {a_work}    side B work: {b_work}    "
          f"divergence: {'yes' if a_side[0].tip_hash() != b_side[0].tip_hash() else 'no'}")

    banner("Phase 4: heal partition")
    set_partition(pairs, group_a, block=False)
    await asyncio.sleep(0.3)
    print("  partition healed: all links restored")

    banner("Phase 4b: post-heal sync — every node re-announces its active chain")
    for pass_num in (1, 2):
        for node in nodes:
            await node.reannounce_all()
        await asyncio.sleep(0.5)
        print(f"  sync pass {pass_num} complete")

    banner("Phase 5: convergence")
    converged = await wait_for_convergence(nodes, timeout=15.0, stable_rounds=5)
    post_heal = snapshot(nodes)
    tips = {s["tip"] for s in post_heal.values()}
    heights = {s["height"] for s in post_heal.values()}
    converged_tip = next(iter(tips)) if len(tips) == 1 else ""
    converged_height = next(iter(heights)) if len(heights) == 1 else -1

    print(f"  converged:       {converged}")
    print(f"  converged tip:   {converged_tip[:24]}…")
    print(f"  converged height:{converged_height}")
    if converged_tip == blockB2.hash:
        print(f"  winning chain:   side B ({blockB1.hash[:12]}… -> {blockB2.hash[:12]}…)")
    elif converged_tip == blockA.hash:
        print(f"  winning chain:   side A ({blockA.hash[:12]}…)")

    banner("Post-heal state")
    for node_id, snap in post_heal.items():
        print(f"  {node_id}: height={snap['height']}  tip={snap['tip'][:16]}…  "
              f"mempool={len(snap['mempool'])}  stale={len(snap['stale_blocks'])}")

    banner("Stale-block transaction reconsideration (task 6 requirement)")
    tA_id = tA.txid()
    in_mempools = [nid for nid, s in post_heal.items() if tA_id in s["mempool"]]
    a_orphaned = blockA.hash in [h for s in post_heal.values() for h in s["stale_blocks"]]
    print(f"  tA txid:                    {tA_id[:24]}…")
    print(f"  block A now stale:          {a_orphaned}")
    print(f"  tA reconsidered in mempool: {len(in_mempools)}/{len(nodes)} nodes")
    print(f"  tA present in:              {in_mempools}")
    reconsidered = a_orphaned and len(in_mempools) == len(nodes)

    for n in nodes:
        await n.stop()

    return {
        "phases": {
            "pre_partition": {"nodes": pre_partition},
            "pre_heal": {"nodes": pre_heal, "side_a_work": a_work, "side_b_work": b_work},
            "post_heal": {"nodes": post_heal},
        },
        "converged": converged,
        "converged_tip": converged_tip,
        "converged_height": converged_height,
        "winning_chain": (
            "side_b" if converged_tip == blockB2.hash
            else "side_a" if converged_tip == blockA.hash
            else "unknown"
        ),
        "block_a": {"hash": blockA.hash, "height": nodes[0].tip_height()},
        "block_b1": {"hash": blockB1.hash},
        "block_b2": {"hash": blockB2.hash},
        "tA_txid": tA_id,
        "tB1_txid": tB1.txid(),
        "tB2_txid": tB2.txid(),
        "stale_block_a_transaction_reconsidered": reconsidered,
        "tA_reconsidered_in_mempool_nodes": in_mempools,
    }


def write_reports(report: dict) -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    lines = []
    lines.append("Assignment 6 — Partition/Heal/Convergence Report")
    lines.append("=" * 60)
    lines.append(f"converged: {report['converged']}")
    lines.append(f"converged_height: {report['converged_height']}")
    lines.append(f"converged_tip: {report['converged_tip']}")
    lines.append(f"winning_chain: {report['winning_chain']}")
    lines.append("")
    lines.append("Pre-heal state per node")
    lines.append("-" * 60)
    for node_id, snap in report["phases"]["pre_heal"]["nodes"].items():
        lines.append(
            f"  {node_id}: height={snap['height']}  work={snap['total_work']}  "
            f"tip={snap['tip'][:24]}  mempool={len(snap['mempool'])}  "
            f"stale={len(snap['stale_blocks'])}"
        )
    lines.append("")
    lines.append("Post-heal state per node")
    lines.append("-" * 60)
    for node_id, snap in report["phases"]["post_heal"]["nodes"].items():
        lines.append(
            f"  {node_id}: height={snap['height']}  tip={snap['tip'][:24]}  "
            f"mempool={len(snap['mempool'])}  stale={len(snap['stale_blocks'])}"
        )
    lines.append("")
    lines.append("Stale-block reconsideration")
    lines.append("-" * 60)
    lines.append(f"  block_a now stale: {report['stale_block_a_transaction_reconsidered']}")
    lines.append(f"  tA txid: {report['tA_txid']}")
    lines.append(f"  tA present in mempools of: {report['tA_reconsidered_in_mempool_nodes']}")
    lines.append("")
    REPORT_TXT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    DATA.mkdir(exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)

    emit_task_map()
    report = asyncio.run(run_scenario())
    write_reports(report)

    banner("Result")
    ok = (
        report["converged"]
        and report["winning_chain"] == "side_b"
        and report["stale_block_a_transaction_reconsidered"]
    )
    if ok:
        print("  PASS — honest nodes converged on the most-work chain; "
              "tA from the stale block was reconsidered in every mempool.")
    else:
        print("  FAIL — see report for details.")
        print(f"  converged: {report['converged']}")
        print(f"  winning_chain: {report['winning_chain']}")
        print(f"  tA reconsidered: {report['stale_block_a_transaction_reconsidered']}")

    print(f"\n  JSON report: {REPORT_JSON.relative_to(ROOT)}")
    print(f"  Text report: {REPORT_TXT.relative_to(ROOT)}")
    print(f"  Node logs:   {LOGS.relative_to(ROOT)}/<node_id>.jsonl")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())