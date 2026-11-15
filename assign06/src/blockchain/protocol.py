from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from chainstate import Block as ChainBlock, BlockHeader
from utxo_ledger import Transaction
from utxo_ledger.util import parse_json

from .util import (
    INV_KIND_BLOCK,
    INV_KIND_TX,
    MAX_GETDATA_ITEMS,
    MAX_INV_ITEMS,
    MAX_PEERS_PER_MSG,
    ProtocolError,
)


# ---- inventory items ----

@dataclass(frozen=True)
class InvItem:
    """One (kind, object_id) inventory entry. Shared by Inv and GetData."""

    kind: str
    object_id: str

    def __post_init__(self) -> None:
        if self.kind not in (INV_KIND_TX, INV_KIND_BLOCK):
            raise ProtocolError("BAD_INV_KIND", self.kind)
        if not isinstance(self.object_id, str) or len(self.object_id) != 64:
            raise ProtocolError("BAD_INV_ID", "object_id must be 64 hex chars")
        try:
            bytes.fromhex(self.object_id)
        except ValueError as exc:
            raise ProtocolError("BAD_INV_ID", str(exc)) from exc

    def to_dict(self) -> dict:
        return {"kind": self.kind, "object_id": self.object_id}

    @classmethod
    def from_dict(cls, d: Any) -> InvItem:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_INV_ITEM", "not an object")
        return cls(str(d.get("kind", "")), str(d.get("object_id", "")))


# ---- messages ----
# Each concrete message declares msg_type as a ClassVar and provides
# to_dict()/from_dict(). from_dict is total: well-typed dict -> object,
# otherwise ProtocolError. The dispatcher in blockchain.py dispatches on
# the concrete class, so every message is its own type.

@dataclass(frozen=True)
class Version:
    """Opening handshake message."""

    msg_type: ClassVar[str] = "version"

    protocol_version: int
    node_id: str
    listen_port: int
    best_height: int
    best_hash: str
    best_work: int
    nonce: int
    user_agent: str

    def to_dict(self) -> dict:
        return {
            "msg_type": self.msg_type,
            "protocol_version": self.protocol_version,
            "node_id": self.node_id,
            "listen_port": self.listen_port,
            "best_height": self.best_height,
            "best_hash": self.best_hash,
            "best_work": self.best_work,
            "nonce": self.nonce,
            "user_agent": self.user_agent,
        }

    @classmethod
    def from_dict(cls, d: Any) -> Version:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_VERSION", "not an object")
        try:
            return cls(
                protocol_version=int(d["protocol_version"]),
                node_id=str(d["node_id"]),
                listen_port=int(d["listen_port"]),
                best_height=int(d["best_height"]),
                best_hash=str(d["best_hash"]),
                best_work=int(d["best_work"]),
                nonce=int(d["nonce"]),
                user_agent=str(d["user_agent"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_VERSION", str(exc)) from exc


@dataclass(frozen=True)
class Verack:
    """Handshake acknowledgement."""

    msg_type: ClassVar[str] = "verack"

    node_id: str
    accepted: bool
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "msg_type": self.msg_type,
            "node_id": self.node_id,
            "accepted": self.accepted,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, d: Any) -> Verack:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_VERACK", "not an object")
        try:
            return cls(
                node_id=str(d["node_id"]),
                accepted=bool(d["accepted"]),
                reason=str(d.get("reason", "")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_VERACK", str(exc)) from exc


@dataclass(frozen=True)
class Ping:
    msg_type: ClassVar[str] = "ping"

    nonce: int

    def to_dict(self) -> dict:
        return {"msg_type": self.msg_type, "nonce": self.nonce}

    @classmethod
    def from_dict(cls, d: Any) -> Ping:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_PING", "not an object")
        try:
            return cls(nonce=int(d["nonce"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_PING", str(exc)) from exc


@dataclass(frozen=True)
class Pong:
    msg_type: ClassVar[str] = "pong"

    nonce: int

    def to_dict(self) -> dict:
        return {"msg_type": self.msg_type, "nonce": self.nonce}

    @classmethod
    def from_dict(cls, d: Any) -> Pong:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_PONG", "not an object")
        try:
            return cls(nonce=int(d["nonce"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_PONG", str(exc)) from exc


@dataclass(frozen=True)
class GetPeers:
    msg_type: ClassVar[str] = "getpeers"

    def to_dict(self) -> dict:
        return {"msg_type": self.msg_type}

    @classmethod
    def from_dict(cls, d: Any) -> GetPeers:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_GETPEERS", "not an object")
        return cls()


@dataclass(frozen=True)
class Peers:
    msg_type: ClassVar[str] = "peers"

    addrs: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        if len(self.addrs) > MAX_PEERS_PER_MSG:
            raise ProtocolError("TOO_MANY_PEERS", str(len(self.addrs)))
        for host, port in self.addrs:
            if not isinstance(host, str) or not host:
                raise ProtocolError("BAD_PEER_HOST", repr(host))
            if not (0 < int(port) < 65536):
                raise ProtocolError("BAD_PEER_PORT", repr(port))

    def to_dict(self) -> dict:
        return {
            "msg_type": self.msg_type,
            "addrs": [[host, port] for host, port in self.addrs],
        }

    @classmethod
    def from_dict(cls, d: Any) -> Peers:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_PEERS", "not an object")
        try:
            raw = d["addrs"]
            if not isinstance(raw, list):
                raise TypeError("addrs not a list")
            addrs = tuple((str(item[0]), int(item[1])) for item in raw)
            return cls(addrs=addrs)
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise ProtocolError("BAD_PEERS", str(exc)) from exc


@dataclass(frozen=True)
class Inv:
    """Inventory announcement: 'I have these objects'."""

    msg_type: ClassVar[str] = "inv"

    items: tuple[InvItem, ...]

    def __post_init__(self) -> None:
        if len(self.items) > MAX_INV_ITEMS:
            raise ProtocolError("TOO_MANY_INV", str(len(self.items)))

    def to_dict(self) -> dict:
        return {
            "msg_type": self.msg_type,
            "items": [i.to_dict() for i in self.items],
        }

    @classmethod
    def from_dict(cls, d: Any) -> Inv:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_INV", "not an object")
        try:
            raw = d["items"]
            if not isinstance(raw, list):
                raise TypeError("items not a list")
            return cls(items=tuple(InvItem.from_dict(i) for i in raw))
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_INV", str(exc)) from exc


@dataclass(frozen=True)
class GetData:
    """Object request: 'send me these objects'."""

    msg_type: ClassVar[str] = "getdata"

    items: tuple[InvItem, ...]

    def __post_init__(self) -> None:
        if len(self.items) > MAX_GETDATA_ITEMS:
            raise ProtocolError("TOO_MANY_GETDATA", str(len(self.items)))

    def to_dict(self) -> dict:
        return {
            "msg_type": self.msg_type,
            "items": [i.to_dict() for i in self.items],
        }

    @classmethod
    def from_dict(cls, d: Any) -> GetData:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_GETDATA", "not an object")
        try:
            raw = d["items"]
            if not isinstance(raw, list):
                raise TypeError("items not a list")
            return cls(items=tuple(InvItem.from_dict(i) for i in raw))
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_GETDATA", str(exc)) from exc


@dataclass(frozen=True)
class TxMessage:
    msg_type: ClassVar[str] = "tx"

    txid: str
    tx: dict

    def __post_init__(self) -> None:
        if not isinstance(self.txid, str) or len(self.txid) != 64:
            raise ProtocolError("BAD_TXID", "txid must be 64 hex chars")
        try:
            bytes.fromhex(self.txid)
        except ValueError as exc:
            raise ProtocolError("BAD_TXID", str(exc)) from exc
        if not isinstance(self.tx, dict):
            raise ProtocolError("BAD_TX_BODY", "tx not an object")

    def to_dict(self) -> dict:
        return {"msg_type": self.msg_type, "txid": self.txid, "tx": self.tx}

    @classmethod
    def from_dict(cls, d: Any) -> TxMessage:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_TX", "not an object")
        try:
            return cls(txid=str(d["txid"]), tx=d["tx"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_TX", str(exc)) from exc


@dataclass(frozen=True)
class BlockMessage:
    msg_type: ClassVar[str] = "block"

    block: dict

    def __post_init__(self) -> None:
        if not isinstance(self.block, dict):
            raise ProtocolError("BAD_BLOCK_BODY", "block not an object")

    def to_dict(self) -> dict:
        return {"msg_type": self.msg_type, "block": self.block}

    @classmethod
    def from_dict(cls, d: Any) -> BlockMessage:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_BLOCK", "not an object")
        try:
            return cls(block=d["block"])
        except (KeyError, TypeError) as exc:
            raise ProtocolError("BAD_BLOCK", str(exc)) from exc


@dataclass(frozen=True)
class ErrorMessage:
    msg_type: ClassVar[str] = "error"

    code: str
    detail: str = ""
    fatal: bool = False

    def to_dict(self) -> dict:
        return {
            "msg_type": self.msg_type,
            "code": self.code,
            "detail": self.detail,
            "fatal": self.fatal,
        }

    @classmethod
    def from_dict(cls, d: Any) -> ErrorMessage:
        if not isinstance(d, dict):
            raise ProtocolError("BAD_ERROR", "not an object")
        try:
            return cls(
                code=str(d["code"]),
                detail=str(d.get("detail", "")),
                fatal=bool(d.get("fatal", False)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("BAD_ERROR", str(exc)) from exc


# ---- dispatcher ----

MESSAGE_CLASSES: dict[str, type] = {
    Version.msg_type: Version,
    Verack.msg_type: Verack,
    Ping.msg_type: Ping,
    Pong.msg_type: Pong,
    GetPeers.msg_type: GetPeers,
    Peers.msg_type: Peers,
    Inv.msg_type: Inv,
    GetData.msg_type: GetData,
    TxMessage.msg_type: TxMessage,
    BlockMessage.msg_type: BlockMessage,
    ErrorMessage.msg_type: ErrorMessage,
}


def decode_message(d: Any) -> Any:
    """Turn a wire dict into a typed message. Raises ProtocolError on failure."""
    if not isinstance(d, dict):
        raise ProtocolError("BAD_ENVELOPE", "payload is not an object")
    msg_type = d.get("msg_type")
    if not isinstance(msg_type, str):
        raise ProtocolError("BAD_MSG_TYPE", repr(msg_type))
    cls = MESSAGE_CLASSES.get(msg_type)
    if cls is None:
        raise ProtocolError("UNKNOWN_MSG_TYPE", msg_type)
    return cls.from_dict(d)


# ---- chainstate interop ----

def block_header_from_dict(d: Any) -> BlockHeader:
    """Reconstruct a chainstate.BlockHeader from its to_dict() representation."""
    if not isinstance(d, dict):
        raise ProtocolError("BAD_HEADER", "not an object")
    try:
        return BlockHeader(
            version=int(d["version"]),
            prev_hash=str(d["prev_hash"]),
            merkle_root=str(d["merkle_root"]),
            timestamp=int(d["timestamp"]),
            bits=int(d["bits"]),
            nonce=int(d["nonce"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ProtocolError("BAD_HEADER", str(exc)) from exc


def block_from_dict(d: Any) -> ChainBlock:
    """Reconstruct a chainstate.Block from its to_dict() representation."""
    if not isinstance(d, dict):
        raise ProtocolError("BAD_BLOCK_BODY", "not an object")
    try:
        header = block_header_from_dict(d["header"])
        raw_txs = d["transactions"]
        if not isinstance(raw_txs, list):
            raise TypeError("transactions not a list")
        txs = tuple(Transaction.from_dict(t) for t in raw_txs)
        return ChainBlock(header=header, transactions=txs)
    except ProtocolError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise ProtocolError("BAD_BLOCK_BODY", str(exc)) from exc


def tx_wire_size(tx: Transaction) -> int:
    """Deterministic wire size of a transaction. Same value on every node."""
    return len(parse_json(tx.to_dict()))