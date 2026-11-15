"""Install Foundry, OpenZeppelin, Solidity, and the escrow package."""

import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

FOUNDRY_DIR = DATA / "foundry"
FOUNDRY_BIN = FOUNDRY_DIR / "bin"
FOUNDRY_VERSION = "v1.9.0"
FOUNDRY_RELEASE_API = f"https://api.github.com/repos/foundry-rs/foundry/releases/tags/{FOUNDRY_VERSION}"

OPENZEPPELIN_DIR = DATA / "openzeppelin"
OPENZEPPELIN_PACKAGE = "@openzeppelin/contracts"
OPENZEPPELIN_VERSION = "5.6.1"

SOLIDITY_VERSION = "0.8.24"


def fail(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def run(*args: str) -> None:
    print(f"==> {' '.join(args)}")
    result = subprocess.run([sys.executable, *args], cwd=ROOT)
    if result.returncode != 0:
        fail(f"command failed with exit code {result.returncode}")


def run_external(*args: str, cwd: Path | None = None) -> None:
    print(f"==> {' '.join(args)}")
    result = subprocess.run(list(args), cwd=cwd if cwd is not None else ROOT)
    if result.returncode != 0:
        fail(f"command failed with exit code {result.returncode}")


def detect_platform() -> tuple[str, str, str]:
    system = platform.system().lower()
    machine = platform.machine().lower()

    if system == "linux":
        os_tag = "linux"
        extension = ".tar.gz"
    elif system == "darwin":
        os_tag = "darwin"
        extension = ".tar.gz"
    elif system == "windows":
        os_tag = "win32"
        extension = ".zip"
    else:
        fail(f"unsupported operating system: {system}")

    if machine in ("x86_64", "amd64"):
        arch_tag = "amd64"
    elif machine in ("arm64", "aarch64"):
        arch_tag = "arm64"
    else:
        fail(f"unsupported CPU architecture: {machine}")

    return os_tag, arch_tag, extension


def resolve_foundry_asset_url(os_tag: str, arch_tag: str, extension: str) -> tuple[str, str]:
    request = urllib.request.Request(
        FOUNDRY_RELEASE_API,
        headers={"User-Agent": "escrow-project-installer", "Accept": "application/vnd.github+json"},
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            release_data = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        fail(f"failed to fetch Foundry release metadata: {exc}")

    for asset in release_data.get("assets", []):
        name = asset.get("name", "")
        lower = name.lower()

        if lower.startswith("foundry_") and os_tag in lower and arch_tag in lower and lower.endswith(extension):
            return name, asset["browser_download_url"]

    fail(f"no Foundry release asset found for {os_tag}/{arch_tag} in {FOUNDRY_VERSION}")
    return "", ""


def download_foundry(archive_path: Path, download_url: str) -> None:
    print("==> Downloading Foundry archive")
    print(f"    {download_url}")

    try:
        request = urllib.request.Request(download_url, headers={"User-Agent": "escrow-project-installer"})
        with urllib.request.urlopen(request, timeout=120) as response:
            with open(archive_path, "wb") as output:
                shutil.copyfileobj(response, output)
    except Exception as exc:
        fail(f"failed to download Foundry archive: {exc}")


def extract_foundry(archive_path: Path, extension: str) -> None:
    print(f"==> Extracting Foundry into {FOUNDRY_BIN}")
    FOUNDRY_BIN.mkdir(parents=True, exist_ok=True)

    if extension == ".tar.gz":
        with tarfile.open(archive_path, "r:gz") as archive:
            for member in archive.getmembers():
                if not member.isfile():
                    continue

                destination = FOUNDRY_BIN / Path(member.name).name
                source = archive.extractfile(member)

                if source is None:
                    continue

                with open(destination, "wb") as output:
                    shutil.copyfileobj(source, output)

                os.chmod(destination, 0o755)

    elif extension == ".zip":
        with zipfile.ZipFile(archive_path, "r") as archive:
            for member in archive.infolist():
                if member.is_dir():
                    continue

                destination = FOUNDRY_BIN / Path(member.filename).name

                with archive.open(member) as source:
                    with open(destination, "wb") as output:
                        shutil.copyfileobj(source, output)

    else:
        fail(f"unsupported Foundry archive format: {extension}")


def install_foundry() -> Path:
    exe_suffix = ".exe" if os.name == "nt" else ""
    anvil_path = FOUNDRY_BIN / f"anvil{exe_suffix}"

    if anvil_path.exists():
        print(f"==> Foundry already installed at: {FOUNDRY_DIR}")
        return anvil_path

    os_tag, arch_tag, extension = detect_platform()
    asset_name, download_url = resolve_foundry_asset_url(os_tag, arch_tag, extension)

    downloads_dir = FOUNDRY_DIR / "downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)

    archive_path = downloads_dir / asset_name

    if archive_path.exists():
        print(f"==> Foundry archive already exists: {archive_path}")
    else:
        download_foundry(archive_path, download_url)

    extract_foundry(archive_path, extension)

    if not anvil_path.exists():
        fail(f"Foundry installation completed but anvil was not found at {anvil_path}")

    return anvil_path


def verify_anvil(anvil_path: Path) -> None:
    result = subprocess.run([str(anvil_path), "--version"], capture_output=True, text=True, cwd=ROOT)

    if result.returncode != 0:
        fail("anvil failed to execute after installation")

    print(f"==> anvil ready: {result.stdout.strip()}")
    print(f"    path: {anvil_path}")


def install_openzeppelin() -> None:
    if os.name == "nt":
        npm = shutil.which("npm.cmd")
    else:
        npm = shutil.which("npm")

    if npm is None:
        fail("npm was not found on PATH. Install Node.js and run install.py again.")

    OPENZEPPELIN_DIR.mkdir(parents=True, exist_ok=True)

    package_json = OPENZEPPELIN_DIR / "package.json"
    installed_contracts = OPENZEPPELIN_DIR / "node_modules" / "@openzeppelin" / "contracts"

    if not package_json.exists():
        print("==> Initializing OpenZeppelin npm project")
        run_external(npm, "init", "-y", cwd=OPENZEPPELIN_DIR) # type: ignore

    print(f"==> Installing {OPENZEPPELIN_PACKAGE}@{OPENZEPPELIN_VERSION}")
    run_external(
        npm, # type: ignore
        "install",
        "--save-exact",
        f"{OPENZEPPELIN_PACKAGE}@{OPENZEPPELIN_VERSION}",
        cwd=OPENZEPPELIN_DIR,
    )

    if not installed_contracts.exists():
        fail("OpenZeppelin installation completed but contracts directory was not found.")

    print(f"==> OpenZeppelin ready: {installed_contracts}")


def install_solidity() -> None:
    print(f"==> Installing Solidity compiler {SOLIDITY_VERSION}")

    code = (
        "from solcx import install_solc; "
        f"install_solc('{SOLIDITY_VERSION}'); "
        f"print('solc {SOLIDITY_VERSION} ready')"
    )

    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT)

    if result.returncode != 0:
        fail(f"failed to install Solidity compiler {SOLIDITY_VERSION}")


def main() -> None:
    if sys.prefix == sys.base_prefix:
        fail(
            "no active virtual environment.\n"
            "      create + activate one first, e.g.:\n"
            "        python -m venv .venv\n"
            "        .venv\\Scripts\\activate    (Windows)\n"
            "        source .venv/bin/activate  (Linux/macOS)"
        )

    for name in ("pyproject.toml", "requirements.txt", "src/escrow", "contracts", "tests"):
        if not (ROOT / name).exists():
            fail(f"expected '{name}' next to install.py")

    print(f"==> using interpreter: {sys.executable}")

    DATA.mkdir(parents=True, exist_ok=True)

    anvil_path = install_foundry()
    verify_anvil(anvil_path)

    install_openzeppelin()

    run("-m", "pip", "install", "-r", "requirements.txt")
    run("-m", "pip", "install", "-e", ".")

    install_solidity()

    code = "import escrow; print('ok:', escrow.__file__)"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT)

    if result.returncode != 0:
        fail("escrow package failed to import after install")

    print()
    print("done.")
    print("  anvil:        data/foundry/")
    print("  openzeppelin: data/openzeppelin/")
    print("  solc:         0.8.24")
    print("  python:       editable install")
    print("next:")
    print("  python test.py")


if __name__ == "__main__":
    main()