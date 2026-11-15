from __future__ import annotations

import time
from dataclasses import dataclass, field

from .protocol import InvItem, Version, Verack
from .transport import StreamDecoder, Transport
from .util import (
    BAN_THRESHOLD,
    PEER_BURST,
    PEER_MSGS_PER_SEC,
    SCORE_DECAY_PERIOD,
    SCORE_VALID_RELAY,
)


# ---- score ----

@dataclass
class PeerScore:
    """Integer reputation for one peer.

    Starts at 0. Positive values are capped at SCORE_VALID_RELAY * 10.
    Negative values decay back toward 0 at +1 per SCORE_DECAY_PERIOD seconds.
    A peer with value <= BAN_THRESHOLD is banned.
    """

    value: int = 0
    last_decay_at: float = field(default_factory=time.monotonic)

    REWARD_CAP: int = SCORE_VALID_RELAY * 10

    def penalize(self, delta: int) -> None:
        """Apply a negative delta. `delta` is expected to be negative."""
        self.value += delta

    def reward(self, delta: int = SCORE_VALID_RELAY) -> None:
        """Apply a positive delta, capped at REWARD_CAP."""
        self.value = min(self.REWARD_CAP, self.value + delta)

    def decay(self, now: float | None = None) -> None:
        """Move value one step toward 0 per elapsed SCORE_DECAY_PERIOD."""
        if now is None:
            now = time.monotonic()
        elapsed = now - self.last_decay_at
        if elapsed < SCORE_DECAY_PERIOD:
            return
        steps = int(elapsed // SCORE_DECAY_PERIOD)
        if self.value > 0:
            self.value = max(0, self.value - steps)
        elif self.value < 0:
            self.value = min(0, self.value + steps)
        self.last_decay_at += steps * SCORE_DECAY_PERIOD

    @property
    def banned(self) -> bool:
        return self.value <= BAN_THRESHOLD


# ---- rate limiter ----

@dataclass
class TokenBucket:
    """Classic token bucket: `burst` capacity, refilled at `rate_per_sec`."""

    rate_per_sec: float = PEER_MSGS_PER_SEC
    burst: int = PEER_BURST
    tokens: float = field(init=False)
    last_refill: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        self.tokens = float(self.burst)

    def try_consume(self, n: int = 1, now: float | None = None) -> bool:
        """Consume `n` tokens if available. Returns True on success."""
        if now is None:
            now = time.monotonic()
        elapsed = now - self.last_refill
        if elapsed > 0:
            self.tokens = min(self.burst, self.tokens + elapsed * self.rate_per_sec)
            self.last_refill = now
        if self.tokens < n:
            return False
        self.tokens -= n
        return True


# ---- peer ----

@dataclass
class Peer:
    """Per-connection state. One instance per connected peer."""

    transport: Transport
    direction: str                        # "inbound" | "outbound"
    peer_id: str = ""                     # set after Version exchange
    version: Version | None = None
    verack_received: bool = False
    handshake_done: bool = False
    connected_at: float = field(default_factory=time.monotonic)
    last_recv_at: float = field(default_factory=time.monotonic)
    last_ping_at: float = 0.0
    last_ping_nonce: int = 0
    ping_rtt_ms: float = 0.0
    decoder: StreamDecoder = field(default_factory=StreamDecoder)
    score: PeerScore = field(default_factory=PeerScore)
    bucket: TokenBucket = field(default_factory=TokenBucket)
    known_inv: set[InvItem] = field(default_factory=set)

    @property
    def addr(self) -> tuple[str, int] | None:
        return self.transport.peer_addr

    @property
    def banned(self) -> bool:
        return self.score.banned

    def know(self, item: InvItem) -> bool:
        """Return True if we have already announced `item` to this peer."""
        return item in self.known_inv

    def remember(self, item: InvItem) -> None:
        """Record that `item` has been announced to this peer."""
        self.known_inv.add(item)

    def note_recv(self) -> None:
        self.last_recv_at = time.monotonic()

    def note_ping(self, nonce: int, now: float | None = None) -> None:
        self.last_ping_at = now if now is not None else time.monotonic()
        self.last_ping_nonce = nonce

    def note_pong(self, nonce: int, now: float | None = None) -> None:
        if nonce != self.last_ping_nonce:
            return
        now = now if now is not None else time.monotonic()
        self.ping_rtt_ms = max(0.0, (now - self.last_ping_at) * 1000.0)