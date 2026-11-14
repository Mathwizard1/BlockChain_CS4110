from __future__ import annotations

import hashlib

from ecdsa import BadSignatureError, SECP256k1, VerifyingKey
from ecdsa.util import sigdecode_string, sigencode_string

from .address import Address
from .keys import KeyPair, PRIVATE_FILE, PUBLIC_FILE
from .transaction import Transaction
from .util import (
    SEC1_UNCOMPRESSED_PREFIX,
    PUBKEY_UNCOMPRESSED_LEN,
    DATA_FOLDER,
    NETWORK_ID,
    WALLETDATA_FILE,
    WARNING_TEXT,
    read_walletdata,
    write_walletdata,
    sha256_hex,
)


_CURVE_ORDER = SECP256k1.order
_HALF_ORDER = _CURVE_ORDER // 2


class Wallet:
    """A wallet is a folder under DATA_FOLDER. Name is the folder basename."""

    def __init__(self, name: str):
        self.name = name
        self.folder = DATA_FOLDER / name
        self._keypair = KeyPair(self.folder if self.folder.is_dir() else None)
        self.address = Address.from_public_key(self._keypair.public_bytes_uncompressed)

    @property
    def exists(self) -> bool:
        return self.folder.is_dir()

    def create(self) -> "Wallet":
        """Persist keys and initial state. Idempotent guard: refuses if folder exists."""
        if self.folder.exists():
            raise FileExistsError(f"wallet already exists: {self.name}")
        self.folder.mkdir(parents=True)
        self._write_keys()
        self._write_initial_state()
        return self

    # ---------- persistence ----------

    def _write_keys(self) -> None:
        priv = self.folder / PRIVATE_FILE
        priv.write_bytes(self._keypair.private_bytes)
        (self.folder / (PRIVATE_FILE + ".WARNING")).write_text(
            WARNING_TEXT, encoding="utf-8"
        )
        (self.folder / PUBLIC_FILE).write_text(
            self._keypair.public_bytes_uncompressed.hex(), encoding="utf-8"
        )

    def _write_initial_state(self) -> None:
        write_walletdata(self.folder / WALLETDATA_FILE, {
            "name": self.name,
            "address": self.address,
            "network_id": NETWORK_ID,
            "next_nonce": 0,
            "balance_units": 0,
            "applied_txns": [],
        })

    # ---------- state ----------

    def load_state(self) -> dict:
        return read_walletdata(self.folder / WALLETDATA_FILE)

    def save_state(self, state: dict) -> None:
        write_walletdata(self.folder / WALLETDATA_FILE, state)

    # ---------- sign / verify ----------

    def sign_tx(self, tx: Transaction) -> bytes:
        sig = self._keypair.signing_key().sign(
            tx.signing_payload(),
            hashfunc=hashlib.sha256,
            sigencode=sigencode_string,
        )
        s_int = int.from_bytes(sig[32:], "big")
        if s_int > _HALF_ORDER:
            s_int = _CURVE_ORDER - s_int
        return sig[:32] + s_int.to_bytes(32, "big")

    @staticmethod
    def verify_tx(
        tx: Transaction,
        signature: bytes,
        public_bytes_uncompressed: bytes,
    ) -> bool:
        if len(public_bytes_uncompressed) != PUBKEY_UNCOMPRESSED_LEN:
            return False
        if not public_bytes_uncompressed.startswith(SEC1_UNCOMPRESSED_PREFIX):
            return False
        if len(signature) != 64:
            return False
        if int.from_bytes(signature[32:], "big") > _HALF_ORDER:
            return False  # non-canonical high-S
        try:
            vk = VerifyingKey.from_string(
                public_bytes_uncompressed[1:], curve=SECP256k1
            )
            vk.verify(
                signature,
                tx.signing_payload(),
                hashfunc=hashlib.sha256,
                sigdecode=sigdecode_string,
            )
            return True
        except (BadSignatureError, ValueError):
            return False
        except Exception:
            return False

    # ---------- helpers used by CLI ----------

    def make_memo_hash(self, memo: str | None) -> str:
        return sha256_hex((memo or "").encode("utf-8"))