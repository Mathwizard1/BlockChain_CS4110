from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from dataclasses import dataclass

from chainstate import Block, Coinbase, ChainState, Miner
from chainstate.util import (
    BlockchainError as ChainBlockchainError,
    ValidationError as ChainValidationError,
)
from utxo_ledger import (
    KeyPair,
    P2PKH,
    PrevOutput,
    Transaction,
    TxInput,
    TxOutput,
    UTXOLedger,
)
from utxo_ledger.util import (
    InsufficientFunds as LedgerInsufficientFunds,
    LedgerError as LedgerErrorT,
    ValidationError as LedgerValidationError,
)

from .mempool import AddResult, Mempool, Verdict
from .peer import Peer
from .protocol import (
    BlockMessage,
    ErrorMessage,
    GetData,
    GetPeers,
    Inv,
    InvItem,
    Peers,
    Ping,
    Pong,
    TxMessage,
    Verack,
    Version,
    block_from_dict,
)
from .transport import TcpTransport, Transport, encode_frame
from .util import (
    HANDSHAKE_TIMEOUT,
    INV_KIND_BLOCK,
    INV_KIND_TX,
    MAX_INV_ITEMS,
    MEMPOOL_EXPIRE_INTERVAL,
    PING_INTERVAL,
    PING_TIMEOUT,
    PROTOCOL_VERSION,
    READ_TIMEOUT,
    SCORE_INVALID_BLOCK,
    SCORE_INVALID_TX,
    SCORE_MALFORMED_FRAME,
    SCORE_PROTOCOL_VIOLATION,
    SCORE_RATE_LIMIT,
    SCORE_VALID_RELAY,
    USER_AGENT,
    ChainSubmitError,
    HandshakeError,
    MempoolError,
    ProtocolError,
    RelayError,
    configure_logging,
    log_event,
    random_nonce,
)


@dataclass(frozen=True)
class SubmitOutcome:
    accepted: bool
    became_tip: bool
    connected: tuple[Block, ...]
    disconnected: tuple[Block, ...]
    error: RelayError | None = None


class Node:
    """One network participant. Owns a ChainState, a Mempool, and connections."""

    def __init__(
        self,
        node_id: str,
        *,
        listen_port: int = 0,
        miner_pubkey: bytes,
        mempool_policy: str = "reject",
    ) -> None:
        self.node_id = node_id
        self.listen_port = listen_port
        self._miner_pubkey = miner_pubkey

        self.chain = ChainState()
        self.mempool = Mempool(policy=mempool_policy)
        self._chain_lock = threading.Lock()

        self.peers: dict[str, Peer] = {}
        self._server: asyncio.AbstractServer | None = None
        self._tasks: set[asyncio.Task] = set()
        self._shutdown = asyncio.Event()
        self._version_nonce = random_nonce()

        self.log = configure_logging(node_id)

    # ---- lifecycle ----

    async def start(self, host: str = "127.0.0.1", port: int | None = None) -> int:
        listen_port = port if port is not None else self.listen_port
        self._server = await asyncio.start_server(
            self._accept_connection, host, listen_port,
        )
        bound = self._server.sockets[0].getsockname()[1]
        self.listen_port = bound
        self._spawn(self._ping_loop())
        self._spawn(self._mempool_loop())
        log_event(self.log, "node_started", node_id=self.node_id,
                  listen_port=bound)
        return bound

    async def stop(self) -> None:
        self._shutdown.set()
        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await self._server.wait_closed()
        for peer in list(self.peers.values()):
            await self._disconnect(peer, reason="node_stop")
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    async def connect(self, host: str, port: int) -> None:
        transport = await TcpTransport.connect(host, port)
        await self.connect_via_transport(transport)

    async def connect_via_transport(self, transport: Transport) -> Peer:
        peer = Peer(transport=transport, direction="outbound")
        self._spawn(self._serve_peer(peer))
        return peer

    # ---- public queries ----

    def tip_hash(self) -> str:
        with self._chain_lock:
            return self.chain.tip.hash

    def tip_height(self) -> int:
        with self._chain_lock:
            return self.chain.height

    def total_work(self) -> int:
        with self._chain_lock:
            return self.chain.total_work()

    def active_chain_hashes(self) -> tuple[str, ...]:
        with self._chain_lock:
            return tuple(b.hash for b in self.chain.active_chain())

    def stale_block_hashes(self) -> tuple[str, ...]:
        with self._chain_lock:
            return tuple(b.hash for b in self.chain.stale_blocks())

    def list_utxos(self) -> list[tuple[PrevOutput, TxOutput]]:
        with self._chain_lock:
            return self.chain.utxo.list_utxos()

    # ---- public mutations ----

    async def submit_external_tx(self, tx: Transaction) -> AddResult:
        result = self._admit_tx(tx, peer_id="external")
        if result.verdict == Verdict.ACCEPTED:
            await self._announce_tx(tx)
        return result

    async def submit_external_block(self, block: Block) -> SubmitOutcome:
        outcome = self._submit_block(block)
        if outcome.accepted:
            await self._announce_block(block)
        return outcome

    async def mine_block_now(self) -> Block:
        with self._chain_lock:
            txs = self.mempool.select_for_block()
            tip_hash = self.chain.tip.hash
            height = self.chain.height + 1
            bits = self.chain.bits
            reward = self.chain.reward
        cb = Coinbase.build(height, reward, self._miner_pubkey,
                            extra=tip_hash.encode())
        block = Block.build(tip_hash, (cb, *txs), bits)
        await asyncio.get_running_loop().run_in_executor(None, Miner.mine, block.header)
        await self.submit_external_block(block)
        return block

    def build_payment(self, sender: KeyPair, recipient_pubkey: bytes,
                      value: int) -> Transaction:
        """Build and sign a P2PKH payment from the first coin owned by sender."""
        script = P2PKH.for_key(sender.public_bytes).to_script()
        with self._chain_lock:
            coins = [(po, out) for po, out in self.chain.utxo.list_utxos()
                     if out.script == script]
        if not coins:
            raise MempoolError("NO_COIN", "sender has no spendable coin")
        prev_out, prev = coins[0]
        fee = 100
        send_value = min(value, prev.value - fee)
        if send_value <= 0:
            raise MempoolError("DUST", f"coin {prev.value} too small for fee {fee}")
        unsigned = Transaction(
            inputs=(TxInput(prev_output=prev_out,
                            public_key=sender.public_bytes, signature=b""),),
            outputs=(
                TxOutput(value=send_value,
                         script=P2PKH.for_key(recipient_pubkey).to_script()),
                TxOutput(value=prev.value - send_value - fee, script=script),
            ),
        )
        signed_inputs = []
        for idx, inp in enumerate(unsigned.inputs):
            sig = sender.sign(unsigned.sighash_for_input(idx))
            signed_inputs.append(TxInput(prev_output=inp.prev_output,
                                         public_key=sender.public_bytes,
                                         signature=sig))
        return unsigned.with_inputs(signed_inputs)

    # ---- chain access ----

    def _submit_block(self, block: Block) -> SubmitOutcome:
        with self._chain_lock:
            if block.hash in self.chain.blocks:
                return SubmitOutcome(False, False, (), ())
            before = {b.hash for b in self.chain.active_chain()}
            try:
                became_tip = self.chain.submit_block(block)
            except Exception as exc:
                return SubmitOutcome(False, False, (), (),
                                     error=self._normalize_exception(exc))
            after = {b.hash for b in self.chain.active_chain()}
            connected = tuple(self.chain.blocks[h].block for h in sorted(after - before))
            disconnected = tuple(self.chain.blocks[h].block for h in sorted(before - after))
            outcome = SubmitOutcome(True, became_tip, connected, disconnected)
        self._apply_mempool_effects(outcome)
        return outcome

    def _apply_mempool_effects(self, outcome: SubmitOutcome) -> None:
        mined_txids: list[str] = []
        if outcome.connected:
            mined_txids = [
                tx.txid()
                for blk in outcome.connected
                for tx in blk.transactions
                if not Coinbase.is_coinbase(tx)
            ]
            self.mempool.remove_mined(mined_txids)
        if outcome.disconnected:
            with self._chain_lock:
                utxo = self.chain.utxo
            self.mempool.re_add_from_blocks(outcome.disconnected, utxo)

    def _utxo_snapshot(self) -> UTXOLedger:
        with self._chain_lock:
            return self.chain.utxo

    def _has_block(self, block_hash: str) -> bool:
        with self._chain_lock:
            return block_hash in self.chain.blocks

    def _block_for_hash(self, block_hash: str) -> Block | None:
        with self._chain_lock:
            meta = self.chain.blocks.get(block_hash)
            return meta.block if meta else None

    def _admit_tx(self, tx: Transaction, *, peer_id: str) -> AddResult:
        try:
            return self.mempool.add(tx, self._utxo_snapshot(), peer_id=peer_id)
        except (LedgerValidationError, LedgerErrorT, LedgerInsufficientFunds) as exc:
            raise MempoolError("INVALID_TX", str(exc)) from exc

    # ---- connection handling ----

    async def _accept_connection(self, reader: asyncio.StreamReader,
                                 writer: asyncio.StreamWriter) -> None:
        transport = await TcpTransport.accept(reader, writer)
        peer = Peer(transport=transport, direction="inbound")
        self._spawn(self._serve_peer(peer))

    async def _serve_peer(self, peer: Peer) -> None:
        log_event(self.log, "peer_connected", peer_id=peer.peer_id or "?",
                  addr=str(peer.addr))
        try:
            await asyncio.wait_for(
                self._handshake(peer), timeout=HANDSHAKE_TIMEOUT,
            )
        except (asyncio.TimeoutError, HandshakeError, ProtocolError, RelayError) as exc:
            log_event(self.log, "handshake_failed", peer_id=peer.peer_id or "?",
                      reason=str(exc))
            await self._disconnect(peer, reason="handshake_failed")
            return
        self.peers[peer.peer_id] = peer
        log_event(self.log, "handshake_ok", peer_id=peer.peer_id,
                  direction=peer.direction, addr=str(peer.addr))
        try:
            while not peer.transport.is_closed and not self._shutdown.is_set():
                chunk = await asyncio.wait_for(
                    peer.transport.recv(), timeout=READ_TIMEOUT,
                )
                peer.note_recv()
                for msg in peer.decoder.feed(chunk):
                    if not peer.bucket.try_consume():
                        self._score(peer, SCORE_RATE_LIMIT, "rate_limit")
                        continue
                    await self._dispatch(peer, msg)
                    if peer.banned:
                        await self._disconnect(peer, reason="banned")
                        return
        except asyncio.TimeoutError:
            log_event(self.log, "read_timeout", peer_id=peer.peer_id)
        except ProtocolError as exc:
            self._score(peer, SCORE_MALFORMED_FRAME, "malformed_frame")
            log_event(self.log, "protocol_error", peer_id=peer.peer_id,
                      reason=str(exc))
        except RelayError as exc:
            log_event(self.log, "relay_error", peer_id=peer.peer_id,
                      reason=str(exc))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log_event(self.log, "peer_error", peer_id=peer.peer_id,
                      reason=f"{type(exc).__name__}: {exc}")
        finally:
            await self._disconnect(peer, reason="loop_exit")

    async def _handshake(self, peer: Peer) -> None:
        our_version = Version(
            protocol_version=PROTOCOL_VERSION,
            node_id=self.node_id,
            listen_port=self.listen_port,
            best_height=self.tip_height(),
            best_hash=self.tip_hash(),
            best_work=self.total_work(),
            nonce=self._version_nonce,
            user_agent=USER_AGENT,
        )
        await self._send(peer, our_version)

        while not peer.handshake_done:
            chunk = await peer.transport.recv()
            for msg in peer.decoder.feed(chunk):
                if isinstance(msg, Version):
                    await self._handle_version(peer, msg)
                elif isinstance(msg, Verack):
                    await self._handle_verack(peer, msg)
                elif isinstance(msg, ErrorMessage):
                    raise HandshakeError("PEER_ERROR", msg.code)
                else:
                    raise HandshakeError("UNEXPECTED_MSG", msg.msg_type)
                if peer.handshake_done:
                    return

    async def _handle_version(self, peer: Peer, msg: Version) -> None:
        if msg.protocol_version != PROTOCOL_VERSION:
            await self._send(peer, Verack(
                node_id=self.node_id, accepted=False,
                reason=f"protocol {msg.protocol_version}",
            ))
            raise HandshakeError("BAD_VERSION", str(msg.protocol_version))
        if msg.nonce == self._version_nonce:
            await self._send(peer, Verack(
                node_id=self.node_id, accepted=False, reason="self-connection",
            ))
            raise HandshakeError("SELF_CONNECTION")
        peer.peer_id = msg.node_id
        peer.version = msg
        await self._send(peer, Verack(node_id=self.node_id, accepted=True))

    async def _handle_verack(self, peer: Peer, msg: Verack) -> None:
        if not msg.accepted:
            raise HandshakeError("REJECTED", msg.reason)
        peer.verack_received = True
        peer.handshake_done = True

    async def _disconnect(self, peer: Peer, reason: str) -> None:
        if peer.peer_id and self.peers.get(peer.peer_id) is peer:
            del self.peers[peer.peer_id]
        with contextlib.suppress(Exception):
            await peer.transport.close()
        log_event(self.log, "peer_disconnected",
                  peer_id=peer.peer_id or "?", reason=reason,
                  score=peer.score.value)

    # ---- dispatch ----

    async def _dispatch(self, peer: Peer, msg) -> None:
        if isinstance(msg, Ping):
            await self._handle_ping(peer, msg)
        elif isinstance(msg, Pong):
            await self._handle_pong(peer, msg)
        elif isinstance(msg, Inv):
            await self._handle_inv(peer, msg)
        elif isinstance(msg, GetData):
            await self._handle_getdata(peer, msg)
        elif isinstance(msg, TxMessage):
            await self._handle_tx(peer, msg)
        elif isinstance(msg, BlockMessage):
            await self._handle_block(peer, msg)
        elif isinstance(msg, GetPeers):
            await self._handle_getpeers(peer, msg)
        elif isinstance(msg, Peers):
            await self._handle_peers(peer, msg)
        elif isinstance(msg, ErrorMessage):
            await self._handle_error(peer, msg)
        elif isinstance(msg, (Version, Verack)):
            self._score(peer, SCORE_PROTOCOL_VIOLATION, "post_handshake_version")
            raise ProtocolError("DUPLICATE_HANDSHAKE", msg.msg_type)
        else:
            raise ProtocolError("UNHANDLED_MSG", type(msg).__name__)

    # ---- relay ----

    async def _handle_inv(self, peer: Peer, msg: Inv) -> None:
        wanted: list[InvItem] = []
        for item in msg.items:
            if peer.know(item):
                continue
            if item.kind == INV_KIND_TX:
                if item.object_id in self.mempool:
                    peer.remember(item)
                    continue
                wanted.append(item)
            elif item.kind == INV_KIND_BLOCK:
                if self._has_block(item.object_id):
                    peer.remember(item)
                    continue
                wanted.append(item)
        if wanted:
            await self._send(peer, GetData(items=tuple(wanted[:MAX_INV_ITEMS])))

    async def _handle_getdata(self, peer: Peer, msg: GetData) -> None:
        for item in msg.items:
            if item.kind == INV_KIND_TX:
                entry = self.mempool.get(item.object_id)
                if entry is None:
                    self._score(peer, SCORE_PROTOCOL_VIOLATION, "unknown_tx_request")
                    continue
                await self._send(peer, TxMessage(
                    txid=entry.txid, tx=entry.tx.to_dict(),
                ))
            elif item.kind == INV_KIND_BLOCK:
                block = self._block_for_hash(item.object_id)
                if block is None:
                    self._score(peer, SCORE_PROTOCOL_VIOLATION, "unknown_block_request")
                    continue
                await self._send(peer, BlockMessage(block=block.to_dict()))

    async def _handle_tx(self, peer: Peer, msg: TxMessage) -> None:
        try:
            tx = Transaction.from_dict(msg.tx)
        except Exception as exc:
            self._score(peer, SCORE_INVALID_TX, "malformed_tx")
            log_event(self.log, "tx_malformed", peer_id=peer.peer_id,
                      object_id=msg.txid, reason=str(exc))
            return
        if tx.txid() != msg.txid:
            self._score(peer, SCORE_INVALID_TX, "txid_mismatch")
            return
        try:
            result = self._admit_tx(tx, peer_id=peer.peer_id)
        except MempoolError as exc:
            self._score(peer, SCORE_INVALID_TX, "invalid_tx")
            log_event(self.log, "tx_rejected", peer_id=peer.peer_id,
                      object_id=msg.txid, reason=str(exc))
            return
        log_event(self.log, "tx_received", peer_id=peer.peer_id,
                  object_id=msg.txid, verdict=result.verdict.value)
        if result.verdict == Verdict.ACCEPTED:
            self._score(peer, SCORE_VALID_RELAY)
            await self._announce_tx(tx, exclude_peer_id=peer.peer_id)

    async def _handle_block(self, peer: Peer, msg: BlockMessage) -> None:
        try:
            block = block_from_dict(msg.block)
        except ProtocolError as exc:
            self._score(peer, SCORE_INVALID_BLOCK, "malformed_block")
            log_event(self.log, "block_malformed", peer_id=peer.peer_id,
                      reason=str(exc))
            return
        outcome = self._submit_block(block)
        if outcome.error is not None:
            self._score(peer, SCORE_INVALID_BLOCK, "invalid_block")
            log_event(self.log, "block_rejected", peer_id=peer.peer_id,
                      object_id=block.hash, reason=str(outcome.error))
            return
        if not outcome.accepted:
            return
        self._score(peer, SCORE_VALID_RELAY)
        log_event(self.log, "block_accepted", peer_id=peer.peer_id,
                  object_id=block.hash, height=self.tip_height(),
                  became_tip=outcome.became_tip,
                  disconnected=[b.hash for b in outcome.disconnected])
        await self._announce_block(block, exclude_peer_id=peer.peer_id)

    async def _handle_getpeers(self, peer: Peer, msg: GetPeers) -> None:
        addrs = tuple(
            (p.addr[0], p.addr[1])
            for p in self.peers.values()
            if p.peer_id != peer.peer_id and p.addr is not None
        )
        await self._send(peer, Peers(addrs=addrs))

    async def _handle_peers(self, peer: Peer, msg: Peers) -> None:
        for host, port in msg.addrs:
            if any(p.addr == (host, port) for p in self.peers.values()):
                continue
            self._spawn(self._try_dial(host, port))

    async def _try_dial(self, host: str, port: int) -> None:
        try:
            await self.connect(host, port)
        except Exception as exc:
            log_event(self.log, "dial_failed", reason=str(exc),
                      addr=f"{host}:{port}")

    async def _handle_ping(self, peer: Peer, msg: Ping) -> None:
        await self._send(peer, Pong(nonce=msg.nonce))

    async def _handle_pong(self, peer: Peer, msg: Pong) -> None:
        peer.note_pong(msg.nonce)

    async def _handle_error(self, peer: Peer, msg: ErrorMessage) -> None:
        log_event(self.log, "peer_error_msg", peer_id=peer.peer_id,
                  code=msg.code, detail=msg.detail, fatal=msg.fatal)
        if msg.fatal:
            await self._disconnect(peer, reason=f"peer_error:{msg.code}")

    # ---- announcements ----

    async def _announce_tx(self, tx: Transaction, exclude_peer_id: str = "") -> None:
        item = InvItem(kind=INV_KIND_TX, object_id=tx.txid())
        await self._announce_inv(item, exclude_peer_id=exclude_peer_id)

    async def _announce_block(self, block: Block, exclude_peer_id: str = "") -> None:
        item = InvItem(kind=INV_KIND_BLOCK, object_id=block.hash)
        await self._announce_inv(item, exclude_peer_id=exclude_peer_id)

    async def _announce_inv(self, item: InvItem, exclude_peer_id: str = "",
                            force: bool = False) -> None:
        for peer in list(self.peers.values()):
            if peer.peer_id == exclude_peer_id:
                continue
            if not force and peer.know(item):
                continue
            try:
                await self._send(peer, Inv(items=(item,)))
                peer.remember(item)
            except (ProtocolError, RelayError) as exc:
                log_event(self.log, "announce_failed", peer_id=peer.peer_id,
                          object_id=item.object_id, reason=str(exc))

    async def reannounce_all(self) -> None:
        """
        Force re-announcement of the active chain and mempool to every peer.
        """
        with self._chain_lock:
            active_hashes = [b.hash for b in self.chain.active_chain()]
            txids = list(self.mempool.txids())
        for block_hash in active_hashes:
            await self._announce_inv(
                InvItem(kind=INV_KIND_BLOCK, object_id=block_hash), force=True,
            )
        for txid in txids:
            await self._announce_inv(
                InvItem(kind=INV_KIND_TX, object_id=txid), force=True,
            )
        log_event(self.log, "reannounce_all",
                  object_id=active_hashes[-1] if active_hashes else "",
                  block_count=len(active_hashes),
                  tx_count=len(txids))

    async def _send(self, peer: Peer, msg) -> None:
        await peer.transport.send(encode_frame(msg))

    # ---- background loops ----

    async def _ping_loop(self) -> None:
        while not self._shutdown.is_set():
            try:
                await asyncio.sleep(PING_INTERVAL)
            except asyncio.CancelledError:
                raise
            now = asyncio.get_running_loop().time()
            for peer in list(self.peers.values()):
                if peer.last_ping_at and (now - peer.last_ping_at) > PING_TIMEOUT:
                    await self._disconnect(peer, reason="ping_timeout")
                    continue
                nonce = random_nonce()
                with contextlib.suppress(ProtocolError, RelayError):
                    await self._send(peer, Ping(nonce=nonce))
                    peer.note_ping(nonce, now=now)

    async def _mempool_loop(self) -> None:
        while not self._shutdown.is_set():
            try:
                await asyncio.sleep(MEMPOOL_EXPIRE_INTERVAL)
            except asyncio.CancelledError:
                raise
            removed = self.mempool.expire()
            if removed:
                log_event(self.log, "mempool_expired", count=removed)

    # ---- helpers ----

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _score(self, peer: Peer, delta: int, reason: str = "") -> None:
        if delta < 0:
            peer.score.penalize(delta)
        elif delta > 0:
            peer.score.reward(delta)
        log_event(self.log, "peer_score", peer_id=peer.peer_id,
                  delta=delta, value=peer.score.value, reason=reason)

    def _normalize_exception(self, exc: BaseException) -> RelayError:
        if isinstance(exc, (LedgerValidationError, LedgerErrorT,
                            LedgerInsufficientFunds)):
            return MempoolError("INVALID_TX", str(exc))
        if isinstance(exc, (ChainBlockchainError, ChainValidationError)):
            return ChainSubmitError("INVALID_BLOCK", str(exc))
        return RelayError("UNKNOWN", f"{type(exc).__name__}: {exc}")