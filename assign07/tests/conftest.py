from functools import wraps

import pytest

from escrow import AnvilNode, EscrowClient, EscrowInteraction


def print_result(function):
    """Print a PASS message after a successful test."""

    @wraps(function)
    def wrapper(*args, **kwargs):
        result = function(*args, **kwargs)
        print(f"\n[PASS] {function.__name__}")
        return result

    return wrapper


@pytest.fixture(scope="session")
def anvil():
    """Start Anvil once for the complete test session."""

    with AnvilNode():
        yield


@pytest.fixture(scope="session")
def client(anvil):
    """Provide one Web3 client connected to Anvil."""

    return EscrowClient()


@pytest.fixture
def snapshot(client):
    """Restore blockchain state after each test using this fixture."""

    snapshot_id = client.take_snapshot()

    yield client

    client.revert_snapshot(snapshot_id)


@pytest.fixture
def roles(client):
    """Provide buyer, seller and arbiter accounts."""

    return client.get_role_accounts()


@pytest.fixture
def escrow(snapshot, client, roles):
    """Deploy a fresh Escrow contract for an individual test."""

    w3 = client.w3

    factory = w3.eth.contract(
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

    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)

    if receipt["status"] != 1:
        pytest.fail("Escrow deployment failed.")

    contract = client.get_contract(receipt["contractAddress"])

    return EscrowInteraction(client, contract, roles)
