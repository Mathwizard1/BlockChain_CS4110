# blockchain

A peer-to-peer mempool and block-relay network built on top of `chainstate`. Connects nodes over in-memory or TCP transports, propagates transactions and blocks via inventory announcements, maintains a fee-rate-ordered mempool, rate-limits and scores peers, and converges to the most-work chain after a network partition heals.

## Installation

Ensure you are in an active virtual environment, then run:

```bash
python install.py
```

This installs `utxo_ledger` (editable), `chainstate` (editable), `blockchain` (editable), and the test dependencies (`pytest`).

## Run

```bash
python run.py
```

`run.py` runs the end-to-end network experiment:

1. Start five `Node` instances wired in a ring over `InMemoryTransport` with 5 ms per-link latency.
2. Bootstrap by mining one coinbase block per node so each key holds a spendable coin, converging at height 5.
3. Partition `{n0, n1}` from `{n2, n3, n4}` by setting `blocked=True` on cross-group transports.
4. Side A submits `tA` and mines block `A` (height 6, work 21).
5. Side B submits `tB1`, mines block `B1` (height 6), submits `tB2`, and mines block `B2` (height 7, work 24).
6. Record pre-heal state and heal the partition.
7. Invoke `Node.reannounce_all()` so nodes announce their active chains and sync missing blocks.
8. Verify tip convergence on `B2`, presence of block `A` in `stale_blocks`, and return of `tA` to every node's mempool.

Per-node structured logs are written to `data/logs/n{0..4}.jsonl`, and the convergence report is saved to `data/reports/convergence.json` and `data/reports/convergence.txt`. `run.py` exits `0` on `PASS` and `1` on `FAIL`.

## Modules (`src/blockchain/`)

| File | What it holds |
| :--- | :--- |
| `util.py` | Error hierarchy (`RelayError`, `ProtocolError`, `HandshakeError`, `PeerMisbehaviorError`, `MempoolError`, `ChainSubmitError`), wire/policy constants (`PROTOCOL_VERSION`, `MAX_MESSAGE_SIZE`, `MAX_INV_ITEMS`, `MEMPOOL_*`, `PEER_MSGS_PER_SEC`, `SCORE_*`, `BAN_THRESHOLD`, `HANDSHAKE_TIMEOUT`, `PING_INTERVAL`, `PING_TIMEOUT`), structured JSON logging (`JSONFormatter`, `configure_logging`, `log_event`), and `as_relay_error` boundary normalisation. |
| `protocol.py` | Versioned wire messages: `InvItem` and 11 message dataclasses (`Version`, `Verack`, `Ping`, `Pong`, `GetPeers`, `Peers`, `Inv`, `GetData`, `TxMessage`, `BlockMessage`, `ErrorMessage`) with `to_dict()` / `from_dict()`, `MESSAGE_CLASSES` dispatch, `block_from_dict` / `block_header_from_dict`, and deterministic `tx_wire_size(tx)`. |
| `transport.py` | Length-prefixed framing (`[4-byte big-endian length][UTF-8 JSON]`, `MAX_MESSAGE_SIZE` enforced) via `encode_frame` and `StreamDecoder`, abstract `Transport`, `TcpTransport` (asyncio streams), and `InMemoryTransport` (deterministic in-process transport with `blocked` and `latency_ms` controls). |
| `mempool.py` | `MempoolEntry`, `Verdict`, `AddResult`, and `Mempool`. Handles `txid()` deduplication, coinbase rejection, conflict detection (`reject` or `rbf` policy), validation via `UTXOLedger.validate`, lowest-fee-rate eviction under `max_bytes`, deterministic `(-fee_rate, txid)` ordering, TTL expiration (`expire()`), and `re_add_from_blocks()` on reorgs. |
| `peer.py` | `PeerScore` (bounded score tracking with `SCORE_DECAY_PERIOD` decay and banning at `BAN_THRESHOLD`), `TokenBucket` (rate limiter), and `Peer` (per-connection transport, handshake state, ping timestamps, `StreamDecoder`, and `known_inv`). |
| `blockchain.py` | `SubmitOutcome` and `Node` (owns `ChainState`, `Mempool`, and `peers`). Exposes `start`, `stop`, `connect`, `connect_via_transport`, `submit_external_tx`, `submit_external_block`, `mine_block_now`, `list_utxos`, `build_payment`, `reannounce_all`, and chain query methods. |

## Wire protocol

Messages are UTF-8 JSON objects containing a `msg_type` field, framed with a 4-byte big-endian length prefix:

| Type | Direction | Purpose |
| :--- | :--- | :--- |
| `version` | both | Opening handshake (`protocol_version`, `node_id`, `listen_port`, `best_height`, `best_hash`, `best_work`, `nonce`, `user_agent`). |
| `verack` | both | Handshake acknowledgement (`accepted`, `reason`). |
| `ping` / `pong` | both | Keepalive with nonce echo for liveness detection. |
| `getpeers` / `peers` | both | Peer discovery returning `[host, port]` pairs. |
| `inv` | both | Inventory announcement containing `(kind, object_id)` pairs (`kind` $\in$ `{"tx", "block"}`). |
| `getdata` | both | Request for missing inventory items. |
| `tx` | both | Full transaction payload (`txid` + `tx` dict). |
| `block` | both | Full block payload (`block` dict). |
| `error` | both | Protocol/relay error (`code`, `detail`, `fatal`). |

Handshake negotiation requires exact `PROTOCOL_VERSION` equality and rejects self-connections matching the local node's `nonce`.

## Relay & block acceptance

* **Inventory relay:** When a node accepts a new transaction or block, `_announce_inv` sends a single-item `Inv` to each peer not already in `peer.known_inv`. Peers filter out objects they already hold and request missing items via `GetData`, receiving `TxMessage` or `BlockMessage` in response. Requesting an unknown object via `GetData` incurs `SCORE_PROTOCOL_VIOLATION`.
* **Block acceptance (`Node._handle_block`):**
  1. **Decode** — Reconstruct `chainstate.Block` via `block_from_dict` (malformed payloads score `SCORE_INVALID_BLOCK`).
  2. **Submit** — Under `_chain_lock`, snapshot `chain.active_chain()`, call `ChainState.submit_block`, and diff the active chain to determine `connected` and `disconnected` blocks.
  3. **Mempool update** — Remove transactions included in `connected` blocks; re-validate and re-insert transactions from `disconnected` blocks against the updated UTXO set.
  4. **Score & broadcast** — Award `SCORE_VALID_RELAY` to the supplying peer and announce the new block via `Inv`.

## Mempool

`Mempool.add(tx, utxo)` returns an `AddResult` with one of the following verdicts:

* `ACCEPTED` — Validated via `UTXOLedger.validate` and inserted with spent outpoints tracked.
* `DUPLICATE` — `txid` already present (preserves original `received_at` so re-announcements do not extend TTL).
* `COINBASE` — Coinbase transactions are rejected.
* `CONFLICT` — Input double-spends an existing mempool entry (dropped under `reject`, or replaced under `rbf` if the new fee rate is strictly higher than all conflicting entries).
* `FULL` — Entry cannot fit within `max_bytes` even after evicting lowest-fee-rate entries.

`ordered()` sorts transactions by `(-fee_rate, txid)` so nodes construct identical block templates, and `select_for_block()` enforces `MAX_BLOCK_BYTES` and `MAX_BLOCK_TXS`.

## Rate limiting, timeouts, and scoring

* **Rate limiting:** Each peer connection is metered by a `TokenBucket` (`PEER_MSGS_PER_SEC` refill rate, `PEER_BURST` capacity). Excess messages are dropped and penalized with `SCORE_RATE_LIMIT` (`-1`).
* **Timeouts:** Connections are bounded by `HANDSHAKE_TIMEOUT` during version exchange, `READ_TIMEOUT` on socket reads, and `PING_TIMEOUT` via periodic pings every `PING_INTERVAL` seconds.
* **Peer scoring:** `PeerScore` tracks `SCORE_VALID_RELAY` (`+1`), `SCORE_MALFORMED_FRAME` (`-10`), `SCORE_INVALID_TX` (`-20`), `SCORE_INVALID_BLOCK` (`-20`), `SCORE_PROTOCOL_VIOLATION` (`-50`), and `SCORE_RATE_LIMIT` (`-1`), decaying toward zero by `+1` per `SCORE_DECAY_PERIOD`. Peers at or below `BAN_THRESHOLD` are disconnected and removed.

## Reorganisation & post-heal sync

* **Reorganisation:** `Node._submit_block` snapshots `set(chain.active_chain())` before and after `ChainState.submit_block`. The set differences (`connected = after - before`, `disconnected = before - after`) drive `Mempool.re_add_from_blocks` so transactions from stale branches return to the mempool.
* **Post-heal sync:** While a transport is partitioned (`blocked=True`), outbound announcements still mark items in `peer.known_inv`. Once connectivity is restored, `Node.reannounce_all()` force-broadcasts all active-chain blocks (genesis to tip) and mempool transactions so peers fetch missing ancestors in order and converge on the most-work chain.

## Structured logs

All node events are emitted via `util.log_event` using `JSONFormatter` (`ts`, `node_id`, `peer_id`, `object_id`, `event`, `level`, and event-specific fields) to `data/logs/<node_id>.jsonl`:

| Event | Emitted by | Extra fields |
| :--- | :--- | :--- |
| `node_started` | `Node.start` | `listen_port` |
| `peer_connected` / `handshake_ok` / `handshake_failed` | `_serve_peer` | `direction`, `addr`, `reason` |
| `peer_disconnected` / `read_timeout` | `_disconnect` / `_serve_peer` | `reason`, `score` |
| `protocol_error` / `relay_error` / `peer_error` | `_serve_peer` | `reason` |
| `peer_error_msg` | `_handle_error` | `code`, `detail`, `fatal` |
| `peer_score` | `_score` | `delta`, `value`, `reason` |
| `tx_received` / `tx_rejected` / `tx_malformed` | `_handle_tx` | `verdict`, `reason` |
| `block_accepted` / `block_rejected` / `block_malformed` | `_handle_block` | `height`, `became_tip`, `disconnected`, `reason` |
| `announce_failed` / `reannounce_all` | `_announce_inv` / `reannounce_all` | `reason`, `block_count`, `tx_count` |
| `dial_failed` / `mempool_expired` | `_try_dial` / `_mempool_loop` | `addr`, `reason`, `count` |

## Running tests & acceptance checks

Run the full unit and integration test suite:

```bash
python test.py
```