from __future__ import annotations

import abc
import asyncio
import contextlib
import json

from .protocol import decode_message
from .util import (
    HANDSHAKE_TIMEOUT,
    LENGTH_PREFIX_BYTES,
    MAX_MESSAGE_SIZE,
    ProtocolError,
)


# ---- framing (task 2) ----

class StreamDecoder:
    """Turn a byte stream into typed messages.

    Wire format: [4-byte big-endian length][UTF-8 JSON payload].
    """

    def __init__(self, max_frame: int = MAX_MESSAGE_SIZE) -> None:
        self._max_frame = max_frame
        self._buffer = bytearray()

    @property
    def buffered_bytes(self) -> int:
        return len(self._buffer)

    def feed(self, chunk: bytes) -> list:
        self._buffer.extend(chunk)
        messages: list = []
        while True:
            if len(self._buffer) < LENGTH_PREFIX_BYTES:
                break
            length = int.from_bytes(self._buffer[:LENGTH_PREFIX_BYTES], "big")
            if length <= 0:
                raise ProtocolError("EMPTY_FRAME")
            if length > self._max_frame:
                raise ProtocolError("OVERSIZE_FRAME", str(length))
            frame_end = LENGTH_PREFIX_BYTES + length
            if len(self._buffer) < frame_end:
                break
            payload = bytes(self._buffer[LENGTH_PREFIX_BYTES:frame_end])
            del self._buffer[:frame_end]
            try:
                wire = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ProtocolError("BAD_JSON", str(exc)) from exc
            messages.append(decode_message(wire))
        return messages


def encode_frame(msg) -> bytes:
    payload = json.dumps(
        msg.to_dict(),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(payload) > MAX_MESSAGE_SIZE:
        raise ProtocolError("OVERSIZE_FRAME", str(len(payload)))
    return len(payload).to_bytes(LENGTH_PREFIX_BYTES, "big") + payload


# ---- transports ----

class Transport(abc.ABC):
    peer_addr: tuple[str, int] | None

    @property
    @abc.abstractmethod
    def is_closed(self) -> bool: ...

    @abc.abstractmethod
    async def send(self, data: bytes) -> None: ...

    @abc.abstractmethod
    async def recv(self) -> bytes: ...

    @abc.abstractmethod
    async def close(self) -> None: ...


class TcpTransport(Transport):
    def __init__(self, reader: asyncio.StreamReader,
                 writer: asyncio.StreamWriter,
                 peer_addr: tuple[str, int] | None) -> None:
        self._reader = reader
        self._writer = writer
        self.peer_addr = peer_addr
        self._closed = False

    @classmethod
    async def connect(cls, host: str, port: int,
                      timeout: float = HANDSHAKE_TIMEOUT) -> TcpTransport:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout,
        )
        return cls(reader, writer, (host, port))

    @classmethod
    async def accept(cls, reader: asyncio.StreamReader,
                     writer: asyncio.StreamWriter) -> TcpTransport:
        peer = writer.get_extra_info("peername")
        addr = (str(peer[0]), int(peer[1])) if peer else None
        return cls(reader, writer, addr)

    @property
    def is_closed(self) -> bool:
        return self._closed or self._writer.is_closing()

    async def send(self, data: bytes) -> None:
        if self.is_closed:
            raise ProtocolError("CLOSED", "send on closed transport")
        self._writer.write(data)
        await self._writer.drain()

    async def recv(self) -> bytes:
        if self.is_closed:
            raise ProtocolError("CLOSED", "recv on closed transport")
        chunk = await self._reader.read(65536)
        if not chunk:
            self._closed = True
            raise ProtocolError("CLOSED", "peer closed connection")
        return chunk

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._writer.close()
        with contextlib.suppress(Exception):
            await self._writer.wait_closed()


class InMemoryTransport(Transport):
    """Deterministic in-process transport for the partition experiment.

    `pair()` returns two linked instances. `latency_ms` and `blocked` are
    plain attributes: the experiment sets them directly to simulate delay
    or a partition. A blocked sender silently drops (the peer never sees it),
    which is exactly what a real partition looks like to the receiver.
    """

    def __init__(self, peer_addr: tuple[str, int] | None = None) -> None:
        self.peer_addr = peer_addr
        self.latency_ms: float = 0.0
        self.blocked: bool = False
        self._inbox: asyncio.Queue[bytes] = asyncio.Queue()
        self._outbox: asyncio.Queue[bytes] = asyncio.Queue()
        self._closed = False

    @classmethod
    def pair(cls) -> tuple[InMemoryTransport, InMemoryTransport]:
        a = cls()
        b = cls()
        a._outbox = b._inbox
        b._outbox = a._inbox
        return a, b

    @property
    def is_closed(self) -> bool:
        return self._closed

    async def send(self, data: bytes) -> None:
        if self.is_closed:
            raise ProtocolError("CLOSED", "send on closed transport")
        if self.blocked:
            return
        if self.latency_ms > 0:
            await asyncio.sleep(self.latency_ms / 1000.0)
        await self._outbox.put(data)

    async def recv(self) -> bytes:
        if self.is_closed:
            raise ProtocolError("CLOSED", "recv on closed transport")
        return await self._inbox.get()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with contextlib.suppress(Exception):
            await self._inbox.put(b"")
        with contextlib.suppress(Exception):
            await self._outbox.put(b"")