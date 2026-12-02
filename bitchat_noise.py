"""Bitchat text sessions: Noise XX plus the official 4-byte transport nonce.

Noise handshake primitives come from noiseprotocol 0.3.1. Wire references:
permissionlesstech/bitchat NoiseProtocol.swift, NoiseSession.swift, Packets.swift.
Private plaintext is never passed to the Meshtastic relay by this module.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import struct
import time
import uuid

import nacl.bindings
from noise.connection import Keypair, NoiseConnection


class SessionUnavailable(ValueError):
    pass


@dataclass
class _Pending:
    connection: object
    handshake: object
    initiator: bool
    first: bytes = b''
    started: float = field(default_factory=time.monotonic)


@dataclass
class _Transport:
    send: bytearray
    receive: bytearray
    sent: int = 0
    highest: int = -1
    seen: set = field(default_factory=set)
    created: float = field(default_factory=time.monotonic)

    def clear(self):
        """Discard handshake state and transport keys for the affected sessions."""
        self.send[:] = b'\0' * len(self.send)
        self.receive[:] = b'\0' * len(self.receive)
        self.seen.clear()


class NoiseSessions:
    MAX_SESSIONS = 64
    HANDSHAKE_SECONDS = 30.0
    SESSION_SECONDS = 3600.0
    REPLAY_WINDOW = 1024

    def __init__(self, private_key: bytes):
        """Initialize Noise Sessions state and its owned resources."""
        if len(private_key) != 32:
            raise ValueError('Invalid Noise identity key')
        self._private = bytearray(private_key)
        public = nacl.bindings.crypto_scalarmult_base(private_key)
        self.local_peer = hashlib.sha256(public).digest()[:8].hex()
        self._pending = {}
        self._sessions = {}

    def _new(self, peer: str, initiator: bool) -> _Pending:
        """Create a Noise XX handshake with the client static key and deployed prologue."""
        if len(peer) != 16 or len(bytes.fromhex(peer)) != 8 or peer == self.local_peer:
            raise ValueError('Invalid Noise peer')
        now = time.monotonic()
        for key, value in list(self._pending.items()):
            if now - value.started > self.HANDSHAKE_SECONDS:
                del self._pending[key]
        if peer not in self._pending and len(self._pending) >= self.MAX_SESSIONS:
            raise SessionUnavailable('Too many pending private sessions')
        connection = NoiseConnection.from_name(b'Noise_XX_25519_ChaChaPoly_SHA256')
        connection.set_keypair_from_private_bytes(Keypair.STATIC, bytes(self._private))
        connection.set_prologue(b'')
        if initiator:
            connection.set_as_initiator()
        else:
            connection.set_as_responder()
        connection.start_handshake()
        pending = _Pending(connection, connection.noise_protocol.handshake_state, initiator)
        self._pending[peer] = pending
        return pending

    def start(self, peer: str) -> bytes | None:
        """Begin a peer handshake unless an existing exchange already owns it."""
        pending = self._pending.get(peer)
        if pending and time.monotonic() - pending.started <= self.HANDSHAKE_SECONDS:
            return None
        pending = self._new(peer, True)
        pending.first = bytes(pending.connection.write_message())
        return pending.first

    def handshake(self, peer: str, message: bytes, expected_static: bytes | None = None) -> bytes | None:
        """Advance Noise XX and bind the authenticated remote static identity."""
        if not 32 <= len(message) <= 512:
            raise ValueError('Invalid Noise handshake length')
        pending = self._pending.get(peer)
        if len(message) == 32:
            if pending and pending.initiator and self.local_peer < peer:
                return pending.first
            pending = self._new(peer, False)
        if pending is None or time.monotonic() - pending.started > self.HANDSHAKE_SECONDS:
            self._pending.pop(peer, None)
            raise SessionUnavailable('Private handshake is not active')
        try:
            pending.connection.read_message(message)
            response = None
            if not pending.connection.handshake_finished:
                response = bytes(pending.connection.write_message())
            if pending.connection.handshake_finished:
                remote = pending.handshake.rs.public_bytes
                if hashlib.sha256(remote).digest()[:8].hex() != peer:
                    raise ValueError('Noise static key does not match the peer ID')
                if expected_static is not None and not hmac.compare_digest(remote, expected_static):
                    raise ValueError('Noise static key changed')
                protocol = pending.connection.noise_protocol
                transport = _Transport(bytearray(protocol.cipher_state_encrypt.k),
                                       bytearray(protocol.cipher_state_decrypt.k))
                if peer in self._sessions:
                    self._sessions[peer].clear()
                elif len(self._sessions) >= self.MAX_SESSIONS:
                    oldest = min(self._sessions, key=lambda key: self._sessions[key].created)
                    self._sessions.pop(oldest).clear()
                self._sessions[peer] = transport
                del self._pending[peer]
            return response
        except Exception:
            self._pending.pop(peer, None)
            # An unauthenticated handshake must not destroy an established session.
            raise

    def ready(self, peer: str) -> bool:
        """Report whether an authenticated Noise transport exists for this peer."""
        session = self._sessions.get(peer)
        return bool(session and time.monotonic() - session.created < self.SESSION_SECONDS)

    def _session(self, peer):
        """Retrieve the authenticated peer session or reject unavailable encryption."""
        if not self.ready(peer):
            raise SessionUnavailable('Private session is not established')
        return self._sessions[peer]

    def encrypt(self, peer: str, plaintext: bytes) -> bytes:
        """Encrypt a private payload with the deployed counter layout and fresh nonce."""
        session = self._session(peer)
        if session.sent >= 0xFFFFFFFF or len(plaintext) > 16384:
            raise SessionUnavailable('Private session needs renewal')
        counter = session.sent
        nonce = b'\0' * 4 + counter.to_bytes(8, 'little')
        encrypted = nacl.bindings.crypto_aead_chacha20poly1305_ietf_encrypt(
            plaintext, None, nonce, bytes(session.send))
        session.sent += 1
        return struct.pack('>I', counter) + encrypted

    def decrypt(self, peer: str, payload: bytes) -> bytes:
        """Authenticate a private frame and enforce its replay window."""
        session = self._session(peer)
        if not 20 <= len(payload) <= 16404:
            raise ValueError('Invalid private ciphertext length')
        counter = int.from_bytes(payload[:4], 'big')
        if counter >= 0xFFFFFFFF or counter in session.seen or counter <= session.highest - self.REPLAY_WINDOW:
            raise ValueError('Private ciphertext replay')
        nonce = b'\0' * 4 + counter.to_bytes(8, 'little')
        plaintext = nacl.bindings.crypto_aead_chacha20poly1305_ietf_decrypt(
            payload[4:], None, nonce, bytes(session.receive))
        # Only authenticated packets may advance replay state.
        session.highest = max(session.highest, counter)
        session.seen.add(counter)
        session.seen = {value for value in session.seen if value > session.highest - self.REPLAY_WINDOW}
        return plaintext

    def clear(self):
        """Discard handshake state and transport keys for the affected sessions."""
        for session in self._sessions.values():
            session.clear()
        self._sessions.clear()
        self._pending.clear()
        self._private[:] = b'\0' * len(self._private)


def private_text(text: str, message_id: str | None = None) -> tuple[str, bytes]:
    """Encode private text with its stable application message identifier."""
    content = text.encode('utf-8')
    identity = (message_id or str(uuid.uuid4())).encode('utf-8')
    if not content or len(content) > 255 or not identity or len(identity) > 255:
        raise ValueError('Private text is limited to 255 UTF-8 bytes')
    return identity.decode('utf-8'), b'\x01\x00' + bytes([len(identity)]) + identity + b'\x01' + bytes([len(content)]) + content


def read_private_text(payload: bytes) -> tuple[str, str] | None:
    """Validate and decode a private text payload and message identifier."""
    if not payload or payload[0] != 1:
        return None
    fields = {}
    offset = 1
    while offset + 2 <= len(payload):
        tag, length = payload[offset:offset + 2]
        offset += 2
        if tag not in (0, 1) or tag in fields or offset + length > len(payload):
            raise ValueError('Invalid private text fields')
        fields[tag] = payload[offset:offset + length].decode('utf-8')
        offset += length
    if offset != len(payload) or not fields.get(0) or not fields.get(1):
        raise ValueError('Incomplete private text')
    return fields[0], fields[1]
