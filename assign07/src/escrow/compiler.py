import json

from solcx import compile_standard, get_installed_solc_versions, set_solc_version

from .util import (
    ARTIFACTS_DIR,
    ESCROW_ARTIFACT,
    ESCROW_SOURCE,
    OPENZEPPELIN_CONTRACTS_DIR,
    ROOT,
    SOLIDITY_VERSION,
    CompilationError,
    ensure_artifacts_dir,
    ensure_project_paths,
)


def load_sources() -> dict:
    sources = {}

    for source_path in ESCROW_SOURCE.parent.glob("*.sol"):
        source_name = source_path.relative_to(ROOT).as_posix()
        sources[source_name] = {
            "content": source_path.read_text(encoding="utf-8")
        }

    return sources


def compile_contract() -> dict:
    ensure_project_paths()
    ensure_artifacts_dir()

    installed_versions = {str(version) for version in get_installed_solc_versions()}

    if SOLIDITY_VERSION not in installed_versions:
        raise CompilationError(
            f"Solidity {SOLIDITY_VERSION} is not installed. Run install.py first."
        )

    set_solc_version(SOLIDITY_VERSION)

    sources = load_sources()

    openzeppelin_relative_path = OPENZEPPELIN_CONTRACTS_DIR.relative_to(ROOT).as_posix()
    remapping = f"@openzeppelin/contracts/={openzeppelin_relative_path}/"

    try:
        output = compile_standard(
            {
                "language": "Solidity",
                "sources": sources,
                "settings": {
                    "remappings": [remapping],
                    "optimizer": {
                        "enabled": True,
                        "runs": 200,
                    },
                    "outputSelection": {
                        "contracts/Escrow.sol": {
                            "Escrow": [
                                "abi",
                                "evm.bytecode.object",
                                "evm.deployedBytecode.object",
                            ]
                        }
                    },
                },
            },
            allow_paths=str(ROOT),
            base_path=str(ROOT),
        )
    except Exception as exc:
        raise CompilationError(f"Solidity compilation failed: {exc}") from exc

    contracts = output.get("contracts", {}).get("contracts/Escrow.sol", {})
    escrow = contracts.get("Escrow")

    if escrow is None:
        raise CompilationError("Escrow contract was not found in compiler output.")

    artifact = {
        "contractName": "Escrow",
        "compiler": {
            "name": "solc",
            "version": SOLIDITY_VERSION,
        },
        "abi": escrow["abi"],
        "bytecode": escrow["evm"]["bytecode"]["object"],
        "deployedBytecode": escrow["evm"]["deployedBytecode"]["object"],
    }

    ESCROW_ARTIFACT.write_text(
        json.dumps(artifact, indent=2),
        encoding="utf-8",
    )

    return artifact


def load_artifact() -> dict:
    if not ESCROW_ARTIFACT.exists():
        raise CompilationError(
            f"Escrow artifact does not exist: {ESCROW_ARTIFACT}. Run compile_contract() first."
        )

    return json.loads(ESCROW_ARTIFACT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    artifact = compile_contract()

    print("compiled:", artifact["contractName"])
    print("solidity:", artifact["compiler"]["version"])
    print("abi entries:", len(artifact["abi"]))
    print("bytecode bytes:", len(artifact["bytecode"]) // 2)
    print("artifact:", ESCROW_ARTIFACT)