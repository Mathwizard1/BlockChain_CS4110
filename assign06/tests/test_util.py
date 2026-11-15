from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from conftest import print_result
from blockchain.util import (
    BAN_THRESHOLD,
    INV_KIND_BLOCK,
    INV_KIND_TX,
    JSONFormatter,
    LENGTH_PREFIX_BYTES,
    MAX_MESSAGE_SIZE,
    ChainSubmitError,
    HandshakeError,
    MempoolError,
    PeerMisbehaviorError,
    ProtocolError,
    RelayError,
    configure_logging,
    log_event,
    now_iso,
    random_nonce,
    safe_int,
)


# ---- errors ----

@print_result
def test_relay_error_str_with_detail():
    e = RelayError("CODE", "why")
    assert str(e) == "CODE: why"
    assert e.code == "CODE"
    assert e.detail == "why"


@print_result
def test_relay_error_str_without_detail():
    e = RelayError("CODE")
    assert str(e) == "CODE"
    assert e.detail == ""


@print_result
def test_protocol_error_is_relay_error():
    assert issubclass(ProtocolError, RelayError)


@print_result
def test_handshake_error_is_protocol_error():
    assert issubclass(HandshakeError, ProtocolError)


@print_result
def test_specialized_errors_are_relay_errors():
    assert issubclass(MempoolError, RelayError)
    assert issubclass(ChainSubmitError, RelayError)
    assert issubclass(PeerMisbehaviorError, RelayError)


@print_result
def test_peer_misbehavior_keeps_score_delta():
    e = PeerMisbehaviorError("BAD", "detail", score_delta=-20)
    assert e.score_delta == -20
    assert e.code == "BAD"
    assert e.detail == "detail"


# ---- constants ----

@print_result
def test_protocol_constants_are_consistent():
    assert LENGTH_PREFIX_BYTES == 4
    assert MAX_MESSAGE_SIZE > 0
    assert INV_KIND_TX == "tx"
    assert INV_KIND_BLOCK == "block"
    assert BAN_THRESHOLD < 0


# ---- helpers ----

@print_result
def test_now_iso_ends_with_z_and_has_millis():
    s = now_iso()
    assert s.endswith("Z")
    assert "." in s


@print_result
def test_random_nonce_is_63_bit_nonnegative():
    for _ in range(20):
        n = random_nonce()
        assert 0 <= n < (1 << 63)


@print_result
def test_safe_int_valid_and_invalid():
    assert safe_int("12") == 12
    assert safe_int(12) == 12
    assert safe_int(None, default=-1) == -1
    assert safe_int("nope", default=-1) == -1
    assert safe_int(object(), default=0) == 0


# ---- logging ----

@print_result
def test_json_formatter_serializes_extra_fields():
    formatter = JSONFormatter()
    record = logging.LogRecord(
        name="blockchain.x", level=logging.INFO, pathname="", lineno=0,
        msg="evt", args=(), exc_info=None,
    )
    record.ts = "2026-01-01T00:00:00.000Z"
    record.node_id = "n0"
    record.peer_id = "p1"
    record.object_id = "o1"
    record.event = "evt"
    record.fields = {"foo": 1, "bar": [1, 2]}
    parsed = json.loads(formatter.format(record))
    assert parsed["foo"] == 1
    assert parsed["bar"] == [1, 2]
    assert parsed["peer_id"] == "p1"
    assert parsed["event"] == "evt"


@print_result
def test_json_formatter_handles_unserializable_fields():
    formatter = JSONFormatter()
    record = logging.LogRecord(
        name="blockchain.x", level=logging.INFO, pathname="", lineno=0,
        msg="evt", args=(), exc_info=None,
    )
    record.ts = "2026-01-01T00:00:00.000Z"
    record.node_id = "n0"
    record.peer_id = ""
    record.object_id = ""
    record.event = "evt"
    record.fields = {"bad": object()}
    parsed = json.loads(formatter.format(record))
    assert "bad" in parsed


@print_result
def test_log_event_derives_node_id_from_logger_name(caplog):
    logger = logging.getLogger("blockchain.mynode")
    logger.handlers = []
    logger.propagate = True
    logger.setLevel(logging.INFO)

    with caplog.at_level(logging.INFO, logger="blockchain.mynode"):
        log_event(logger, "evt")

    assert caplog.records[0].node_id == "mynode"


@print_result
def test_configure_logging_is_idempotent(tmp_path: Path):
    log_path = tmp_path / "x.jsonl"
    l1 = configure_logging("idempotent-node", log_path=log_path)
    l2 = configure_logging("idempotent-node", log_path=log_path)
    assert l1 is l2
    assert len(l1.handlers) == 1


@print_result
def test_configure_logging_writes_jsonl(tmp_path: Path):
    log_path = tmp_path / "sub" / "n1.jsonl"
    logger = configure_logging("n1", log_path=log_path)
    log_event(logger, "hello", peer_id="p1")
    for h in list(logger.handlers):
        h.flush()
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["event"] == "hello"
    assert entry["node_id"] == "n1"
    assert entry["peer_id"] == "p1"
    assert "ts" in entry and entry["ts"].endswith("Z")


@print_result
def test_configure_logging_creates_parent_dirs(tmp_path: Path):
    log_path = tmp_path / "deep" / "nest" / "n.jsonl"
    logger = configure_logging("deep-node", log_path=log_path)
    log_event(logger, "evt")
    for h in list(logger.handlers):
        h.flush()
    assert log_path.exists()