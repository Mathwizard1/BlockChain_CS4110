# Assignment 3 Report — Keys, Addresses, and Signed Transactions

## 1. Scope & Cryptographic Delegation
An educational secp256k1 wallet for the `course-testnet` toy chain supporting key generation, Base58Check address derivation, canonical transaction construction, signing, and public-data-only verification. *(Installation, CLI usage examples, and demo execution steps are documented in `README.md`.)*

All cryptographic primitives are delegated to vetted libraries (`ecdsa>=0.19` and `base58>=2.1`). No custom elliptic-curve arithmetic, Base58 encoding, or random-number generation is implemented.

---

## 2. CLI Architecture & Exit Codes
The `wallet` CLI is implemented by `WalletCLI` in `src/wallet/cli.py`. It fulfills the four core operations—`keygen`, `address`, `sign` (exposed as `pay`), and `verify`—plus `receive` to complete local balance and nonce state transitions:

| Command | Role | Exit Codes |
|---|---|---|
| `keygen` | Generate 32-byte keypair, warning notice, and initial wallet state | `0` / `2` |
| `address` | Derive and print Base58Check address from stored public key | `0` / `2` |
| `pay` | Build canonical transaction, sign, publish artifacts, and update sender state | `0` / `2` |
| `verify` | Statelessly verify a transaction using only `tx.json`, `sig.hex`, and public key | `0` / `1` / `2` |
| `receive` | Verify and apply incoming transaction(s) with replay protection | `0` / `1` / `2` |

**Exit Code Contract:**
* `0` — Success.
* `1` — Cryptographic or policy failure (invalid signature, wrong signer, wrong `network_id`, high-$S$ signature, or replayed transaction).
* `2` — Usage or parse error (missing files, malformed address/checksum, invalid hex).

---

## 3. Byte-Level Transaction Format
Third-party verifiers can validate a transaction independently of this codebase using `tx.json`, `sig.hex`, and `<sender>_publickey.txt` (uncompressed public key in hex).

```json
{
  "version": 1,
  "network_id": "course-testnet",
  "sender": "<Base58Check address>",
  "recipient": "<Base58Check address>",
  "amount_units": "<amount>",
  "nonce": "<number>",
  "memo_hash": "<64 lowercase hex chars>"
}
```

### Field Rules
* `version` — Integer (`1`).
* `network_id` — String, must equal `"course-testnet"`.
* `sender`, `recipient` — Base58Check addresses encoded from a 21-byte buffer: `0x1c` version byte + 20-byte `RIPEMD160(SHA256(uncompressed_pubkey_65B))` payload, with a 4-byte `SHA256(SHA256(version || payload))` checksum.
* `amount_units` — Non-negative integer in smallest base units (no floating-point values).
* `nonce` — Per-wallet monotonically increasing integer starting at `0`.
* `memo_hash` — Lowercase hex digest `SHA256(memo.encode("utf-8"))`. Defaults to the empty-string SHA-256 hash.

### Canonical Signing Bytes
Signatures are computed over `UTF-8(JSON(tx))` serialized with:
* Lexicographically sorted object keys,
* Compact separators (`,` and `:` with no whitespace),
* Raw UTF-8 characters (`ensure_ascii=False`),
* Standard JSON integer and string escaping.

`sender` and `recipient` are encoded as address strings rather than raw public keys, the signer's public key is supplied out-of-band and verified against `sender`.

### Signature Encoding
64-byte raw `r || s` (32 bytes each, big-endian) over `SHA-256(canonical_bytes)`. Low-$S$ canonicality is strictly enforced. High-$S$ signatures are rejected.

### Independent Verification
1. Parse `tx.json` and confirm all seven required fields and types are present.
2. Validate both `sender` and `recipient` via Base58Check decoding with version byte `0x1c`.
3. Assert `tx.network_id == "course-testnet"`.
4. Derive the Base58Check address from the supplied 65-byte public key and assert it equals `tx.sender`.
5. Decode `sig.hex`, confirm length is 64 bytes, and verify $s = \text{int}(\text{sig}[32:]) \le n/2$.
6. Verify the ECDSA signature against `SHA-256(canonical_bytes)` using the supplied public key.

---

## 4. Threat Model
Because this wallet targets an educational local chain, several real-world attack vectors are out of scope for full remediation and are documented with their current boundaries:

* **4.1 Key Theft:** `privatekey.bin` is stored as unencrypted raw bytes on disk and accompanied by `privatekey.bin.WARNING`, there is no passphrase encryption or hardware isolation, any process with file-read access compromises the wallet. This is a `Toy Wallet` example hence this is used. 
* **4.2 Weak Randomness:** Key generation relies entirely on `ecdsa.SigningKey.generate(curve=SECP256k1)` (`os.urandom`) with no secondary entropy mixing.
* **4.3 Replay Attacks:** Replay protection relies on per-wallet `next_nonce` and `applied_txns` lists stored in `walletdata.bin`. Without a global consensus ledger, a freshly initialized wallet with empty history cannot detect replays of previously valid transactions.
* **4.4 Phishing & Lookalike Addresses:** Base58Check prevents typos via a 4-byte checksum but provides no human-readable naming or address-book verification against vanity-generated lookalike addresses. Users must compare full address strings.
* **4.5 Accidental Mainnet Use:** Distinct `NETWORK_ID = "course-testnet"` and `VERSION_BYTE = 0x1c` checks prevent cross-network replay, and the absence of networking code prevents accidental broadcast. Key files are explicitly marked test-only.
* **4.6 Local Wallet State Tampering:** `walletdata.bin` is unauthenticated JSON. An attacker can arbitrarily alter `balance_units` or `applied_txns`, cryptographic signatures prove sender authorization over transaction fields, not account state.