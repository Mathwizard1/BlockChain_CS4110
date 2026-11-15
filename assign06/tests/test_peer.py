from __future__ import annotations

import time

import pytest

from conftest import print_result
from blockchain.peer import Peer, PeerScore, TokenBucket
from blockchain.protocol import InvItem
from blockchain.transport import InMemoryTransport
from blockchain.util import (
    BAN_THRESHOLD,
    PEER_BURST,
    PEER_MSGS_PER_SEC,
    SCORE_DECAY_PERIOD,
    SCORE_MALFORMED_FRAME,
    SCORE_VALID_RELAY,
)


# ---- PeerScore: baseline ----

@print_result
def test_peer_score_starts_at_zero():
    s = PeerScore()
    assert s.value == 0
    assert not s.banned


@print_result
def test_peer_score_penalize():
    s = PeerScore()
    s.penalize(SCORE_MALFORMED_FRAME)
    assert s.value == SCORE_MALFORMED_FRAME


@print_result
def test_peer_score_reward_caps_at_cap():
    s = PeerScore()
    for _ in range(100):
        s.reward(SCORE_VALID_RELAY)
    assert s.value == s.REWARD_CAP


@print_result
def test_peer_score_reward_from_negative_reduces_magnitude():
    s = PeerScore()
    s.penalize(-50)
    s.reward(SCORE_VALID_RELAY)
    assert s.value == -49


# ---- PeerScore: ban threshold ----

@print_result
def test_peer_score_bans_at_threshold():
    s = PeerScore()
    s.penalize(BAN_THRESHOLD)
    assert s.value == BAN_THRESHOLD
    assert s.banned


@print_result
def test_peer_score_below_threshold_is_banned():
    s = PeerScore()
    s.penalize(BAN_THRESHOLD - 5)
    assert s.banned


@print_result
def test_peer_score_above_threshold_not_banned():
    s = PeerScore()
    s.penalize(BAN_THRESHOLD + 1)
    assert not s.banned


# ---- PeerScore: decay ----

@print_result
def test_peer_score_decay_no_op_before_period():
    s = PeerScore()
    s.penalize(-10)
    s.decay(now=s.last_decay_at + SCORE_DECAY_PERIOD * 0.5)
    assert s.value == -10


@print_result
def test_peer_score_decay_toward_zero():
    s = PeerScore()
    s.penalize(-10)
    s.decay(now=s.last_decay_at + SCORE_DECAY_PERIOD)
    assert s.value == -9


@print_result
def test_peer_score_decay_multiple_periods():
    s = PeerScore()
    s.penalize(-10)
    s.decay(now=s.last_decay_at + SCORE_DECAY_PERIOD * 5)
    assert s.value == -5


@print_result
def test_peer_score_decay_clamps_at_zero():
    s = PeerScore()
    s.penalize(-3)
    s.decay(now=s.last_decay_at + SCORE_DECAY_PERIOD * 10)
    assert s.value == 0


@print_result
def test_peer_score_decay_from_positive():
    s = PeerScore()
    s.reward(5)
    s.decay(now=s.last_decay_at + SCORE_DECAY_PERIOD * 3)
    assert s.value == 2


# ---- TokenBucket: baseline ----

@print_result
def test_token_bucket_starts_full():
    b = TokenBucket()
    assert b.tokens == float(PEER_BURST)


@print_result
def test_token_bucket_consume_within_burst():
    b = TokenBucket()
    for _ in range(PEER_BURST):
        assert b.try_consume()


@print_result
def test_token_bucket_consume_beyond_burst_fails():
    b = TokenBucket()
    for _ in range(PEER_BURST):
        b.try_consume()
    assert not b.try_consume()


@print_result
def test_token_bucket_refills_after_time():
    b = TokenBucket()
    for _ in range(PEER_BURST):
        b.try_consume()
    assert not b.try_consume()
    later = b.last_refill + 1.0  # 1 second → rate_per_sec tokens back
    assert b.try_consume(now=later)


@print_result
def test_token_bucket_does_not_exceed_burst_on_refill():
    b = TokenBucket()
    later = b.last_refill + 100.0
    b.try_consume(now=later)
    assert b.tokens <= float(PEER_BURST)


@print_result
def test_token_bucket_rate_matches_constant():
    b = TokenBucket()
    assert b.rate_per_sec == PEER_MSGS_PER_SEC


# ---- Peer: construction ----

@print_result
def test_peer_defaults():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    assert p.peer_id == ""
    assert p.version is None
    assert p.verack_received is False
    assert p.handshake_done is False
    assert p.ping_rtt_ms == 0.0
    assert p.score.value == 0
    assert not p.banned
    assert not p.know(InvItem("tx", "aa" * 32))


@print_result
def test_peer_addr_from_transport():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="inbound")
    assert p.addr is None  # InMemoryTransport has no peer_addr by default


# ---- Peer: known_inv suppression ----

@print_result
def test_peer_remember_and_know():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    item = InvItem("block", "bb" * 32)
    assert not p.know(item)
    p.remember(item)
    assert p.know(item)


@print_result
def test_peer_known_inv_distinguishes_kind():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    tx_item = InvItem("tx", "aa" * 32)
    blk_item = InvItem("block", "aa" * 32)
    p.remember(tx_item)
    assert p.know(tx_item)
    assert not p.know(blk_item)


# ---- Peer: recv/ping/pong bookkeeping ----

@print_result
def test_peer_note_recv_advances_timestamp():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    before = p.last_recv_at
    time.sleep(0.05)
    p.note_recv()
    assert p.last_recv_at > before


@print_result
def test_peer_note_ping_sets_nonce_and_time():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    p.note_ping(12345)
    assert p.last_ping_nonce == 12345
    assert p.last_ping_at > 0


@print_result
def test_peer_note_pong_matching_nonce_updates_rtt():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    p.note_ping(99, now=1000.0)
    p.note_pong(99, now=1000.05)
    assert p.ping_rtt_ms == pytest.approx(50.0, rel=1e-6)


@print_result
def test_peer_note_pong_mismatched_nonce_ignored():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    p.note_ping(99, now=1000.0)
    p.note_pong(100, now=1000.05)
    assert p.ping_rtt_ms == 0.0


@print_result
def test_peer_note_pong_clamps_negative_rtt_to_zero():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    p.note_ping(7, now=1000.1)
    p.note_pong(7, now=1000.05)
    assert p.ping_rtt_ms == 0.0


# ---- Peer: banned property reflects score ----

@print_result
def test_peer_banned_when_score_below_threshold():
    t, _ = InMemoryTransport.pair()
    p = Peer(transport=t, direction="outbound")
    p.score.penalize(BAN_THRESHOLD)
    assert p.banned