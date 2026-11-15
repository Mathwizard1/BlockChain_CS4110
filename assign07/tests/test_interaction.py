import pytest
from web3 import Web3

from escrow.util import TransactionError

from conftest import print_result


AMOUNT = Web3.to_wei(1, "ether")


@print_result
def test_interaction_funds_contract(escrow):
    receipt = escrow.fund(AMOUNT)

    assert receipt["status"] == 1
    assert escrow.get_state() == "Funded"
    assert escrow.get_deposited_amount() == AMOUNT


@print_result
def test_interaction_uses_buyer_by_default(escrow, roles):
    escrow.fund(AMOUNT)

    assert escrow.get_account_balance(roles["buyer"]) < Web3.to_wei(
        10, "ether"
    )


@print_result
def test_interaction_rejects_unauthorized_funding(escrow, roles):
    with pytest.raises(TransactionError):
        escrow.fund(AMOUNT, caller=roles["seller"])

    assert escrow.get_state() == "Created"
    assert escrow.get_contract_balance() == 0


@print_result
def test_interaction_releases_payment(escrow, roles):
    escrow.fund(AMOUNT)
    receipt = escrow.release()

    assert receipt["status"] == 1
    assert escrow.get_state() == "Released"
    assert escrow.get_claimable(roles["seller"]) == AMOUNT


@print_result
def test_interaction_disputes_payment(escrow, roles):
    escrow.fund(AMOUNT)
    receipt = escrow.dispute(roles["seller"])

    assert receipt["status"] == 1
    assert escrow.get_state() == "Disputed"


@print_result
def test_interaction_resolves_to_buyer(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["seller"])

    receipt = escrow.resolve_to_buyer()

    assert receipt["status"] == 1
    assert escrow.get_state() == "ResolvedToBuyer"
    assert escrow.get_claimable(roles["buyer"]) == AMOUNT


@print_result
def test_interaction_resolves_to_seller(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.dispute(roles["buyer"])

    receipt = escrow.resolve_to_seller()

    assert receipt["status"] == 1
    assert escrow.get_state() == "ResolvedToSeller"
    assert escrow.get_claimable(roles["seller"]) == AMOUNT


@print_result
def test_interaction_approves_cancellation(escrow, roles):
    escrow.approve_cancellation(roles["buyer"])
    escrow.approve_cancellation(roles["seller"])

    assert escrow.get_state() == "Cancelled"


@print_result
def test_interaction_withdraws_payment(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()

    receipt = escrow.withdraw(roles["seller"])

    assert receipt["status"] == 1
    assert escrow.get_claimable(roles["seller"]) == 0
    assert escrow.get_contract_balance() == 0


@print_result
def test_interaction_accounting_before_funding(escrow):
    accounting = escrow.get_accounting()

    assert accounting["contract_balance"] == 0
    assert accounting["outstanding_liability"] == 0
    assert accounting["accounting_valid"] is True


@print_result
def test_interaction_accounting_after_funding(escrow):
    escrow.fund(AMOUNT)

    accounting = escrow.get_accounting()

    assert accounting["contract_balance"] == AMOUNT
    assert accounting["outstanding_liability"] == AMOUNT
    assert accounting["accounting_valid"] is True


@print_result
def test_interaction_accounting_after_withdrawal(escrow, roles):
    escrow.fund(AMOUNT)
    escrow.release()
    escrow.withdraw(roles["seller"])

    accounting = escrow.get_accounting()

    assert accounting["contract_balance"] == 0
    assert accounting["outstanding_liability"] == 0
    assert accounting["accounting_valid"] is True


@print_result
def test_interaction_returns_correct_state_id(escrow):
    assert escrow.get_state_id() == 0
    assert escrow.get_state() == "Created"


@print_result
def test_interaction_returns_correct_role(escrow, roles):
    assert escrow.get_role("buyer") == roles["buyer"]
    assert escrow.get_role("seller") == roles["seller"]
    assert escrow.get_role("arbiter") == roles["arbiter"]


@print_result
def test_interaction_rejects_unknown_role(escrow):
    with pytest.raises(ValueError):
        escrow.get_role("unknown")
