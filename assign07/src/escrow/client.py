
import socket
import subprocess
import time
from urllib.parse import urlsplit

from web3 import Web3

from .compiler import load_artifact
from .util import (
    RPC_URL,
    CHAIN_ID,
    ANVIL_PATH,
    ANVIL_ACCOUNTS,
    ConfigurationError,
)


class AnvilNode:
    def __init__(self):
        self.process = None

    def _check_port_available(self):
        parsed_url = urlsplit(RPC_URL)

        if not parsed_url.hostname or not parsed_url.port:
            raise ConfigurationError(f"Invalid Anvil RPC URL: {RPC_URL}")

        try:
            with socket.create_connection(
                (parsed_url.hostname, parsed_url.port),
                timeout=0.25,
            ):
                raise ConfigurationError(
                    f"Port {parsed_url.port} is already in use. "
                    "Stop the existing process before starting Anvil."
                )
        except ConnectionRefusedError:
            return
        except TimeoutError:
            return
        except OSError:
            return

    def start(self, timeout: int = 15):
        if self.process is not None and self.process.poll() is None:
            raise ConfigurationError(
                "Anvil is already running from this instance."
            )

        if not ANVIL_PATH.exists():
            raise ConfigurationError(
                f"Anvil executable not found: {ANVIL_PATH}"
            )

        self._check_port_available()

        self.process = subprocess.Popen(
            [
                str(ANVIL_PATH),
                "--host", "127.0.0.1",
                "--port", str(urlsplit(RPC_URL).port),
                "--chain-id", str(CHAIN_ID),
                "--balance", "10",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        w3 = Web3(Web3.HTTPProvider(RPC_URL))
        deadline = time.monotonic() + timeout

        try:
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise ConfigurationError(
                        "Anvil exited before becoming available."
                    )

                if w3.is_connected():
                    actual_chain_id = w3.eth.chain_id

                    if actual_chain_id != CHAIN_ID:
                        raise ConfigurationError(
                            f"Incorrect chain ID. Expected {CHAIN_ID}, "
                            f"got {actual_chain_id}."
                        )

                    return

                time.sleep(0.25)

            raise ConfigurationError(
                "Anvil did not start within the timeout."
            )

        except Exception:
            self.stop()
            raise

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

        self.process = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.stop()


class EscrowClient:
    def __init__(self):
        self.w3 = Web3(Web3.HTTPProvider(RPC_URL))

        if not self.w3.is_connected():
            raise ConfigurationError(
                f"Could not connect to Anvil at {RPC_URL}. "
                "Make sure Anvil is running."
            )

        actual_chain_id = self.w3.eth.chain_id

        if actual_chain_id != CHAIN_ID:
            raise ConfigurationError(
                f"Incorrect chain ID. Expected {CHAIN_ID}, "
                f"got {actual_chain_id}."
            )

        self.artifact = load_artifact()

    # Blockchain snapshots

    def take_snapshot(self) -> str:
        response = self.w3.provider.make_request(
            "evm_snapshot", # type: ignore
            [],
        )

        if "error" in response:
            raise ConfigurationError(
                f"Could not create Anvil snapshot: {response['error']}"
            )

        snapshot_id = response.get("result")

        if snapshot_id is None:
            raise ConfigurationError(
                "Anvil returned an invalid snapshot ID."
            )

        return snapshot_id

    def revert_snapshot(self, snapshot_id: str) -> None:
        response = self.w3.provider.make_request(
            "evm_revert", # type: ignore
            [snapshot_id],
        )

        if "error" in response:
            raise ConfigurationError(
                f"Could not revert Anvil snapshot: {response['error']}"
            )

        if response.get("result") is not True:
            raise ConfigurationError(
                f"Anvil could not restore snapshot {snapshot_id}."
            )

    def reset_to_snapshot(self, snapshot_id: str) -> str:
        self.revert_snapshot(snapshot_id)

        # Anvil consumes the snapshot after a successful revert.
        # Create another snapshot so it can be reused.
        return self.take_snapshot()

    # Accounts

    def get_accounts(self):
        return self.w3.eth.accounts

    def get_role_accounts(self) -> dict:
        accounts = self.get_accounts()

        if len(accounts) <= max(ANVIL_ACCOUNTS.values()):
            raise ConfigurationError(
                "Not enough Anvil accounts for buyer, seller and arbiter."
            )

        return {
            role: accounts[index]
            for role, index in ANVIL_ACCOUNTS.items()
        }

    # Contracts

    def get_contract(self, address: str):
        return self.w3.eth.contract(
            address=Web3.to_checksum_address(address),
            abi=self.artifact["abi"],
        )
