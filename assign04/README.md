# utxo_ledger

An educational UTXO ledger and transaction validator for the `course-testnet` toy chain. It implements Bitcoin-style ownership without mining or networking: transactions consume existing outputs and create new ones, with signature-based authorization and atomic state transitions.

## Installation

Ensure you are in an active virtual environment, then run:

```bash
python install.py
```

This installs `utxo_ledger` (editable) and the test dependencies (`ecdsa`, `pytest`).

## Run

```bash
python run.py            # end-to-end demo + trace, writes data/ledger.json
```

`run.py` walks through every assignment deliverable and acceptance check, replay and double-spend rejection, persistence, and a final state dump.

## Modules (`src/utxo_ledger/`)

| File | What it holds |
| --- | --- |
| `util.py` | Constants, `ValidationError` / `LedgerError` / `InsufficientFunds`, hashing (`sha256`, `hash160`), canonical JSON (`parse_json`), atomic file writes. |
| `keys.py` | `KeyPair` secp256k1 key holder. `sign(msg)` produces a deterministic 64-byte low-S signature, `KeyPair.verify(pub, msg, sig)` checks it. |
| `p2pkh.py` | `P2PKH`: a pay-to-public-key-hash lock, identified by `hash160(pubkey)`. `matches_key(pub)` checks ownership. |
| `transaction.py` | `PrevOutput` (pointer to a previous output: `txid` + `index`), `TxOutput` (value + `script`), `TxInput` (`prev_output` + `pubkey` + `signature`), `Transaction` (immutable composite with `txid()` and per-input `sighash_for_input(i)`). |
| `utxo_ledger.py` | `UTXOLedger` — the stateful UTXO set. `seed()` injects coins, `validate(tx)` runs all checks as a pure function, `apply(tx)` validates and commits atomically (replay protection, double-spend guard, rollback on failure). `save(path)` / `UTXOLedger.load(path)` handle persistence. |
| `coin_selection.py` | `CoinSelection` enum and `select_coins(utxos, target, strategy)`. Strategy is smallest-first (deterministic, dust-minimizing). Raises `InsufficientFunds` when the target can't be covered. |

## What the ledger rejects

Every rejection carries a precise code (`ValidationError.code` or `LedgerError.code`):

* `UNKNOWN_INPUT` — referenced outpoint doesn't exist
* `ALREADY_SPENT` — outpoint was consumed by an earlier accepted transaction
* `TX_ALREADY_ACCEPTED` — replay of an identical signed transaction
* `DUPLICATE_INPUT` — same outpoint used twice in one transaction
* `BAD_SIGNATURE` — signature doesn't verify against the transaction
* `PUBKEY_MISMATCH` — pubkey doesn't hash to the output's lock
* `NON_P2PKH_LOCK` — output isn't a canonical P2PKH script
* `NEGATIVE_OUTPUT` / `OUTPUT_OVERFLOW` / `OUTPUT_TOO_LARGE` — out of range
* `EXCESSIVE_CREATION` — `sum(outputs) > sum(inputs)`
* `EMPTY_INPUTS` / `EMPTY_OUTPUTS` — structural
* `INSUFFICIENT_FUNDS` (from coin selection) — not enough coins to cover amount + fee

A validation failure leaves the ledger state untouched.

## Ownership model

The ledger has no concept of users. Ownership is a derived query: "the coins whose lock equals `P2PKH.for_key(my_public_bytes)`." Every `balance_of(ledger, kp)` call in `run.py` recomputes this. This is what makes replay attacks structurally impossible: the ledger's UTXO set is the only source of truth, and it refuses to mint a second copy of the same coins.

## Running Tests & Acceptance Checks

Run unit tests:

```bash
python test.py
```