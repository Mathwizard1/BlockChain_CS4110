import pytest

from hypothesis import given, settings, strategies as st
from web3 import Web3

from conftest import print_result


AMOUNT = Web3.to_wei(1, "ether")


def must_revert(function):
    """Verify that a contract transaction reverts."""

    with pytest.raises(Exception):
        function()


def assert_accounting(contract, w3):
    """Verify contract balance equals recorded liabilities."""

    balance = w3.eth.get_balance(contract.address)
    liability = contract.functions.outstandingLiability().call()

    assert balance == liability


def deploy_fresh(client, roles):
    """Deploy a new contract for an individual fuzz example."""

    factory = client.w3.eth.contract(
        abi=client.artifact["abi"],
        bytecode=client.artifact["bytecode"],
    )

    tx_hash = factory.constructor(
        roles["buyer"],
        roles["seller"],
        roles["arbiter"],
    ).transact({
        "from": roles["buyer"],
    })

    receipt = client.w3.eth.wait_for_transaction_receipt(tx_hash)

    return client.get_contract(receipt["contractAddress"])


# ---------------------------------------------------------
# Initial state
# ---------------------------------------------------------

@print_result
def test_initial_state(escrow):
    assert escrow.get_state() == "Created"
    assert escrow.get_state_id() == 0


@print_result
def test_initial_accounting(escrow):
    assert escrow.get_contract_balance() == 0
    assert escrow.get_outstanding_liability() == 0
    assert escrow.get_deposited_amount() == 0


# ---------------------------------------------------------
# Valid state transitions
# ---------------------------------------------------------

@print_result
def test_created_to_funded(escrow, roles):
    escrow.fund(AMOUNT)

    assert escrow.get_state() == "Funded"
    assert escrow.get_deposited_amount() == AMOUNT
    assert escrow.get_outstanding_liability() == AMOUNT

    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_funded_to_released(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()

    assert escrow.get_state() == "Released"
    assert escrow.get_claimable(roles["seller"]) == AMOUNT

    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_funded_to_disputed_by_buyer(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["buyer"])

    assert escrow.get_state() == "Disputed"
    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_funded_to_disputed_by_seller(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["seller"])

    assert escrow.get_state() == "Disputed"
    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_disputed_to_resolved_to_buyer(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["seller"])
    escrow.resolve_to_buyer()

    assert escrow.get_state() == "ResolvedToBuyer"
    assert escrow.get_claimable(roles["buyer"]) == AMOUNT

    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_disputed_to_resolved_to_seller(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["buyer"])
    escrow.resolve_to_seller()

    assert escrow.get_state() == "ResolvedToSeller"
    assert escrow.get_claimable(roles["seller"]) == AMOUNT

    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_created_to_cancelled(escrow, roles):
    escrow.approve_cancellation(roles["buyer"])
    assert escrow.get_state() == "Created"

    escrow.approve_cancellation(roles["seller"])

    assert escrow.get_state() == "Cancelled"
    assert escrow.get_contract_balance() == 0
    assert escrow.get_outstanding_liability() == 0


# ---------------------------------------------------------
# Funding restrictions
# ---------------------------------------------------------

@pytest.mark.parametrize("role", ["seller", "arbiter"])
@print_result
def test_only_buyer_can_fund(escrow, roles, role):
    must_revert(
        lambda: escrow.contract.functions.fund().transact({
            "from": roles[role],
            "value": AMOUNT,
        })
    )

    assert escrow.get_state() == "Created"
    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_zero_funding_reverts(escrow, roles):
    must_revert(
        lambda: escrow.contract.functions.fund().transact({
            "from": roles["buyer"],
            "value": 0,
        })
    )

    assert escrow.get_state() == "Created"


@print_result
def test_funding_twice_reverts(escrow, roles):
    escrow.fund(AMOUNT)

    must_revert(
        lambda: escrow.contract.functions.fund().transact({
            "from": roles["buyer"],
            "value": AMOUNT,
        })
    )

    assert escrow.get_state() == "Funded"
    assert escrow.get_deposited_amount() == AMOUNT
    assert_accounting(escrow.contract, escrow.w3)


# ---------------------------------------------------------
# Release restrictions
# ---------------------------------------------------------

@print_result
def test_release_before_funding_reverts(escrow, roles):
    must_revert(
        lambda: escrow.contract.functions.release().transact({
            "from": roles["buyer"],
        })
    )

    assert escrow.get_state() == "Created"


@pytest.mark.parametrize("role", ["seller", "arbiter"])
@print_result
def test_only_buyer_can_release(escrow, roles, role):
    escrow.fund(AMOUNT)

    must_revert(
        lambda: escrow.contract.functions.release().transact({
            "from": roles[role],
        })
    )

    assert escrow.get_state() == "Funded"


@print_result
def test_release_twice_reverts(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()

    must_revert(
        lambda: escrow.contract.functions.release().transact({
            "from": roles["buyer"],
        })
    )

    assert escrow.get_state() == "Released"


# ---------------------------------------------------------
# Dispute restrictions
# ---------------------------------------------------------

@print_result
def test_outsider_cannot_dispute(escrow, client, roles):
    escrow.fund(AMOUNT)

    outsider = client.w3.eth.accounts[3]

    must_revert(
        lambda: escrow.contract.functions.dispute().transact({
            "from": outsider,
        })
    )

    assert escrow.get_state() == "Funded"


@print_result
def test_dispute_before_funding_reverts(escrow, roles):
    must_revert(
        lambda: escrow.contract.functions.dispute().transact({
            "from": roles["buyer"],
        })
    )

    assert escrow.get_state() == "Created"


@print_result
def test_dispute_after_release_reverts(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()

    must_revert(
        lambda: escrow.contract.functions.dispute().transact({
            "from": roles["seller"],
        })
    )

    assert escrow.get_state() == "Released"


# ---------------------------------------------------------
# Arbiter restrictions
# ---------------------------------------------------------

@print_result
def test_only_arbiter_can_resolve_to_buyer(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["seller"])

    must_revert(
        lambda: escrow.contract.functions.resolveToBuyer().transact({
            "from": roles["buyer"],
        })
    )

    must_revert(
        lambda: escrow.contract.functions.resolveToBuyer().transact({
            "from": roles["seller"],
        })
    )

    assert escrow.get_state() == "Disputed"


@print_result
def test_only_arbiter_can_resolve_to_seller(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["buyer"])

    must_revert(
        lambda: escrow.contract.functions.resolveToSeller().transact({
            "from": roles["buyer"],
        })
    )

    must_revert(
        lambda: escrow.contract.functions.resolveToSeller().transact({
            "from": roles["seller"],
        })
    )

    assert escrow.get_state() == "Disputed"


@print_result
def test_arbiter_cannot_resolve_without_dispute(escrow, roles):
    must_revert(
        lambda: escrow.contract.functions.resolveToBuyer().transact({
            "from": roles["arbiter"],
        })
    )

    must_revert(
        lambda: escrow.contract.functions.resolveToSeller().transact({
            "from": roles["arbiter"],
        })
    )

    assert escrow.get_state() == "Created"


# ---------------------------------------------------------
# Cancellation restrictions
# ---------------------------------------------------------

@print_result
def test_single_cancellation_approval_does_not_cancel(escrow, roles):
    escrow.approve_cancellation(roles["buyer"])

    assert escrow.get_state() == "Created"


@print_result
def test_duplicate_cancellation_approval_reverts(escrow, roles):
    escrow.approve_cancellation(roles["buyer"])

    must_revert(
        lambda: escrow.contract.functions.approveCancellation().transact({
            "from": roles["buyer"],
        })
    )

    assert escrow.get_state() == "Created"


@print_result
def test_cancellation_after_funding_reverts(escrow, roles):
    escrow.fund(AMOUNT)

    must_revert(
        lambda: escrow.contract.functions.approveCancellation().transact({
            "from": roles["buyer"],
        })
    )

    assert escrow.get_state() == "Funded"


@print_result
def test_funding_after_cancellation_reverts(escrow, roles):
    escrow.approve_cancellation(roles["buyer"])
    escrow.approve_cancellation(roles["seller"])

    must_revert(
        lambda: escrow.contract.functions.fund().transact({
            "from": roles["buyer"],
            "value": AMOUNT,
        })
    )

    assert escrow.get_state() == "Cancelled"


@print_result
def test_outsider_cannot_approve_cancellation(escrow, client):
    outsider = client.w3.eth.accounts[3]

    must_revert(
        lambda: escrow.contract.functions.approveCancellation().transact({
            "from": outsider,
        })
    )

    assert escrow.get_state() == "Created"


# ---------------------------------------------------------
# Withdrawal restrictions and settlement
# ---------------------------------------------------------

@print_result
def test_withdrawal_without_claim_reverts(escrow, roles):
    must_revert(
        lambda: escrow.contract.functions.withdraw().transact({
            "from": roles["buyer"],
        })
    )


@print_result
def test_only_intended_recipient_can_withdraw(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()

    must_revert(
        lambda: escrow.contract.functions.withdraw().transact({
            "from": roles["buyer"],
        })
    )

    assert escrow.get_claimable(roles["seller"]) == AMOUNT


@print_result
def test_buyer_withdraws_after_resolution(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["seller"])
    escrow.resolve_to_buyer()

    buyer_balance_before = escrow.get_account_balance(roles["buyer"])

    escrow.withdraw(roles["buyer"])

    buyer_balance_after = escrow.get_account_balance(roles["buyer"])

    assert buyer_balance_after > buyer_balance_before
    assert escrow.get_claimable(roles["buyer"]) == 0
    assert escrow.get_contract_balance() == 0
    assert escrow.get_outstanding_liability() == 0

    assert escrow.get_state() == "ResolvedToBuyer"
    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_seller_withdraws_after_release(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()

    seller_balance_before = escrow.get_account_balance(roles["seller"])

    escrow.withdraw(roles["seller"])

    seller_balance_after = escrow.get_account_balance(roles["seller"])

    assert seller_balance_after > seller_balance_before
    assert escrow.get_claimable(roles["seller"]) == 0
    assert escrow.get_contract_balance() == 0
    assert escrow.get_outstanding_liability() == 0

    assert escrow.get_state() == "Released"
    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_second_withdrawal_reverts(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()
    escrow.withdraw(roles["seller"])

    must_revert(
        lambda: escrow.contract.functions.withdraw().transact({
            "from": roles["seller"],
        })
    )

    assert escrow.get_state() == "Released"
    assert escrow.get_contract_balance() == 0


@print_result
def test_wrong_recipient_cannot_withdraw_resolved_funds(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["buyer"])
    escrow.resolve_to_buyer()

    must_revert(
        lambda: escrow.contract.functions.withdraw().transact({
            "from": roles["seller"],
        })
    )

    assert escrow.get_claimable(roles["buyer"]) == AMOUNT
    assert escrow.get_claimable(roles["seller"]) == 0
    assert_accounting(escrow.contract, escrow.w3)


# ---------------------------------------------------------
# Terminal state restrictions
# ---------------------------------------------------------

@print_result
def test_resolved_buyer_state_cannot_be_resolved_again(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["seller"])
    escrow.resolve_to_buyer()

    must_revert(
        lambda: escrow.contract.functions.resolveToSeller().transact({
            "from": roles["arbiter"],
        })
    )

    assert escrow.get_state() == "ResolvedToBuyer"


@print_result
def test_resolved_seller_state_cannot_be_resolved_again(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["buyer"])
    escrow.resolve_to_seller()

    must_revert(
        lambda: escrow.contract.functions.resolveToBuyer().transact({
            "from": roles["arbiter"],
        })
    )

    assert escrow.get_state() == "ResolvedToSeller"


@print_result
def test_cancelled_contract_cannot_be_funded_or_disputed(escrow, roles):
    escrow.approve_cancellation(roles["buyer"])
    escrow.approve_cancellation(roles["seller"])

    must_revert(
        lambda: escrow.contract.functions.fund().transact({
            "from": roles["buyer"],
            "value": AMOUNT,
        })
    )

    must_revert(
        lambda: escrow.contract.functions.dispute().transact({
            "from": roles["buyer"],
        })
    )

    assert escrow.get_state() == "Cancelled"


# ---------------------------------------------------------
# Constructor validation
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "buyer_index,seller_index,arbiter_index",
    [
        (0, 0, 2),
        (0, 1, 0),
        (0, 1, 1),
    ],
)
@print_result
def test_constructor_rejects_overlapping_roles(
    client,
    roles,
    buyer_index,
    seller_index,
    arbiter_index,
):
    accounts = client.get_accounts()

    factory = client.w3.eth.contract(
        abi=client.artifact["abi"],
        bytecode=client.artifact["bytecode"],
    )

    must_revert(
        lambda: factory.constructor(
            accounts[buyer_index],
            accounts[seller_index],
            accounts[arbiter_index],
        ).transact({
            "from": accounts[0],
        })
    )


@pytest.mark.parametrize(
    "invalid_role",
    ["buyer", "seller", "arbiter"],
)
@print_result
def test_constructor_rejects_zero_address(
    client,
    roles,
    invalid_role,
):
    addresses = {
        "buyer": roles["buyer"],
        "seller": roles["seller"],
        "arbiter": roles["arbiter"],
    }

    addresses[invalid_role] = "0x0000000000000000000000000000000000000000"

    factory = client.w3.eth.contract(
        abi=client.artifact["abi"],
        bytecode=client.artifact["bytecode"],
    )

    must_revert(
        lambda: factory.constructor(
            addresses["buyer"],
            addresses["seller"],
            addresses["arbiter"],
        ).transact({
            "from": roles["buyer"],
        })
    )


# ---------------------------------------------------------
# ETH accounting across state transitions
# ---------------------------------------------------------

@print_result
def test_dispute_does_not_transfer_eth(escrow, roles):
    escrow.fund(AMOUNT)

    buyer_before = escrow.get_account_balance(roles["buyer"])
    seller_before = escrow.get_account_balance(roles["seller"])

    escrow.dispute(roles["seller"])

    # The buyer did not send another transaction.
    assert escrow.get_account_balance(roles["buyer"]) == buyer_before

    # Seller paid gas for the dispute, but received no escrow ETH.
    assert escrow.get_account_balance(roles["seller"]) < seller_before

    assert escrow.get_contract_balance() == AMOUNT
    assert escrow.get_outstanding_liability() == AMOUNT

    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_resolution_does_not_transfer_eth(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["seller"])

    buyer_before = escrow.get_account_balance(roles["buyer"])

    escrow.resolve_to_buyer()

    # Resolution creates a claim; it does not pay the buyer.
    assert escrow.get_account_balance(roles["buyer"]) == buyer_before

    assert escrow.get_claimable(roles["buyer"]) == AMOUNT
    assert escrow.get_contract_balance() == AMOUNT
    assert escrow.get_outstanding_liability() == AMOUNT

    assert_accounting(escrow.contract, escrow.w3)


@print_result
def test_deposited_amount_is_historical(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()
    escrow.withdraw(roles["seller"])

    assert escrow.get_deposited_amount() == AMOUNT
    assert escrow.get_outstanding_liability() == 0


# ---------------------------------------------------------
# Hypothesis fuzz tests
# ---------------------------------------------------------


@settings(max_examples=15, deadline=None)
@given(
    amount=st.integers(
        min_value=1,
        max_value=Web3.to_wei(5, "ether"),
    )
)
def test_fuzz_funding_amounts(client, amount):
    roles = client.get_role_accounts()
    snapshot_id = client.take_snapshot()

    try:
        contract = deploy_fresh(client, roles)

        tx_hash = contract.functions.fund().transact({
            "from": roles["buyer"],
            "value": amount,
        })

        receipt = client.w3.eth.wait_for_transaction_receipt(tx_hash)

        assert receipt["status"] == 1
        assert contract.functions.depositedAmount().call() == amount
        assert contract.functions.outstandingLiability().call() == amount

        assert client.w3.eth.get_balance(contract.address) == amount

    finally:
        client.revert_snapshot(snapshot_id)


@settings(max_examples=10, deadline=None)
@given(
    role=st.sampled_from([
        "buyer",
        "seller",
        "arbiter",
        "outsider",
    ])
)
def test_fuzz_funding_caller_roles(client, role):
    roles = client.get_role_accounts()
    snapshot_id = client.take_snapshot()

    try:
        contract = deploy_fresh(client, roles)

        caller = (
            client.w3.eth.accounts[3]
            if role == "outsider"
            else roles[role]
        )

        if role == "buyer":
            tx_hash = contract.functions.fund().transact({
                "from": caller,
                "value": AMOUNT,
            })

            receipt = client.w3.eth.wait_for_transaction_receipt(tx_hash)

            assert receipt["status"] == 1
            assert contract.functions.state().call() == 1

        else:
            must_revert(
                lambda: contract.functions.fund().transact({
                    "from": caller,
                    "value": AMOUNT,
                })
            )

            assert contract.functions.state().call() == 0

    finally:
        client.revert_snapshot(snapshot_id)
