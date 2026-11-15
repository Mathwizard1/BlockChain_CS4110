from web3 import Web3

from escrow.deploy import deploy_contract

from conftest import print_result


@print_result
def test_deploy_contract(snapshot, client):
    contract, receipt, roles = deploy_contract()

    assert receipt["status"] == 1
    assert receipt["contractAddress"] == contract.address

    assert contract.functions.buyer().call() == roles["buyer"]
    assert contract.functions.seller().call() == roles["seller"]
    assert contract.functions.arbiter().call() == roles["arbiter"]


@print_result
def test_deployed_contract_has_bytecode(snapshot, client):
    contract, receipt, roles = deploy_contract()

    deployed_bytecode = client.w3.eth.get_code(contract.address)

    assert len(deployed_bytecode) > 0


@print_result
def test_deployed_contract_has_correct_initial_state(snapshot, client):
    contract, receipt, roles = deploy_contract()

    # Created = 0
    assert contract.functions.state().call() == 0


@print_result
def test_deployed_contract_has_zero_initial_liability(snapshot, client):
    contract, receipt, roles = deploy_contract()

    assert contract.functions.depositedAmount().call() == 0
    assert contract.functions.outstandingLiability().call() == 0

    contract_balance = client.w3.eth.get_balance(contract.address)

    assert contract_balance == 0


@print_result
def test_deployment_receipt_contains_gas_information(snapshot, client):
    contract, receipt, roles = deploy_contract()

    assert receipt["gasUsed"] > 0
    assert receipt["transactionHash"] is not None
    assert receipt["contractAddress"] == contract.address

    assert receipt["status"] == 1


@print_result
def test_deployment_uses_correct_constructor_roles(snapshot, client):
    contract, receipt, roles = deploy_contract()

    assert contract.functions.buyer().call() == roles["buyer"]
    assert contract.functions.seller().call() == roles["seller"]
    assert contract.functions.arbiter().call() == roles["arbiter"]


@print_result
def test_deployment_initial_accounting_is_valid(snapshot, client):
    contract, receipt, roles = deploy_contract()

    contract_balance = client.w3.eth.get_balance(contract.address)
    liability = contract.functions.outstandingLiability().call()

    assert contract_balance == liability == 0


@print_result
def test_deployment_returns_valid_contract_address(snapshot, client):
    contract, receipt, roles = deploy_contract()

    assert Web3.is_address(contract.address)
    assert Web3.is_checksum_address(contract.address)

    deployed_bytecode = client.w3.eth.get_code(contract.address)

    assert deployed_bytecode != b""
