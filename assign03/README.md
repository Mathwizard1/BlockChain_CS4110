# wallet

An educational wallet for the `course-testnet` toy chain. It generates keypairs, derives Base58Check addresses, builds canonical transactions, signs them, and lets a third party verify a signed transaction with only public data.

## Installation

Ensure you are in an active virtual environment, then run:

```bash
python install.py
```

This installs the `wallet` command and the test dependencies (`ecdsa`, `base58`, `pytest`).

### CLI Commands

Run the tool using the `wallet` command. Any command accepts `-h` for its full set of options (e.g., `wallet pay -h`).

#### 1. Create a wallet

```bash
wallet keygen --name alice
```

Creates `data/alice/` with:

* `privatekey.bin` — 32-byte secp256k1 private key (test-only),
* `privatekey.bin.WARNING` — conspicuous "TEST-ONLY KEY" notice,
* `publickey.txt` — uncompressed public key, hex,
* `walletdata.bin` — address, balance, nonce, applied txn ids.

Prints the wallet's Base58Check address.

#### 2. Derive an address

```bash
wallet address --name alice
```

Prints the Base58Check address derived from `publickey.txt`. Version byte is `0x1c`, payload is `RIPEMD160(SHA256(pubkey))`, checksum is 4 bytes of `SHA256(SHA256(...))`.

#### 3. Send a payment (Implementation of sign)

```bash
wallet pay --sender alice --recipient bob --amount 1250000 --memo "invoice-001"
```

Builds a canonical transaction, **signs it**, and publishes to `public/transactions/txnNN/` as `tx.json` + `sig.hex`. Also publishes the sender's public key to `public/alice_publickey.txt` on first use. Decrements alice's balance and increments her nonce.

#### 4. Verify a signed transaction

```bash
wallet verify --tx-dir public/transactions/txn01 --public-key public/alice_publickey.txt
```

Uses only the transaction folder and the sender's public key. Prints `OK: signature valid` on success. Returns `1` on any cryptographic failure (bad signature, wrong signer, wrong network, non-canonical encoding) and `2` on malformed input (bad hex, malformed address, missing files).

#### 5. Receive a payment

```bash
wallet receive --name bob --tx-dir public/transactions/txn01
wallet receive --name bob --all
```

Verifies the transaction against the sender's published key, then applies it to the wallet's balance. Records the transaction id in `applied_txns` so double-apply and replay are rejected. `--all` scans every published transaction.

### Demonstrating the rejections

The wallet rejects:

* any changed signed field (amount, recipient, nonce, memo hash),
* a transaction tagged with the wrong `network_id`,
* a signature verified against the wrong public key,
* a replayed transaction id or nonce,
* a malformed Base58Check address,
* an address whose checksum does not validate,
* a non-canonical (high-S) signature.

## Running Tests & Acceptance Checks

Run unit tests:

```bash
python test.py
```

## Run acceptance checks

Run the end-to-end demonstration:

```bash
python run.py
```

`run.py` creates three wallets, performs transactions, verifies independently using only public data, walks through each rejection case, and writes all artifacts to `data/` and `public/`. Inspect those folders afterwards to see the exact files a verifier would receive.