# Merkletree

A command-line Merkle tree library to construct trees, generate inclusion proofs, and verify them using only the proof and root.

## Installation

Ensure you are in an active virtual environment, then run:
```bash
python install.py
```

### CLI Commands
Run the tool using the merkletree command. You can view the options for any command with `-h` (e.g., `merkletree root -h`).

#### 1. Construct a Tree (root)
Build a tree from a specific number of integer leaves, or from a CSV file:

```bash
merkletree root --count 5 --out data/tree.json

merkletree root --csv data/txns.csv --out data/tree.json
```

#### 2. Generate a Proof (prove)
Generate a JSON inclusion proof for a specific leaf index from a saved tree:

```bash
merkletree prove --tree data/tree.json --index 2 --out data/proof.json
```

#### 3. Verify a Proof (verify)
Verify a proof against the tree's root, using only the leaf data, proof, and root hash. Returns exit code 0 for PASS, 1 for FAIL, and 2 for malformed input.

```bash
merkletree verify --tree data/tree.json --proof data/proof.json --leaf int:2
```

### Inclusion Proof Diagram (5 Transactions)
If we construct a tree with 5 leaves (indexes 0 to 4) and prove leaf 2:

```mermaid
graph TD
    Root["h(012344)"]

    %% Level 2
    h0123["h(0123)"]
    h44["h(44)"]
    
    Root --- h0123
    Root --- h44

    %% Level 1
    h01["h(01)"]
    h23["h(23)"]

    h0123 --- h01
    h0123 --- h23

    %% Level 0
    h0["h(0)"]
    h1["h(1)"]
    h2["h(2)"]
    h3["h(3)"]
    h4["h(4)"]

    h01 --- h0
    h01 --- h1

    h23 --- h2:::target
    h23 --- h3:::sibling

    %% Duplicated leaf 4
    h44 --- h4
    h44 --- h4_dup["h(4)"]

    %% Styling
    classDef target fill:#2e7d32,stroke:#fff,stroke-width:2px,color:#fff;
    classDef sibling fill:#c62828,stroke:#fff,stroke-width:2px,color:#fff;
    classDef dup fill:#616161,stroke:#fff,stroke-width:2px,color:#fff,stroke-dasharray: 5 5;
    
    class h4_dup dup;
```
       
Proof path for leaf 2:
- Level 0: Leaf 2 is EVEN. Sibling (leaf 3) is on the RIGHT.
- Level 1: Index becomes 1. It is ODD. Sibling (h01) is on the LEFT.
- Level 2: Index becomes 0. It is EVEN. Sibling (h4444) is on the RIGHT.

## Running Tests & Acceptance Checks
Run unit tests (covers hashing, tree construction, proofs, and malformed rejection vectors):

```bash
python test.py
```

## Run acceptance checks
Builds sample trees and runs a performance benchmark (8, 1,024, and 100,000 leaves), generating files in data/:

```bash
python run.py
```