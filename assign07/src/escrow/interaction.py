from web3 import Web3

from .util import TransactionError


class EscrowInteraction:
    STATES = {
        0: "Created",
        1: "Funded",
        2: "Released",
        3: "Disputed",
        4: "ResolvedToBuyer",
        5: "ResolvedToSeller",
        6: "Cancelled",
    }

    def __init__(self, client, contract, roles: dict):
        self.w3 = client.w3
        self.contract = contract
        self.roles = roles

    def _account(self, role: str) -> str:
        if role not in self.roles:
            raise ValueError(f"Unknown role: {role}")

        return self.roles[role]

    def _transact(self, function, sender: str, value: int = 0):
        sender = Web3.to_checksum_address(sender)

        try:
            transaction = {
                "from": sender,
            }

            if value:
                transaction["value"] = value # type: ignore

            tx_hash = function.transact(transaction)
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)

            if receipt.status != 1:
                raise TransactionError("Transaction failed.")

            return receipt

        except TransactionError:
            raise
        except Exception as exc:
            raise TransactionError(
                f"Transaction failed: {exc}"
            ) from exc

    # State-changing operations

    def fund(self, amount_wei: int, caller: str | None = None):
        sender = caller or self._account("buyer")

        return self._transact(
            self.contract.functions.fund(),
            sender,
            value=amount_wei,
        )

    def release(self, caller: str | None = None):
        sender = caller or self._account("buyer")

        return self._transact(
            self.contract.functions.release(),
            sender,
        )

    def dispute(self, caller: str):
        return self._transact(
            self.contract.functions.dispute(),
            caller,
        )

    def resolve_to_buyer(self, caller: str | None = None):
        sender = caller or self._account("arbiter")

        return self._transact(
            self.contract.functions.resolveToBuyer(),
            sender,
        )

    def resolve_to_seller(self, caller: str | None = None):
        sender = caller or self._account("arbiter")

        return self._transact(
            self.contract.functions.resolveToSeller(),
            sender,
        )

    def approve_cancellation(self, caller: str):
        return self._transact(
            self.contract.functions.approveCancellation(),
            caller,
        )

    def withdraw(self, caller: str):
        return self._transact(
            self.contract.functions.withdraw(),
            caller,
        )

    # Read-only operations

    def get_state(self) -> str:
        state_id = self.contract.functions.state().call()
        return self.STATES[state_id]

    def get_state_id(self) -> int:
        return self.contract.functions.state().call()

    def get_deposited_amount(self) -> int:
        return self.contract.functions.depositedAmount().call()

    def get_outstanding_liability(self) -> int:
        return self.contract.functions.outstandingLiability().call()

    def get_claimable(self, address: str) -> int:
        address = Web3.to_checksum_address(address)

        return self.contract.functions.claimable(address).call()

    def get_contract_balance(self) -> int:
        return self.w3.eth.get_balance(self.contract.address)

    def get_account_balance(self, address: str) -> int:
        address = Web3.to_checksum_address(address)
        return self.w3.eth.get_balance(address)

    def get_accounting(self) -> dict:
        balance = self.get_contract_balance()
        liability = self.get_outstanding_liability()

        return {
            "contract_balance": balance,
            "outstanding_liability": liability,
            "accounting_valid": balance == liability,
        }

    def get_role(self, role: str) -> str:
        return self._account(role)