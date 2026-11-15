import json

import pytest

import escrow.compiler as compiler

from escrow.util import (
    SOLIDITY_VERSION,
    ESCROW_ARTIFACT,
    CompilationError,
)

from conftest import print_result


@print_result
def test_solidity_compiler_is_installed():
    installed_versions = {
        str(version)
        for version in compiler.get_installed_solc_versions()
    }

    assert SOLIDITY_VERSION in installed_versions


@print_result
def test_load_sources():
    sources = compiler.load_sources()

    assert sources
    assert "contracts/Escrow.sol" in sources

    assert "content" in sources["contracts/Escrow.sol"]
    assert "contract Escrow" in sources["contracts/Escrow.sol"]["content"]


@print_result
def test_compile_contract():
    artifact = compiler.compile_contract()

    assert artifact["contractName"] == "Escrow"
    assert artifact["compiler"]["version"] == SOLIDITY_VERSION

    assert isinstance(artifact["abi"], list)
    assert len(artifact["abi"]) > 0

    assert artifact["bytecode"]
    assert artifact["deployedBytecode"]

    assert len(artifact["bytecode"]) % 2 == 0
    assert len(artifact["deployedBytecode"]) % 2 == 0


@print_result
def test_compiled_abi_contains_required_functions():
    artifact = compiler.compile_contract()

    function_names = {
        item["name"]
        for item in artifact["abi"]
        if item["type"] == "function"
    }

    expected_functions = {
        "fund",
        "release",
        "dispute",
        "resolveToBuyer",
        "resolveToSeller",
        "approveCancellation",
        "withdraw",
        "state",
        "buyer",
        "seller",
        "arbiter",
        "depositedAmount",
        "outstandingLiability",
        "claimable",
    }

    assert expected_functions.issubset(function_names)


@print_result
def test_compiled_abi_contains_required_events():
    artifact = compiler.compile_contract()

    event_names = {
        item["name"]
        for item in artifact["abi"]
        if item["type"] == "event"
    }

    expected_events = {
        "Funded",
        "Released",
        "Disputed",
        "Resolved",
        "CancellationApproved",
        "Cancelled",
        "Withdrawn",
    }

    assert expected_events.issubset(event_names)


@print_result
def test_artifact_is_saved():
    artifact = compiler.compile_contract()

    assert ESCROW_ARTIFACT.exists()

    saved_artifact = json.loads(
        ESCROW_ARTIFACT.read_text(encoding="utf-8")
    )

    assert saved_artifact["contractName"] == artifact["contractName"]
    assert saved_artifact["compiler"] == artifact["compiler"]
    assert saved_artifact["abi"] == artifact["abi"]
    assert saved_artifact["bytecode"] == artifact["bytecode"]


@print_result
def test_load_artifact():
    compiler.compile_contract()

    artifact = compiler.load_artifact()

    assert artifact["contractName"] == "Escrow"
    assert artifact["compiler"]["version"] == SOLIDITY_VERSION
    assert artifact["abi"]
    assert artifact["bytecode"]


@print_result
def test_load_artifact_when_missing(tmp_path, monkeypatch):
    missing_artifact = tmp_path / "missing.json"

    monkeypatch.setattr(
        compiler,
        "ESCROW_ARTIFACT",
        missing_artifact,
    )

    with pytest.raises(CompilationError):
        compiler.load_artifact()


@print_result
def test_compilation_fails_when_solc_is_missing(monkeypatch):
    monkeypatch.setattr(
        compiler,
        "get_installed_solc_versions",
        lambda: [],
    )

    with pytest.raises(CompilationError):
        compiler.compile_contract()
