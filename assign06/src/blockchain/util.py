from __future__ import annotations

import json
import logging
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ---- protocol constants ----

PROTOCOL_VERSION: int = 1

USER_AGENT: str = "blockchain-node/0.6.0"

# Wire framing: 4-byte big-endian length prefix, then UTF-8 JSON payload.
LENGTH_PREFIX_BYTES: int = 4
MAX_MESSAGE_SIZE: int = 4 * 1024 * 1024      # 4 MiB

# Inventory and peer bounds (tasks 1, 4, 6).
MAX_INV_ITEMS: int = 50_000
MAX_GETDATA_ITEMS: int = 10_000
MAX_PEERS_PER_MSG: int = 32
INV_KIND_TX: str = "tx"
INV_KIND_BLOCK: str = "block"


# ---- mempool constants (task 3) ----

MEMPOOL_MAX_BYTES: int = 300_000
MEMPOOL_TTL_SECONDS: float = 3600.0
MEMPOOL_POLICY_DEFAULT: str = "reject"
MEMPOOL_EXPIRE_INTERVAL: float = 60.0

# Block assembly limits enforced by this node (chainstate.mine_block does not cap).
MAX_BLOCK_BYTES: int = 1_000_000
MAX_BLOCK_TXS: int = 5000


# ---- peer constants (task 5) ----

PEER_MSGS_PER_SEC: float = 50.0
PEER_BURST: int = 200

HANDSHAKE_TIMEOUT: float = 10.0
READ_TIMEOUT: float = 30.0
PING_INTERVAL: float = 30.0
PING_TIMEOUT: float = 60.0

# Score deltas and ban threshold. A peer starts at 0.
SCORE_MALFORMED_FRAME: int = -10
SCORE_INVALID_TX: int = -20
SCORE_INVALID_BLOCK: int = -20
SCORE_PROTOCOL_VIOLATION: int = -50
SCORE_RATE_LIMIT: int = -1
SCORE_VALID_RELAY: int = 1
SCORE_DECAY_PERIOD: float = 60.0
BAN_THRESHOLD: int = -100


# ---- errors ----

class RelayError(Exception):
    """Base class for all Assignment-6 errors."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


class ProtocolError(RelayError):
    """A frame or message failed wire-level validation."""


class HandshakeError(ProtocolError):
    """Version exchange failed."""


class PeerMisbehaviorError(RelayError):
    """A peer sent something that violates protocol policy."""

    def __init__(self, code: str, detail: str = "", score_delta: int = 0) -> None:
        self.score_delta = score_delta
        super().__init__(code, detail)


class MempoolError(RelayError):
    """A transaction cannot be admitted to the mempool."""


class ChainSubmitError(RelayError):
    """ChainState.submit_block rejected a block."""


# ---- time and small helpers ----

def now_iso() -> str:
    """UTC ISO-8601 timestamp with millisecond precision and a trailing 'Z'."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def random_nonce() -> int:
    """Random 63-bit nonce used to detect a node connecting to itself."""
    return secrets.randbits(63)


def safe_int(value: Any, default: int = 0) -> int:
    """Convert to int, returning default on failure. Never raises."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# ---- structured logging (task 7) ----

class JSONFormatter(logging.Formatter):
    """One JSON object per record, sorted keys, no whitespace."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": getattr(record, "ts", ""),
            "node_id": getattr(record, "node_id", ""),
            "peer_id": getattr(record, "peer_id", ""),
            "object_id": getattr(record, "object_id", ""),
            "event": getattr(record, "event", record.getMessage()),
            "level": record.levelname,
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            entry.update(fields)
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, sort_keys=True, separators=(",", ":"), default=str)


_configured_loggers: set[tuple[str, str]] = set()


def configure_logging(node_id: str, log_path: Path | None = None,
                      level: int = logging.INFO) -> logging.Logger:
    """Return a JSON logger named f"blockchain.{node_id}".

    Idempotent per (node_id, destination). Writes to stderr when log_path is None.
    """
    logger = logging.getLogger(f"blockchain.{node_id}")
    logger.setLevel(level)
    logger.propagate = False

    destination = str(log_path) if log_path is not None else "<stderr>"
    key = (node_id, destination)
    if key in _configured_loggers:
        return logger

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = logging.FileHandler(log_path, encoding="utf-8")
    else:
        handler = logging.StreamHandler(sys.stderr)

    handler.setFormatter(JSONFormatter())
    logger.addHandler(handler)
    _configured_loggers.add(key)
    return logger


def log_event(logger: logging.Logger, event: str, *,
              peer_id: str = "", object_id: str = "",
              level: int = logging.INFO, **fields: Any) -> None:
    """Emit one structured record with the fields required by task 7."""
    node_id = logger.name.rsplit(".", 1)[-1]
    logger.log(level, event, extra={
        "ts": now_iso(),
        "node_id": node_id,
        "peer_id": peer_id,
        "object_id": object_id,
        "event": event,
        "fields": fields,
    })