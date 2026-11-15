# Assignment 7 Report — Solidity Escrow

## 1. Scope and Overview

This project implements an educational ETH escrow contract using Solidity 0.8.24.

The contract models a transaction between a buyer and seller, with an independent arbiter responsible for resolving disputes. The buyer deposits ETH into the contract. The buyer can release the payment to the seller, or either the buyer or seller can raise a dispute. Once a dispute is raised, only the arbiter can decide whether the funds should be returned to the buyer or paid to the seller.

The contract also supports mutual cancellation before funding. Both the buyer and seller must approve cancellation for the escrow to enter the `Cancelled` state.

The implementation includes:

* Solidity escrow contract and supporting state, error, and event definitions.
* Python compilation and artifact generation.
* Local Anvil deployment and interaction.
* Automated unit and fuzz tests.
* An end-to-end execution script.
* Local transaction receipts and gas information.
* A state-machine description and threat model.

Installation and execution instructions are documented in `README.md`.

## 2. Architecture and File Responsibilities

The project separates the Solidity business logic from the Python tooling used to compile, deploy, test, and interact with the contract.

### 2.1 Solidity contracts

| File | Responsibility |
| :--- | :--- |
| `contracts/Escrow.sol` | Main contract containing the escrow logic and state transitions. |
| `contracts/EscrowState.sol` | Defines the `State` enumeration. |
| `contracts/EscrowErrors.sol` | Defines custom errors for rejected operations. |
| `contracts/EscrowEvents.sol` | Defines events emitted by escrow operations. |

`Escrow.sol` inherits the supporting contracts. Only the main `Escrow` contract is deployed.

The separation keeps the state definitions, errors, and events visible without moving the essential escrow behavior into external or copied code.

### 2.2 Python tooling

| File | Responsibility |
| :--- | :--- |
| `src/escrow/util.py` | Project configuration, paths, version constants, and exception definitions. |
| `src/escrow/compiler.py` | Loads and compiles Solidity source files and generates the contract artifact. |
| `src/escrow/client.py` | Manages the local Anvil process, RPC connection, accounts, and chain snapshots. |
| `src/escrow/deploy.py` | Deploys the compiled contract and checks the deployment receipt and constructor values. |
| `src/escrow/interaction.py` | Wraps contract calls and exposes convenient Python methods for escrow operations. |

The Python code uses Web3.py to communicate with the local Ethereum node. The compiler uses `py-solc-x` with Solidity version `0.8.24`.

### 2.3 Tests and execution

The `tests/` directory contains separate tests for utilities, compilation, the local client, deployment, interaction, and contract behavior.

`conftest.py` provides shared fixtures. Anvil is started for the test session, and snapshots allow individual tests to restore the chain to a known state.

`test.py` is the single test-suite entry point:

```bash
python test.py
```

`run.py` performs an end-to-end demonstration and writes its execution results to `data/escrow_run.json`.

## 3. Roles and State Machine

### 3.1 Roles

The contract defines three immutable roles:

| Role | Permissions |
| :--- | :--- |
| Buyer | Fund the escrow, release funds to the seller, raise a dispute, approve cancellation, and withdraw funds owed to the buyer. |
| Seller | Raise a dispute, approve cancellation, and withdraw funds owed to the seller. |
| Arbiter | Resolve a dispute in favor of the buyer or seller. |

The constructor rejects:

* A zero address for any role.
* The same address being assigned to multiple roles.

The role addresses are immutable after deployment.

### 3.2 State transitions

The escrow has seven states:

| State | Description |
| :--- | :--- |
| `Created` | Escrow deployed but not funded. |
| `Funded` | Buyer has deposited ETH. |
| `Released` | Buyer has authorized payment to the seller. |
| `Disputed` | Buyer or seller has raised a dispute. |
| `ResolvedToBuyer` | Arbiter has assigned the funds to the buyer. |
| `ResolvedToSeller` | Arbiter has assigned the funds to the seller. |
| `Cancelled` | Buyer and seller have mutually approved cancellation before funding. |

The permitted transitions are:

```mermaid
stateDiagram-v2
    [*] --> Created

    Created --> Funded: Buyer funds
    Created --> Cancelled: Both approve cancellation

    Funded --> Released: Buyer releases
    Funded --> Disputed: Buyer or seller disputes

    Disputed --> ResolvedToBuyer: Arbiter resolves to buyer
    Disputed --> ResolvedToSeller: Arbiter resolves to seller

    Released --> [*]
    ResolvedToBuyer --> [*]
    ResolvedToSeller --> [*]
    Cancelled --> [*]
```

The terminal states are `Released`, `ResolvedToBuyer`, `ResolvedToSeller`, and `Cancelled`.

No further escrow state transition is permitted from a terminal state.

A withdrawal is not a state transition. It is the settlement of a claim created by a successful release or dispute resolution.

### 3.3 Cancellation

Cancellation is only possible while the escrow is in `Created`.

The buyer and seller independently call `approveCancellation()`. The contract records each approval. When both approvals have been received, the state changes to `Cancelled`.

This prevents either party from unilaterally cancelling an escrow and prevents cancellation after funds have been deposited.

## 4. Funding and Liability Accounting

The contract uses a pull-payment model.

Instead of transferring ETH immediately when the buyer releases payment or when the arbiter resolves a dispute, the contract records the amount owed to the recipient. The recipient later calls `withdraw()` to collect the amount.

Three variables represent the accounting model:

| Variable | Meaning |
| :--- | :--- |
| `depositedAmount` | Original amount deposited by the buyer. |
| `outstandingLiability` | Total amount the contract currently owes to claimants. |
| `claimable[address]` | Amount that a particular address can withdraw. |

### 4.1 Funding

When the buyer calls `fund()`:

1. The caller is checked against the buyer address.
2. The state must be `Created`.
3. The deposited value must be greater than zero.
4. The escrow must not have been funded already.
5. The deposited amount and outstanding liability are updated.
6. The state changes to `Funded`.

The contract records the full deposited value as an outstanding liability.

### 4.2 Release

When the buyer calls `release()`:

1. The caller must be the buyer.
2. The state must be `Funded`.
3. The deposited amount is credited to the seller's claimable balance.
4. The state changes to `Released`.

No ETH is transferred during this operation. The seller must withdraw separately.

### 4.3 Dispute resolution

Either the buyer or seller can call `dispute()` while the escrow is `Funded`.

The state changes to `Disputed`. Only the arbiter can then call one of the resolution functions:

* `resolveToBuyer()` credits the buyer's claimable balance.
* `resolveToSeller()` credits the seller's claimable balance.

Both functions move the escrow into a terminal state. Neither function transfers ETH directly.

### 4.4 Withdrawal

The recipient calls `withdraw()` to collect their claim.

The function:

1. Reads the caller's claimable amount.
2. Rejects the operation if the amount is zero.
3. Clears the caller's claim.
4. Decreases `outstandingLiability`.
5. Transfers ETH to the caller.
6. Emits the `Withdrawn` event.

The claim and liability are updated before the external ETH transfer. If the transfer fails, the transaction reverts, so the earlier updates are also reverted.

### 4.5 Accounting invariant

The main accounting invariant is:

```solidity
address(escrow).balance == outstandingLiability
```

The invariant should hold after every successful tested action.

For example, after funding:

```text
Contract balance       = deposited amount
Outstanding liability  = deposited amount
```

After release or dispute resolution, the ETH remains in the contract and the liability remains outstanding. Only the identity of the claimant changes.

After a successful withdrawal:

```text
Contract balance       = previous balance - withdrawn amount
Outstanding liability  = previous liability - withdrawn amount
```

`depositedAmount` is historical and does not decrease after withdrawal. This allows the original deposit to remain available for inspection while `outstandingLiability` tracks the current amount owed.

The test suite checks the contract balance against the recorded liability after relevant operations.

## 5. Security and Implementation Decisions

### 5.1 Solidity version

The contract uses:

```solidity
pragma solidity 0.8.24;
```

Solidity 0.8.x provides built-in arithmetic overflow and underflow checks. The compiler version is pinned so that the project uses a consistent compilation environment.

### 5.2 OpenZeppelin ReentrancyGuard

The withdrawal function uses OpenZeppelin's maintained `ReentrancyGuard` component:

```solidity
function withdraw() external nonReentrant
```

This prevents a recipient from recursively entering the withdrawal function during an external ETH transfer.

The project uses the OpenZeppelin package installed locally through npm rather than copying the guard implementation into the project.

### 5.3 Checks-effects-interactions

The withdrawal function follows checks-effects-interactions:

* **Checks**: Verify that the caller has a nonzero claim.
* **Effects**: Clear the claim and reduce outstanding liability.
* **Interactions**: Transfer ETH to the recipient.

If the external call fails, the function reverts with `WithdrawalFailed()`. Solidity transaction atomicity restores the claim and liability updates.

### 5.4 Pull payments

The release and resolution functions do not directly send ETH to recipients.

Instead, they update `claimable[address]`. The recipient chooses when to withdraw.

This avoids making an external payment call during the main escrow state transition and prevents a recipient's fallback behavior from blocking release or dispute resolution.

### 5.5 Avoided patterns

The implementation does not use:

* `tx.origin` for authorization.
* Unbounded loops.
* Timestamp equality checks.
* Unchecked low-level ETH transfers.
* Immediate external payment calls during release or dispute resolution.

## 6. Testing and Acceptance Checks

The complete test suite is run with:

```bash
python test.py
```

The suite uses `pytest` and Hypothesis. Tests are separated by project responsibility so that compilation, deployment, Python interactions, and contract behavior can be checked independently.

### 6.1 Contract behavior

The contract tests cover:

* Initial state and initial accounting.
* Successful buyer funding.
* Rejection of unauthorized funding.
* Rejection of zero-value funding.
* Rejection of repeated funding.
* Successful buyer release.
* Rejection of release before funding.
* Rejection of release by non-buyers.
* Successful disputes by buyer and seller.
* Rejection of disputes by unauthorized callers.
* Rejection of disputes outside the funded state.
* Arbiter resolution in favor of either party.
* Rejection of resolution by non-arbiters.
* Rejection of resolution without a dispute.
* Mutual cancellation.
* Rejection of cancellation after funding.
* Successful withdrawal.
* Rejection of withdrawal without a claim.
* Rejection of repeated withdrawal.
* Preservation of the original deposited amount.

### 6.2 Accounting acceptance check

The tests compare:

```python
w3.eth.get_balance(contract.address)
```

against:

```python
contract.functions.outstandingLiability().call()
```

The expected result is equality after each relevant successful action.

This verifies that the contract does not create an unrecorded liability or retain ETH after its recorded liabilities have been settled.

### 6.3 Unauthorized fund redirection

Tests verify that:

* Only the buyer can fund the escrow.
* Only the buyer can release payment.
* Only the buyer or seller can raise a dispute.
* Only the arbiter can resolve a dispute.
* A caller cannot withdraw another account's claim through `withdraw()`, because the function always uses `msg.sender` to select the claim.

Unauthorized operations must revert without changing the escrow state or redirecting funds.

### 6.4 Terminal states and repeated payment

The tests verify that terminal states reject further escrow state transitions.

The release and resolution functions cannot be used repeatedly to create another claim. A claim is also cleared before withdrawal, preventing the same claim from being withdrawn twice.

The withdrawal function is deliberately independent of the escrow state because a valid recipient may need to withdraw after the escrow has entered a terminal state.

### 6.5 Fuzz testing

Hypothesis is used to test funding with multiple generated deposit amounts and caller roles.

The funding amount tests verify that accepted amounts are recorded correctly in both `depositedAmount` and `outstandingLiability`.

The caller-role tests verify that only the buyer can fund the contract. Seller, arbiter, and outsider funding attempts must fail.

Each generated example uses a fresh deployment and restores the local chain with an Anvil snapshot.

### 6.6 Deployment acceptance checks

Deployment tests check:

* Successful deployment receipt.
* Valid deployed contract address.
* Presence of deployed bytecode.
* Correct constructor role addresses.
* Initial state equal to `Created`.
* Zero initial contract balance.
* Zero initial outstanding liability.
* Availability of transaction gas information.

## 7. Local Deployment and Transaction Receipts

The project uses Anvil as a local Ethereum development network.

The default configuration is:

| Setting | Value |
| :--- | :--- |
| RPC endpoint | `http://127.0.0.1:8545` |
| Chain ID | `31337` |
| Solidity version | `0.8.24` |
| OpenZeppelin Contracts | `5.6.1` |
| Foundry version | `1.9.0` |

The Python deployment script compiles the contract artifact and deploys `Escrow` using the first three local Anvil accounts as buyer, seller, and arbiter.

The end-to-end script exercises the following scenarios:

| Scenario | Actions |
| :--- | :--- |
| Successful release | Buyer funds, buyer releases, seller withdraws. |
| Dispute resolved to buyer | Buyer funds, seller disputes, arbiter resolves to buyer, buyer withdraws. |
| Dispute resolved to seller | Buyer funds, buyer disputes, arbiter resolves to seller, seller withdraws. |
| Mutual cancellation | Buyer and seller approve cancellation before funding. |

The script reports:

* Deployment transaction receipt.
* Contract address.
* Deployment gas usage.
* Transaction hashes and receipt statuses.
* Gas usage for escrow operations.
* Account balances.
* Contract balance and outstanding liability.
* Claimable balances.
* Emitted events.

The local execution results are written to:

```text
data/escrow_run.json
```

This file is the machine-readable record of the local demonstration. The exact transaction hashes, balances, and gas values depend on the local execution and should be taken from the generated receipt file rather than hardcoded into this report.

## 8. Gas Report

Gas usage is measured from transaction receipts returned by the local Anvil node.

The deployment and interaction scripts report the `gasUsed` field from each receipt.

The following table identifies the operations measured by the demonstration:

| Operation | Transaction | Gas measurement |
| :--- | :--- | :--- |
| Contract deployment | Constructor | Recorded in deployment receipt. |
| Funding | `fund()` | Recorded in funding receipt. |
| Release | `release()` | Recorded in release receipt. |
| Dispute | `dispute()` | Recorded in dispute receipt. |
| Resolve to buyer | `resolveToBuyer()` | Recorded in resolution receipt. |
| Resolve to seller | `resolveToSeller()` | Recorded in resolution receipt. |
| Cancellation approval | `approveCancellation()` | Recorded for each approval. |
| Withdrawal | `withdraw()` | Recorded in withdrawal receipt. |

Gas consumption can vary with compiler settings, contract bytecode, and the execution environment.

The actual measured values should be read from `data/escrow_run.json` after running:

```bash
python run.py
```

No fixed gas values are assumed in this report.

## 9. Threat Model

The contract is designed for an educational local Ethereum environment. It demonstrates access control, state validation, liability accounting, and safer payment handling. It is not presented as a production-audited escrow system.

### 9.1 Unauthorized state transitions

* **Threat**: An outsider or a party without the required role attempts to fund, release, dispute, or resolve an escrow.
* **Mitigation**: Every state-changing function checks `msg.sender` against the appropriate immutable role address. Invalid callers revert with `Unauthorized()`.
* **Remaining limitation**: The contract does not implement a broader role-management system. The three role addresses cannot be changed after deployment.

### 9.2 Unauthorized fund redirection

* **Threat**: A malicious caller attempts to redirect the deposited ETH to an address other than the intended recipient.
* **Mitigation**: The buyer can only release funds to the fixed seller address. The arbiter can resolve a dispute only to the fixed buyer or seller address. The recipient of a claim is selected by the contract, not supplied as an arbitrary withdrawal destination.
* **Remaining limitation**: If a buyer, seller, or arbiter address is compromised, an attacker controlling that address can exercise its assigned permissions.

### 9.3 Reentrancy

* **Threat**: A recipient contract attempts to call `withdraw()` recursively during an ETH transfer.
* **Mitigation**: `withdraw()` uses OpenZeppelin's `ReentrancyGuard`. It also clears the claim and reduces the outstanding liability before making the external transfer.
* **Remaining limitation**: This implementation has not been presented as a formal security audit. A dedicated malicious-recipient test would provide additional evidence that the reentrancy defense behaves as intended.

### 9.4 Repeated funding and payment

* **Threat**: A buyer attempts to fund the same escrow more than once, or a party attempts to trigger multiple payments from one deposit.
* **Mitigation**: Funding is restricted to the `Created` state and checks that `depositedAmount` is zero. Release and resolution each require a specific non-terminal state and move the escrow into a terminal state. A claim is cleared before withdrawal.
* **Remaining limitation**: The contract is designed for one deposit and one final allocation. It does not support multiple installments or partial releases.

### 9.5 Accounting mismatch

* **Threat**: The contract holds ETH that is not represented by its recorded liabilities, or records liabilities greater than the ETH it holds.
* **Mitigation**: Funding increases both the contract balance and `outstandingLiability`. Release and resolution only allocate the existing liability to a claimant. Withdrawal reduces both the contract balance and the outstanding liability by the same amount. The test suite checks their equality after relevant actions.
* **Remaining limitation**: The equality invariant assumes ETH enters and leaves through the implemented contract operations. The project does not implement a recovery mechanism for unexpected balance changes or forced ETH transfers.

### 9.6 Failed ETH transfers

* **Threat**: A recipient cannot receive ETH, causing a payment operation to fail.
* **Mitigation**: The contract uses pull payments. Release and resolution only create a claim and do not require the recipient to accept ETH at that moment. If a withdrawal transfer fails, the transaction reverts and the claim is restored.
* **Remaining limitation**: A recipient whose address cannot successfully receive ETH may be unable to withdraw. The current contract does not support changing the recipient address or redirecting a claim.

### 9.7 Arbiter misconduct or compromise

* **Threat**: The arbiter intentionally resolves a dispute unfairly or an attacker gains control of the arbiter account.
* **Mitigation**: The arbiter's authority is explicit and limited to choosing between the buyer and seller after a dispute. The arbiter cannot change the recipient to an arbitrary third-party address.
* **Remaining limitation**: The contract does not prove whether the arbiter's decision is fair or correct. The arbiter is a trusted party in this design. A compromised arbiter can decide the dispute in favor of either participant.

### 9.8 Buyer or seller denial of service

* **Threat**: One party refuses to approve cancellation or one participant refuses to cooperate during a dispute.
* **Mitigation**: Cancellation requires mutual approval, while dispute resolution can be performed by the arbiter without requiring further buyer or seller approval.
* **Remaining limitation**: The contract has no dispute deadline or automatic timeout. If the arbiter becomes unavailable, a disputed escrow can remain unresolved indefinitely.

### 9.9 Private-key compromise

* **Threat**: A participant's private key is stolen or exposed.
* **Mitigation**: The contract uses Ethereum transaction signatures and checks the recovered caller address through `msg.sender`. It does not store private keys.
* **Remaining limitation**: The contract cannot distinguish the legitimate owner from an attacker who controls the same private key. Local Anvil accounts are development-only and must not be used for real funds.

### 9.10 Dependency and compiler risk

* **Threat**: A vulnerable dependency or inconsistent compiler version affects contract behavior.
* **Mitigation**: Solidity is pinned to `0.8.24`, and the project uses OpenZeppelin Contracts `5.6.1` for `ReentrancyGuard`. Dependencies are installed locally and are not copied into the main contract.
* **Remaining limitation**: Pinning versions improves reproducibility but does not guarantee that every dependency is free of vulnerabilities. Production use would require dependency review, compiler verification, and an independent audit.

## 10. Optional EIP-712 Extension

The current implementation does not include EIP-712 typed-data approvals or a time-bounded recovery mechanism.

These are optional extensions and are not part of the current contract's verified behavior.

An EIP-712 gas-sponsored release could allow the buyer to sign a typed release authorization while a relayer submits the transaction and pays the gas.

Such an extension would need:

* A typed-data structure defining the release authorization.
* A domain separator binding the signature to the chain and escrow contract.
* A nonce to prevent replay of an authorization.
* A deadline to limit how long the signature remains valid.
* Signature verification against the buyer address.
* A state check ensuring that the escrow is still funded.

The domain binding prevents a signature intended for one contract or chain from being reused in another context. The nonce prevents repeated use of the same authorization, while the deadline limits the period in which a relayer can submit it.

This changes the trust assumptions: the buyer trusts the relayer to submit the signed authorization as intended, but the relayer should not be able to change its meaning or redirect the payment. The buyer's signature authorizes the specific typed action, not arbitrary contract behavior.

A time-bounded recovery path would introduce different assumptions. It would need a clearly defined timeout, an authorized recovery actor, and rules preventing recovery from conflicting with an existing release or dispute resolution.

Neither extension should be considered implemented until its contract code and replay-protection tests are added.