from .client import EscrowClient
from .util import DeploymentError


def deploy_contract():
    client = EscrowClient()

    w3 = client.w3
    roles = client.get_role_accounts()

    buyer = roles["buyer"]
    seller = roles["seller"]
    arbiter = roles["arbiter"]

    print("Deploying Escrow contract...")
    print("Buyer:  ", buyer)
    print("Seller: ", seller)
    print("Arbiter:", arbiter)

    contract_factory = w3.eth.contract(
        abi=client.artifact["abi"],
        bytecode=client.artifact["bytecode"],
    )

    try:
        transaction_hash = contract_factory.constructor(
            buyer,
            seller,
            arbiter,
        ).transact({
            "from": buyer,
        })

        receipt = w3.eth.wait_for_transaction_receipt(transaction_hash)

    except Exception as exc:
        raise DeploymentError(
            f"Contract deployment failed: {exc}"
        ) from exc

    if receipt['status'] != 1:
        raise DeploymentError("Deployment transaction failed.")

    if receipt['contractAddress'] is None:
        raise DeploymentError("Deployment returned no contract address.")

    contract = client.get_contract(receipt['contractAddress'])

    if contract.functions.buyer().call() != buyer:
        raise DeploymentError("Buyer address verification failed.")

    if contract.functions.seller().call() != seller:
        raise DeploymentError("Seller address verification failed.")

    if contract.functions.arbiter().call() != arbiter:
        raise DeploymentError("Arbiter address verification failed.")

    initial_state = contract.functions.state().call()

    if initial_state != 0:
        raise DeploymentError(
            f"Unexpected initial contract state: {initial_state}"
        )

    print("\nDeployment successful!")
    print("Contract address:", receipt['contractAddress'])
    print("Transaction hash:", receipt['transactionHash'].hex())
    print("Gas used:", receipt['gasUsed'])
    print("Initial state:", initial_state)

    return contract, receipt, roles


if __name__ == "__main__":
    deploy_contract()