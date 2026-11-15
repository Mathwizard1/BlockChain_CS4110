# Solidity Escrow

An educational Ethereum escrow contract implemented in Solidity 0.8.24. The contract supports buyer-funded payments, buyer-authorized release, buyer/seller disputes, arbiter resolution, mutual cancellation before funding, and pull-based withdrawals.

The project includes the Solidity contract, Python compilation and deployment tools, interaction scripts, automated tests, and a local Anvil demonstration.

The escrow follows a state machine so that funds can only move through explicitly permitted transitions. Payments are recorded as liabilities before they are withdrawn, and the contract uses OpenZeppelin's `ReentrancyGuard` to protect the withdrawal function.

## Requirements

* Python 3.11 or newer
* Node.js and npm

The installer downloads the pinned Foundry binaries, installs OpenZeppelin Contracts, installs the Python dependencies, and prepares the local project environment.

## Installation

Ensure you are in an active Python virtual environment:

Install the project:

```bash
python install.py
```

The installer handles the project dependencies and local tools. It installs the Python requirements from `requirements.txt` and installs the project in editable mode.

## Run

### Run the end-to-end demonstration

```bash
python run.py
```

The demonstration starts a local Anvil node, deploys the escrow contract, and executes the main escrow scenarios:

1. Buyer funds the escrow, releases the payment, and the seller withdraws.
2. Buyer funds the escrow, seller raises a dispute, and the arbiter resolves it in favor of the buyer.
3. Buyer funds the escrow, buyer raises a dispute, and the arbiter resolves it in favor of the seller.
4. Buyer and seller mutually approve cancellation before funding.

The script prints transaction receipts, gas usage, account balances, contract balance, recorded liabilities, and emitted events.

It also writes the local execution results to:

```text
data/escrow_run.json
```

This file contains the results of the local demonstration, including transaction and gas information.

## Escrow roles

The contract has three distinct roles:

* **Buyer**: Funds the escrow, releases payment to the seller, or raises a dispute.
* **Seller**: Receives released funds, or raises a dispute.
* **Arbiter**: Resolves a dispute in favor of either the buyer or seller.

The constructor rejects zero addresses and any overlap between the three roles.

## State machine

```mermaid
stateDiagram-v2
    [*] --> Created

    Created --> Funded: Buyer funds escrow
    Created --> Cancelled: Buyer and seller approve cancellation

    Funded --> Released: Buyer releases payment
    Funded --> Disputed: Buyer or seller disputes

    Disputed --> ResolvedToBuyer: Arbiter resolves to buyer
    Disputed --> ResolvedToSeller: Arbiter resolves to seller

    Released --> [*]
    ResolvedToBuyer --> [*]
    ResolvedToSeller --> [*]
    Cancelled --> [*]
```

`Released`, `ResolvedToBuyer`, `ResolvedToSeller`, and `Cancelled` are terminal escrow states.

A withdrawal does not change the escrow state. It settles an already-recorded claim.

## Accounting model

The contract tracks three important values:

* `depositedAmount`: The original amount deposited by the buyer.
* `outstandingLiability`: The amount the contract still owes to claimants.
* `claimable[address]`: The amount available for a particular address to withdraw.

The accounting invariant is:

```text
contract balance == outstanding liability
```

When the buyer funds the escrow, the deposited amount and outstanding liability increase by the deposited value.

When the buyer releases payment or the arbiter resolves a dispute, the amount becomes claimable by the appropriate recipient. The liability remains outstanding until that recipient withdraws.

When a recipient withdraws, their claim is cleared and the outstanding liability decreases by the withdrawn amount.

This separates the decision about who receives the funds from the actual transfer of ETH.

## Security features

* Solidity compiler version is pinned to `0.8.24`.
* OpenZeppelin `ReentrancyGuard` protects withdrawals.
* Role checks prevent unauthorized state transitions.
* Constructor checks reject zero addresses and overlapping roles.
* Funding is restricted to the buyer and only permitted once.
* Disputes can only be raised by the buyer or seller while funded.
* Only the arbiter can resolve a dispute.
* Cancellation requires approval from both buyer and seller before funding.
* Pull payments prevent the contract from making an external payment during release or dispute resolution.
* Withdrawal follows checks-effects-interactions: the claim and liability are updated before the external ETH transfer.
* A failed withdrawal reverts the transaction, restoring the previous accounting state.
* No `tx.origin`, timestamp equality checks, or unbounded loops are used.

## Local network

The project uses Anvil as its local Ethereum development network.

The default RPC endpoint is:

```text
http://127.0.0.1:8545
```

The local chain ID is:

```text
31337
```

The demonstration uses the first three Anvil accounts as buyer, seller, and arbiter. An additional account is used as an unauthorized caller in tests.

These accounts and private keys are for local development only. They must never be used with real funds or deployed as production identities.

## Test coverage

The test suite checks:

* Initial contract state and zero initial liabilities.
* Successful funding and rejection of zero-value or repeated funding.
* Buyer-only release.
* Buyer and seller dispute permissions.
* Arbiter-only dispute resolution.
* Rejection of invalid state transitions.
* Mutual cancellation before funding.
* Rejection of cancellation after funding.
* Claim creation and successful withdrawal.
* Rejection of withdrawals without a claim.
* Accounting consistency between contract balance and outstanding liabilities.
* Constructor validation for zero addresses and overlapping roles.
* Deployment address, bytecode, receipt status, and gas information.
* Fuzzed funding amounts and funding caller roles.

Run the complete suite with:

```bash
python test.py
```

## Generated artifacts and receipts

The compiler writes the contract artifact to:

```text
data/artifacts/Escrow.json
```

The artifact contains the contract ABI and bytecode used by the Python deployment code.

The demonstration reports transaction hashes, receipt status, gas usage, and the resulting account and contract balances.

All transactions are executed on a local Anvil chain. They are not broadcast to a public Ethereum network.