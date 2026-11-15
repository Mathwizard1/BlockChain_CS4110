
from __future__ import annotations

import json

from web3 import Web3
from web3.logs import DISCARD

from escrow import AnvilNode, EscrowClient, EscrowInteraction, deploy_contract
from escrow.util import DATA_DIR


RUN_FILE = DATA_DIR / "escrow_run.json"

AMOUNT = Web3.to_wei(1, "ether")


def save_results(results: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    RUN_FILE.write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )


def format_eth(amount: int) -> str:
    return f"{Web3.from_wei(amount, 'ether'):.6f} ETH"


def get_account_balances(client, roles: dict) -> dict:
    return {
        role: client.w3.eth.get_balance(address)
        for role, address in roles.items()
    }


def new_escrow(results: dict, name: str, client: EscrowClient):
    roles_before_deployment = client.get_role_accounts()

    starting_balances = get_account_balances(
        client,
        roles_before_deployment,
    )

    contract, receipt, roles = deploy_contract()

    escrow = EscrowInteraction(
        client,
        contract,
        roles,
    )

    deployed_bytecode = client.w3.eth.get_code(contract.address)

    bytecode_present = len(deployed_bytecode) > 0

    results["scenarios"][name] = {
        "contract_address": contract.address,
        "starting_account_balances": starting_balances,
        "deployment": {
            "transaction_hash": receipt["transactionHash"].hex(),
            "gas_used": receipt["gasUsed"],
            "status": receipt["status"],
            "contract_address": receipt["contractAddress"],
            "bytecode_present": bytecode_present,
            "bytecode_size": len(deployed_bytecode),
        },
        "post_deployment_account_balances": get_account_balances(
            client,
            roles,
        ),
        "steps": [],
    }

    print(f"\n{'=' * 60}")
    print(name)
    print(f"{'=' * 60}")

    print(f"Contract: {contract.address}")
    print(f"Initial state: {escrow.get_state()}")

    print("\n  Starting account balances (before deployment):")

    for role, balance in starting_balances.items():
        print(f"    {role:8}: {format_eth(balance)}")

    print("\n  Deployment:")
    print(f"    Status: {receipt['status']}")
    print(f"    Gas used: {receipt['gasUsed']:,}")
    print(f"    Bytecode present: {bytecode_present}")
    print(f"    Bytecode size: {len(deployed_bytecode):,} bytes")

    print("\n  Account balances after deployment:")

    for role, balance in results["scenarios"][name][
        "post_deployment_account_balances"
    ].items():
        print(f"    {role:8}: {format_eth(balance)}")

    if not bytecode_present:
        print("    WARNING: No deployed bytecode found at contract address.")

    if receipt["status"] != 1:
        print("    WARNING: Deployment transaction was unsuccessful.")

    save_results(results)

    return escrow, roles, results["scenarios"][name]


def record_step(
    results,
    escrow,
    roles,
    scenario,
    action,
    receipt,
    expected_events,
):
    decoded_events = {}

    for event_name in expected_events:
        event_logs = getattr(
            escrow.contract.events,
            event_name,
        )().process_receipt(
            receipt,
            errors=DISCARD,
        )

        decoded_events[event_name] = len(event_logs)

        if not event_logs:
            print(
                f"    WARNING: Expected event was not emitted: {event_name}"
            )

    accounting = escrow.get_accounting()

    accounting_status = (
        "VALID" if accounting["accounting_valid"] else "WARNING"
    )

    snapshot = {
        "action": action,
        "transaction_hash": receipt["transactionHash"].hex(),
        "status": receipt["status"],
        "gas_used": receipt["gasUsed"],
        "state": escrow.get_state(),
        "contract_balance": escrow.get_contract_balance(),
        "outstanding_liability": escrow.get_outstanding_liability(),
        "deposited_amount": escrow.get_deposited_amount(),
        "claimable": {
            role: escrow.get_claimable(address)
            for role, address in roles.items()
        },
        "account_balances": {
            role: escrow.get_account_balance(address)
            for role, address in roles.items()
        },
        "accounting_valid": accounting["accounting_valid"],
        "events": decoded_events,
    }

    scenario["steps"].append(snapshot)

    print(f"\n  Action: {action}")
    print(f"    Transaction status: {snapshot['status']}")
    print(f"    State: {snapshot['state']}")
    print(f"    Gas used: {snapshot['gas_used']:,}")

    print("\n    Contract accounting:")
    print(
        f"      Contract balance: "
        f"{format_eth(snapshot['contract_balance'])}"
    )
    print(
        f"      Outstanding liability: "
        f"{format_eth(snapshot['outstanding_liability'])}"
    )
    print(
        f"      Original deposit: "
        f"{format_eth(snapshot['deposited_amount'])}"
    )
    print(f"      Accounting: {accounting_status}")

    print("\n    Claimable amounts:")

    for role, amount in snapshot["claimable"].items():
        print(f"      {role:8}: {format_eth(amount)}")

    print("\n    Account balances:")

    for role, balance in snapshot["account_balances"].items():
        print(f"      {role:8}: {format_eth(balance)}")

    print(f"\n    Events: {decoded_events}")

    if snapshot["status"] != 1:
        print("    WARNING: Transaction was unsuccessful.")

    if not accounting["accounting_valid"]:
        print(
            "    WARNING: Contract balance does not match "
            "outstanding liability."
        )

    save_results(results)


def print_final_state(escrow, roles):
    print("\n  Final escrow state:")
    print(f"    State: {escrow.get_state()}")

    print(
        f"    Contract balance: "
        f"{format_eth(escrow.get_contract_balance())}"
    )

    print(
        f"    Outstanding liability: "
        f"{format_eth(escrow.get_outstanding_liability())}"
    )

    print("\n  Final claimable amounts:")

    for role, address in roles.items():
        amount = escrow.get_claimable(address)
        print(f"    {role:8}: {format_eth(amount)}")


def restore_scenario_state(client, snapshot_id: str) -> str:
    snapshot_id = client.reset_to_snapshot(snapshot_id)

    print("\n  Blockchain restored to the initial snapshot.")
    print("  Account balances and contract deployments have been reset.")

    return snapshot_id


def main() -> None:
    results = {
        "chain_id": 31337,
        "unit": "wei",
        "scenarios": {},
    }

    with AnvilNode():

        client = EscrowClient()

        # Initial snapshot: all scenarios start from this blockchain state.
        snapshot_id = client.take_snapshot()

        print("Anvil started.")
        print(f"Chain ID: {client.w3.eth.chain_id}")
        print(f"RPC: {client.w3.provider.endpoint_uri}") # type: ignore

        # Scenario 1: Buyer funds and releases payment to seller.

        escrow, roles, scenario = new_escrow(
            results,
            "release_to_seller",
            client,
        )

        receipt = escrow.fund(AMOUNT)
        record_step(
            results, escrow, roles, scenario,
            "buyer_funds", receipt, ["Funded"],
        )

        receipt = escrow.release()
        record_step(
            results, escrow, roles, scenario,
            "buyer_releases", receipt, ["Released"],
        )

        receipt = escrow.withdraw(roles["seller"])
        record_step(
            results, escrow, roles, scenario,
            "seller_withdraws", receipt, ["Withdrawn"],
        )

        print_final_state(escrow, roles)

        snapshot_id = restore_scenario_state(client, snapshot_id)

        # Scenario 2: Seller disputes; arbiter resolves in favour of buyer.

        escrow, roles, scenario = new_escrow(
            results,
            "seller_disputes_resolved_to_buyer",
            client,
        )

        receipt = escrow.fund(AMOUNT)
        record_step(
            results, escrow, roles, scenario,
            "buyer_funds", receipt, ["Funded"],
        )

        receipt = escrow.dispute(roles["seller"])
        record_step(
            results, escrow, roles, scenario,
            "seller_disputes", receipt, ["Disputed"],
        )

        receipt = escrow.resolve_to_buyer()
        record_step(
            results, escrow, roles, scenario,
            "arbiter_resolves_to_buyer", receipt, ["Resolved"],
        )

        receipt = escrow.withdraw(roles["buyer"])
        record_step(
            results, escrow, roles, scenario,
            "buyer_withdraws", receipt, ["Withdrawn"],
        )

        print_final_state(escrow, roles)

        snapshot_id = restore_scenario_state(client, snapshot_id)

        # Scenario 3: Buyer disputes; arbiter resolves in favour of seller.

        escrow, roles, scenario = new_escrow(
            results,
            "buyer_disputes_resolved_to_seller",
            client,
        )

        receipt = escrow.fund(AMOUNT)
        record_step(
            results, escrow, roles, scenario,
            "buyer_funds", receipt, ["Funded"],
        )

        receipt = escrow.dispute(roles["buyer"])
        record_step(
            results, escrow, roles, scenario,
            "buyer_disputes", receipt, ["Disputed"],
        )

        receipt = escrow.resolve_to_seller()
        record_step(
            results, escrow, roles, scenario,
            "arbiter_resolves_to_seller", receipt, ["Resolved"],
        )

        receipt = escrow.withdraw(roles["seller"])
        record_step(
            results, escrow, roles, scenario,
            "seller_withdraws", receipt, ["Withdrawn"],
        )

        print_final_state(escrow, roles)

        snapshot_id = restore_scenario_state(client, snapshot_id)

        # Scenario 4: Buyer and seller mutually approve cancellation.

        escrow, roles, scenario = new_escrow(
            results,
            "mutual_cancellation",
            client,
        )

        receipt = escrow.approve_cancellation(roles["buyer"])
        record_step(
            results, escrow, roles, scenario,
            "buyer_approves_cancellation",
            receipt,
            ["CancellationApproved"],
        )

        receipt = escrow.approve_cancellation(roles["seller"])
        record_step(
            results, escrow, roles, scenario,
            "seller_approves_cancellation",
            receipt,
            ["CancellationApproved", "Cancelled"],
        )

        print_final_state(escrow, roles)

        # Final execution summary.

        save_results(results)

        print(f"\n{'=' * 60}")
        print("FINAL EXECUTION SUMMARY")
        print(f"{'=' * 60}")

        for name, scenario in results["scenarios"].items():
            action_gas = sum(
                step["gas_used"]
                for step in scenario["steps"]
            )

            deployment_gas = scenario["deployment"]["gas_used"]

            print(f"\n{name}")
            print(f"  Contract: {scenario['contract_address']}")
            print(f"  Transactions: {len(scenario['steps'])}")
            print(f"  Deployment gas: {deployment_gas:,}")
            print(f"  Action gas: {action_gas:,}")
            print(f"  Total gas: {deployment_gas + action_gas:,}")

        print(f"\nExecution record saved to: {RUN_FILE}")


if __name__ == "__main__":
    main()
