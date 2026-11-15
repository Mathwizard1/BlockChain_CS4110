from pathlib import Path

import pytest

from escrow.util import (
    ROOT,
    DATA_DIR,
    CONTRACTS_DIR,
    ARTIFACTS_DIR,
    FOUNDRY_DIR,
    OPENZEPPELIN_DIR,
    ESCROW_SOURCE,
    ESCROW_ARTIFACT,
    SOLIDITY_VERSION,
    OPENZEPPELIN_VERSION,
    RPC_URL,
    CHAIN_ID,
    ANVIL_ACCOUNTS,
    EscrowError,
    ConfigurationError,
    CompilationError,
    DeploymentError,
    TransactionError,
    ensure_project_paths,
    ensure_artifacts_dir,
)

from conftest import print_result


@print_result
def test_project_root_exists():
    assert ROOT.exists()
    assert ROOT.is_dir()


@print_result
def test_project_directories_are_inside_root():
    assert DATA_DIR.parent == ROOT
    assert CONTRACTS_DIR.parent == ROOT
    assert ARTIFACTS_DIR.parent == DATA_DIR


@print_result
def test_escrow_source_path_is_correct():
    assert ESCROW_SOURCE == CONTRACTS_DIR / "Escrow.sol"
    assert ESCROW_SOURCE.exists()


@print_result
def test_escrow_artifact_path_is_correct():
    assert ESCROW_ARTIFACT == ARTIFACTS_DIR / "Escrow.json"


@print_result
def test_solidity_version_configuration():
    assert SOLIDITY_VERSION == "0.8.24"


@print_result
def test_openzeppelin_version_configuration():
    assert OPENZEPPELIN_VERSION == "5.6.1"


@print_result
def test_anvil_chain_configuration():
    assert RPC_URL == "http://127.0.0.1:8545"
    assert CHAIN_ID == 31337


@print_result
def test_anvil_role_account_mapping():
    assert ANVIL_ACCOUNTS == {
        "buyer": 0,
        "seller": 1,
        "arbiter": 2,
    }


@print_result
def test_role_directories_exist():
    assert FOUNDRY_DIR.exists()
    assert OPENZEPPELIN_DIR.exists()


@print_result
def test_ensure_project_paths():
    ensure_project_paths()


@print_result
def test_ensure_artifacts_dir(tmp_path, monkeypatch):
    import escrow.util as util

    temporary_artifacts = tmp_path / "artifacts"

    monkeypatch.setattr(
        util,
        "ARTIFACTS_DIR",
        temporary_artifacts,
    )

    ensure_artifacts_dir()

    assert temporary_artifacts.exists()
    assert temporary_artifacts.is_dir()


@print_result
def test_escrow_error_inheritance():
    assert issubclass(ConfigurationError, EscrowError)
    assert issubclass(CompilationError, EscrowError)
    assert issubclass(DeploymentError, EscrowError)
    assert issubclass(TransactionError, EscrowError)


@print_result
def test_configuration_error_message():
    error = ConfigurationError("Invalid configuration")

    assert isinstance(error, EscrowError)
    assert str(error) == "Invalid configuration"


@print_result
def test_compilation_error_message():
    error = CompilationError("Compilation failed")

    assert isinstance(error, EscrowError)
    assert "Compilation failed" in str(error)


@print_result
def test_deployment_error_message():
    error = DeploymentError("Deployment failed")

    assert isinstance(error, EscrowError)
    assert "Deployment failed" in str(error)


@print_result
def test_transaction_error_message():
    error = TransactionError("Transaction failed")

    assert isinstance(error, EscrowError)
    assert "Transaction failed" in str(error)
