"""Bitchat v1 signed QR and live Noise challenge verification.

Wire references: official VerificationService and Witchat protocol/verify.rs.
The QR alone never proves possession of the currently connected Noise key.
"""
from __future__ import annotations

import base64
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import secrets
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

from nacl.signing import VerifyKey

MAX_AGE = 300


def _field(value):
    """Decode a bounded field from the signed verification-link payload."""
    value = value.encode('utf-8') if isinstance(value, str) else value
    if len(value) > 255:
        raise ValueError('Verification field exceeds protocol size')
    return bytes([len(value)]) + value


def canonical(values):
    """Encode identity-verification fields in their signed canonical order."""
    return b''.join(_field(value) for value in ('bitchat-verify-v1', '1', values['noise'].lower(),
        values['sign'].lower(), values.get('npub', ''), values['nick'], values['ts'], values['nonce']))


def make_url(identity, nickname, npub='', now=None):
    """Create a short-lived signed identity-verification link."""
    values = dict(v='1', noise=identity.noise_public.hex(),
                  sign=bytes(identity.signing_key.verify_key).hex(), nick=nickname,
                  ts=str(int(time.time() if now is None else now)),
                  nonce=base64.urlsafe_b64encode(secrets.token_bytes(16)).decode().rstrip('='))
    if npub:
        values['npub'] = npub
    values['sig'] = identity.signing_key.sign(canonical(values)).signature.hex()
    return 'bitchat://verify?' + urlencode(values)


def parse_url(url, now=None):
    """Parse url for live contact verification."""
    if not isinstance(url, str) or len(url.encode('utf-8')) > 4096:
        raise ValueError('Invalid verification link')
    parts = urlsplit(url.strip())
    if parts.scheme != 'bitchat' or parts.netloc != 'verify' or parts.path not in ('', '/') or parts.fragment:
        raise ValueError('Invalid verification link')
    pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True, max_num_fields=9)
    values = dict(pairs)
    if len(pairs) != len(values) or set(values) not in (
            {'v', 'noise', 'sign', 'nick', 'ts', 'nonce', 'sig'},
            {'v', 'noise', 'sign', 'nick', 'ts', 'nonce', 'sig', 'npub'}):
        raise ValueError('Invalid verification fields')
    if values['v'] != '1' or abs(int(time.time() if now is None else now) - int(values['ts'])) > MAX_AGE:
        raise ValueError('Verification code has expired')
    for name, length in [('noise', 32), ('sign', 32), ('sig', 64)]:
        if len(bytes.fromhex(values[name])) != length:
            raise ValueError('Invalid verification key or signature')
    nonce = values['nonce']
    if len(nonce) != 22 or len(base64.b64decode(nonce + '==', altchars=b'-_', validate=True)) != 16:
        raise ValueError('Invalid verification nonce')
    VerifyKey(bytes.fromhex(values['sign'])).verify(canonical(values), bytes.fromhex(values['sig']))
    values['peer'] = hashlib.sha256(bytes.fromhex(values['noise'])).digest()[:8].hex()
    return values


def tlv(*fields):
    """Encode one bounded verification type-length-value field."""
    return b''.join(bytes([index]) + _field(value) for index, value in enumerate(fields, 1))


def read_tlv(body, count):
    """Read tlv for live contact verification."""
    values, offset = [], 0
    for tag in range(1, count + 1):
        if offset + 2 > len(body) or body[offset] != tag:
            raise ValueError('Invalid verification packet')
        length = body[offset + 1]
        offset += 2
        values.append(body[offset:offset + length])
        offset += length
    if offset != len(body) or len(values[0]) != 64 or len(values[1]) != 16:
        raise ValueError('Invalid verification packet size')
    return values


def response_message(noise_hex, nonce):
    """Encode the signed response to a live identity challenge."""
    return b'bitchat-verify-resp-v1' + _field(noise_hex) + nonce


@dataclass
class Pending:
    values: dict
    nonce: bytes
    deadline: float
    sent: bool = False
    last_sent: float = 0.0


class VerificationSessions:
    def __init__(self):
        """Initialize Verification Sessions state and its owned resources."""
        self.pending = OrderedDict()
        self.answered = OrderedDict()

    def begin(self, url):
        """Begin the current state for live contact verification."""
        values = parse_url(url)
        peer = values['peer']
        self.pending[peer] = Pending(values, secrets.token_bytes(16), time.monotonic() + MAX_AGE)
        self.pending.move_to_end(peer)
        while len(self.pending) > 64:
            self.pending.popitem(last=False)
        return peer

    def challenge(self, peer):
        """Build the pending live challenge only after its Noise session is authenticated."""
        pending = self.pending.get(peer)
        if not pending or pending.deadline < time.monotonic():
            self.pending.pop(peer, None)
            return None
        if pending.sent and time.monotonic() - pending.last_sent < 5:
            return None
        if pending.sent:
            pending.nonce = secrets.token_bytes(16)
        pending.sent = True
        pending.last_sent = time.monotonic()
        return b'\x10' + tlv(pending.values['noise'], pending.nonce)

    def answer(self, peer, payload, identity):
        """Answer the current state for live contact verification."""
        noise, nonce = read_tlv(payload, 2)
        if noise.decode('ascii') != identity.noise_public.hex() or (peer, nonce) in self.answered:
            return None
        self.answered[peer, nonce] = True
        while len(self.answered) > 256:
            self.answered.popitem(last=False)
        signature = identity.signing_key.sign(response_message(noise, nonce)).signature
        return b'\x11' + tlv(noise, nonce, signature)

    def complete(self, peer, payload):
        """Verify a live challenge response before marking the contact authenticated."""
        noise, nonce, signature = read_tlv(payload, 3)
        pending = self.pending.get(peer)
        if (not pending or not pending.sent or pending.deadline < time.monotonic()
                or nonce != pending.nonce or noise.decode('ascii') != pending.values['noise']):
            return False
        VerifyKey(bytes.fromhex(pending.values['sign'])).verify(response_message(noise, nonce), signature)
        del self.pending[peer]
        return True
