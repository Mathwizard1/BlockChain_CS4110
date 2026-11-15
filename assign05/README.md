# chainstate

A node-local chain state for the `course-testnet` toy chain. It turns the UTXO ledger from Assignment 4 into a working blockchain: block headers, adjustable toy Proof of Work, most-work fork choice, and reorganisation. This is a toy implementation.

## Installation

Ensure you are in an active virtual environment, then run:

```bash
python install.py
```

This installs `utxo_ledger` (editable, sibling at `../assign04`), then `chainstate` (editable), then the test dependencies (`utxo-ledger`, `ecdsa`, `pytest`).

## Run

```bash
python run.py            # end-to-end demos, writes data/*.json
```

`run.py` invokes three demos in sequence and prints a combined report:

* `scripts/mine_demo.py` — mine a small chain, print the tip's block-header hex dump, save `data/mine_demo.json`.
* `scripts/fork_demo.py` — mine two competing branches, show the most-work rule choose the shorter higher-work branch, print the branch diagram and UTXO diff, save `data/fork_demo.json`.
* `scripts/benchmark.py` — measure hashes/second and expected-vs-observed attempts at three toy targets, save `data/benchmark.json`.

Combined output is saved to `data/report.json`.

## Modules (`src/chainstate/`)

| File | What it holds |
| :--- | :--- |
| `util.py` | Constants (`DEFAULT_BITS`, `DEFAULT_REWARD`, `NULL_HASH`, `COINBASE_INDEX`, `HEADER_SIZE`, `MAX_TARGET`, …), `BlockchainError` / `ValidationError` / `MiningError` / `ConfigError`, hashing helpers (`sha256d`, `sha256d_int`, `merkle_root`), and `TargetUtil` — Bitcoin-style compact-target encoding, work accounting, and target validation as static methods. |
| `block.py` | `BlockHeader` — the 80-byte Bitcoin-compatible header (`version`, `prev_hash`, `merkle_root`, `timestamp`, `bits`, `nonce`) with `serialize()`, `hash()`, `hash_int()`, `hex_dump()`. `Block` — header + immutable tuple of `Transaction`. `Block.build(prev_hash, txs, bits, timestamp=None, version=…)` classmethod constructs a block with a correctly computed Merkle root. |
| `coinbase.py` | `Coinbase` — namespace for coinbase operations. `is_coinbase(tx)` recognises a single-input tx on the null outpoint. `build(height, reward, miner_pubkey, extra=b"")` returns a real `Transaction`. `validate(tx, reward)` enforces shape and reward bound. `seed(ledger, tx)` inserts coinbase outputs into a `UTXOLedger`. |
| `miner.py` | `MineStats` — dataclass (`attempts`, `elapsed`, `bits`) with `hashrate` and `expected_attempts` properties. `Miner.mine(header, cap=…)` mutates `header.nonce` until PoW passes, returns the attempt count, raises `MiningError` on cap exhaustion. `Miner.benchmark(bits_list, pubkey)` mines one throwaway header per target and returns a list of `MineStats`. |
| `chainstate.py` | `BlockMeta` — node-local bookkeeping (`block`, `height`, `cumulative_work`, `utxo_after`, `status`). `ChainState` — the node's chain: genesis bootstrap, `mine_block()`, `submit_block()`, `validate_block()`, most-work fork choice, `_reorg_to()`, and queries (`tip`, `height`, `utxo`, `active_chain`, `stale_blocks`, `total_work`). |

## How a block is validated

`ChainState.submit_block(block)` runs the same checks a peer would, and rejects the block without touching the active chain if any check fails:

1. **Header shape** — `BlockHeader.__post_init__` rejects malformed hex, out-of-range fields, and invalid widths.
2. **Target validity** — `TargetUtil.check_target(bits)` rejects degenerate or overflow targets.
3. **PoW** — `header.hash_int() <= target_from_compact(bits)`.
4. **Parent linkage** — `block.prev_hash` must exist in `self.blocks`.
5. **Coinbase structure** — first tx is a coinbase; no other coinbase appears.
6. **Merkle root** — `block.compute_merkle_root()` must equal `header.merkle_root`.
7. **Coinbase value** — `Coinbase.validate(txs[0], reward)` enforces outputs sum $\le$ reward.
8. **Transaction validity** — every non-coinbase tx is applied to a deepcopy of the parent's UTXO. `UTXOLedger.apply` enforces UTXO existence, P2PKH lock, signature, value conservation, and double-spend rejection.

Only after all of the above pass does `submit_block` insert the block and (if its chain has more cumulative work) trigger a reorg.

## Fork choice

Chain selection is by cumulative work, not block count. Each block contributes

```text
work = floor((2^256 - 1) / (target + 1)) + 1
```

which is the number of hashes expected to produce a valid block at that target. `ChainState.total_work()` sums this over the active chain. A shorter chain with harder blocks wins over a longer chain with easier blocks.

At `DEFAULT_BITS = 0x207FFFFF`, each block contributes work $\approx 3$. A single block at `HARD_BITS = 0x1E7FFFFF` contributes work $\approx 131\,073$, so one hard block beats many easy ones.

## Reorganisation

`ChainState._reorg_to(new_tip)` finds the fork point by walking both tips back to genesis, flips status on the diverging paths, and updates `active_tip`. No UTXO unwind or replay occurs.

This is because each `BlockMeta` carries a `utxo_after: UTXOLedger` snapshot — a deep copy of the UTXO set after that block was connected. When the reorg switches tips, `chain.utxo` becomes `self.blocks[new_tip].utxo_after` verbatim. That snapshot was computed the moment the side branch's block was first validated.

**Trade-off:** memory is $O(\text{blocks} \times \text{UTXOs})$, which is trivial for a toy chain (~10 blocks, ~20 coins) and prohibitive at scale. Production systems use undo journals or UTXO commitments instead.

## What the chain rejects

Every block-level rejection carries a human-readable message via `chainstate.ValidationError`:

* `invalid PoW` — header hash exceeds target
* `bad timestamp` — negative
* `unknown parent` — `prev_hash` not in the block set
* `empty block` — no transactions
* `first tx must be coinbase` — non-coinbase at index 0
* `multiple coinbases` — coinbase anywhere except index 0
* `bad merkle root` — header's root doesn't match the tx set
* `coinbase: …` — reward bound, output range, or structural failure
* `tx i: …` — inner `UTXOLedger` rejection, prefixed with the tx index

A rejection leaves `active_tip`, `height`, `total_work`, and `utxo` byte-identical to before. This is verified by `test_failed_submit_leaves_chain_unchanged`.

## Toy economics

The reward is `DEFAULT_REWARD = 50 000` satoshi-like units per block, because Assignment 4's `MAX_MONEY` is a toy bound of `1 000 000`. `util.py` asserts `DEFAULT_REWARD <= MAX_MONEY` at import time, so the two cannot drift out of sync.

Each mined block creates one coinbase paying `DEFAULT_REWARD` to the miner's P2PKH lock. A payment transaction consumes one or more existing coins and creates new ones. Total supply is conserved across a block except for the newly minted coinbase — matching Bitcoin's `sum(inputs) + coinbase = sum(outputs) + fees` invariant, minus the fee accounting.

## Running Tests & Acceptance Checks

Run unit tests:

```bash
python test.py
```