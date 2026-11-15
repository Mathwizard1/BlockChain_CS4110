from web3 import Web3

from escrow.util import CHAIN_ID, ConfigurationError

from conftest import print_result


@print_result
def test_client_connects_to_anvil(client):
    assert client.w3.is_connected()


@print_result
def test_client_uses_correct_chain_id(client):
    assert client.w3.eth.chain_id == CHAIN_ID


@print_result
def test_client_returns_accounts(client):
    accounts = client.get_accounts()

    assert len(accounts) >= 4

    for account in accounts:
        assert Web3.is_address(account)


@print_result
def test_client_maps_roles_correctly(client):
    roles = client.get_role_accounts()

    assert set(roles) == {"buyer", "seller", "arbiter"}

    assert roles["buyer"] == client.w3.eth.accounts[0]
    assert roles["seller"] == client.w3.eth.accounts[1]
    assert roles["arbiter"] == client.w3.eth.accounts[2]


@print_result
def test_anvil_accounts_start_with_ten_eth(client):
    expected_balance = Web3.to_wei(10, "ether")

    for address in client.get_accounts():
        assert client.w3.eth.get_balance(address) == expected_balance


@print_result
def test_client_loads_artifact(client):
    assert client.artifact["contractName"] == "Escrow"
    assert client.artifact["abi"]
    assert client.artifact["bytecode"]


@print_result
def test_client_creates_snapshot(client):
    snapshot_id = client.take_snapshot()

    assert snapshot_id is not None


@print_result
def test_snapshot_restores_account_balances(client):
    account_a = client.w3.eth.accounts[0]
    account_b = client.w3.eth.accounts[1]

    balance_a_before = client.w3.eth.get_balance(account_a)
    balance_b_before = client.w3.eth.get_balance(account_b)

    snapshot_id = client.take_snapshot()

    tx_hash = client.w3.eth.send_transaction({
        "from": account_a,
        "to": account_b,
        "value": Web3.to_wei(1, "ether"),
    })

    client.w3.eth.wait_for_transaction_receipt(tx_hash)

    assert client.w3.eth.get_balance(account_b) > balance_b_before

    client.revert_snapshot(snapshot_id)

    assert client.w3.eth.get_balance(account_a) == balance_a_before
    assert client.w3.eth.get_balance(account_b) == balance_b_before


@print_result
def test_reset_to_snapshot_creates_reusable_snapshot(client):
    account_a = client.w3.eth.accounts[0]
    account_b = client.w3.eth.accounts[1]

    original_balance = client.w3.eth.get_balance(account_b)

    snapshot_id = client.take_snapshot()

    tx_hash = client.w3.eth.send_transaction({
        "from": account_a,
        "to": account_b,
        "value": Web3.to_wei(1, "ether"),
    })

    client.w3.eth.wait_for_transaction_receipt(tx_hash)

    next_snapshot_id = client.reset_to_snapshot(snapshot_id)

    assert client.w3.eth.get_balance(account_b) == original_balance
    assert next_snapshot_id is not None
