# Hashlab

A command-line SHA-256 diagnostics tool to explore hashing, the avalanche effect, and canonical JSON.

## Installation

Ensure you are in an active virtual environment, then run:
```bash
python install.py
```

### CLI Commands
Run the tool using the `hashlab` command. You can view the options for any command with `-h` (e.g., `hashlab text -h`).

#### 1. Hashing Modes
Hash strings, files, or hex-encoded data:

```bash
hashlab text "Alice pays Bob 10"

hashlab file path/to/file.txt

hashlab hex "616263"
```

By default, output is Base16 (hex). Use `-b 64` or `-b 256` to change the digest display base.

#### 2. Canonical JSON
Reads a JSON string, sorts its keys deterministically, and hashes the resulting UTF-8 bytes.

```bash
hashlab canonical-json '{"b": 2, "a": 1}'
```

#### 3. Avalanche & Compare
SHA-256 ensures that a tiny change in input results in a completely different hash.

**Avalanche**: Flips one specific bit of the input and prints the Hamming distance between the two digests.

```bash
hashlab avalanche --text "Alice" --bit 7
```

**Compare**: Prints the original hash, the flipped hash, and the distance.

```bash
hashlab compare --text "Alice" --bit 7
```

### Demonstrating Collisions vs. Similarity
Visually similar inputs are hashed differently:

- Trailing newlines: hashlab text "line" vs hashlab text "line\n"

- Unicode normalization: NFC vs NFD representations of "é".

- Data types: hashlab canonical-json '{"x":1}' vs '{"x":"1"}'

## Running Tests & Acceptance Checks
Run unit tests: 

```bash
python test.py
```

## Run acceptance checks 

Creates a 100MB file in data/ to prove streaming:

```bash
python run.py
```