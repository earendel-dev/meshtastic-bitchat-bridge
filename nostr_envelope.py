"""Bitchat's proprietary private envelope (1059/13/14), not NIP-44.

Schnorr signatures use nostr-sdk; secp256k1 ECDH uses OpenSSL through
cryptography; XChaCha20-Poly1305 uses libsodium. No custom curve arithmetic.
Official receivers accept either shared-point parity. OpenSSL exposes the
ECDH x coordinate: outbound uses its even-Y representation; inbound tries
both compressed-point prefixes, as official Bitchat does.
"""
import base64
import json
import secrets
import time

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
import nacl.bindings
import nostr_sdk as ns

LIMIT = 64 * 1024


def _key(secret, public, parity):
    """Derive the deployed Bitchat envelope key from the shared curve point."""
    private = ec.derive_private_key(int(secret.to_hex(), 16), ec.SECP256K1())
    remote = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256K1(), b'\x02' + bytes.fromhex(public.to_hex()))
    shared_x = private.exchange(ec.ECDH(), remote)
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b'', info=b'nip44-v2').derive(bytes([parity]) + shared_x)


def encrypt(text, secret, public):
    """Encrypt an envelope payload with XChaCha20-Poly1305 and a random nonce."""
    nonce = secrets.token_bytes(24)
    ciphertext = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(
        text.encode('utf-8'), b'', nonce, _key(secret, public, 2))
    return 'v2:' + base64.urlsafe_b64encode(nonce + ciphertext).decode().rstrip('=')


def decrypt(value, secret, public):
    """Authenticate and decrypt a deployed private-envelope payload."""
    if len(value) > LIMIT or not value.startswith('v2:'):
        raise ValueError('Invalid Bitchat envelope')
    encoded = value[3:]
    data = base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True)
    if len(data) <= 40:
        raise ValueError('Invalid Bitchat envelope length')
    for parity in (2, 3):
        try:
            return nacl.bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(
                data[24:], b'', data[:24], _key(secret, public, parity)).decode('utf-8')
        except (ValueError, nacl.exceptions.CryptoError):
            continue
    raise ValueError('Envelope authentication failed')


def wrap(content, sender, recipient):
    """Sign the private event and create its encrypted gift-wrap layers."""
    if len(content.encode('utf-8')) > 16000:
        raise ValueError('Envelope content too large')
    rumor = ns.EventBuilder(ns.Kind(14), content).finalize_unsigned(sender.public_key()).ensure_id()
    encrypted = encrypt(rumor.as_json(), sender.secret_key(), recipient)
    when = lambda: ns.Timestamp.from_secs(int(time.time()) + secrets.randbelow(1801) - 900)
    seal = ns.EventBuilder(ns.Kind(13), encrypted).custom_created_at(when()).finalize(sender)
    ephemeral = ns.Keys.generate()
    ciphertext = encrypt(seal.as_json(), ephemeral.secret_key(), recipient)
    return ns.EventBuilder(ns.Kind(1059), ciphertext).tags([ns.Tag.public_key(recipient)]).custom_created_at(when()).finalize(ephemeral)


def unwrap(event, me):
    """Authenticate the nested event layers and return the private sender and text."""
    recipient = me.public_key().to_hex()
    if (event.kind().as_u16() != 1059 or len(event.content()) > LIMIT
            or [tag.to_vec() for tag in event.tags()] != [['p', recipient]] or not event.verify()):
        raise ValueError('Invalid outer Bitchat envelope')
    seal = ns.Event.from_json(decrypt(event.content(), me.secret_key(), event.author()))
    if seal.kind().as_u16() != 13 or seal.tags() or not seal.verify():
        raise ValueError('Invalid sender seal')
    rumor = json.loads(decrypt(seal.content(), me.secret_key(), seal.author()))
    if (not isinstance(rumor, dict) or rumor.get('kind') != 14 or rumor.get('sig') is not None
            or rumor.get('pubkey') != seal.author().to_hex()
            or rumor.get('tags', []) not in ([], [['p', recipient]])
            or not isinstance(rumor.get('content'), str)
            or not isinstance(rumor.get('created_at'), int)
            or not -120 <= time.time() - rumor['created_at'] <= 86400):
        raise ValueError('Invalid authenticated message')
    return seal.author().to_hex(), rumor['content'], rumor['created_at']
