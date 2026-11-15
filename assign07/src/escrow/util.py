from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = ROOT / "data"
CONTRACTS_DIR = ROOT / "contracts"
ARTIFACTS_DIR = DATA_DIR / "artifacts"

FOUNDRY_DIR = DATA_DIR / "foundry"
FOUNDRY_BIN_DIR = FOUNDRY_DIR / "bin"
ANVIL_PATH = FOUNDRY_BIN_DIR / "anvil.exe" if __import__("os").name == "nt" else FOUNDRY_BIN_DIR / "anvil"

OPENZEPPELIN_DIR = DATA_DIR / "openzeppelin"
OPENZEPPELIN_CONTRACTS_DIR = OPENZEPPELIN_DIR / "node_modules" / "@openzeppelin" / "contracts"

ESCROW_SOURCE = CONTRACTS_DIR / "Escrow.sol"
ESCROW_ARTIFACT = ARTIFACTS_DIR / "Escrow.json"

SOLIDITY_VERSION = "0.8.24"
OPENZEPPELIN_VERSION = "5.6.1"

RPC_URL = "http://127.0.0.1:8545"
CHAIN_ID = 31337

ANVIL_ACCOUNTS = {
    "buyer": 0,
    "seller": 1,
    "arbiter": 2,
}


class EscrowError(Exception):
    pass


class ConfigurationError(EscrowError):
    pass


class CompilationError(EscrowError):
    pass


class DeploymentError(EscrowError):
    pass


class TransactionError(EscrowError):
    pass


def ensure_project_paths() -> None:
    required_paths = (
        CONTRACTS_DIR,
        ESCROW_SOURCE,
        OPENZEPPELIN_CONTRACTS_DIR,
    )

    for path in required_paths:
        if not path.exists():
            raise ConfigurationError(f"required path does not exist: {path}")


def ensure_artifacts_dir() -> None:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)