"""Bitchat public location channels. This module has no bridge/radio access."""
import csv
import hashlib
import hmac
import io
import math
from pathlib import Path
import re

from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
import nostr_sdk as ns

GEOHASH = '0123456789bcdefghjkmnpqrstuvwxyz'


def valid_cell(value):
    """Validate and normalize the manually entered geohash."""
    value = value.strip().lower().lstrip('#')
    if not re.fullmatch('[0123456789bcdefghjkmnpqrstuvwxyz]{1,12}', value):
        raise ValueError('Invalid geohash')
    return value


def center(value):
    """Decode the geographic center of a validated geohash cell."""
    lat, lon = [-90., 90.], [-180., 180.]
    even = True
    for char in valid_cell(value):
        bits = GEOHASH.index(char)
        for shift in range(4, -1, -1):
            interval = lon if even else lat
            midpoint = sum(interval) / 2
            interval[0 if bits & (1 << shift) else 1] = midpoint
            even = not even
    return sum(lat) / 2, sum(lon) / 2


def keys_for(identity, cell=None):
    """Derive the Nostr identity for the client or a separate location cell."""
    label = b'MeshBridge/location/v1' if cell else b'MeshBridge/nostr/v1'
    seed = HKDF(algorithm=hashes.SHA256(), length=32, salt=label, info=b'identity').derive(identity.noise_private)
    for index in range(256):
        candidate = hmac.new(seed, (valid_cell(cell).encode() if cell else b'') + bytes([index]), hashlib.sha256).digest()
        try:
            return ns.Keys(ns.SecretKey.from_bytes(candidate))
        except Exception:
            continue
    raise ValueError('Could not derive Nostr identity')


def nearest_relays(cell):
    """Select nearby relay endpoints from the bundled directory."""
    lat, lon = center(cell)
    path = Path(__file__).resolve().parent / 'data' / 'online_relays_gps.csv'
    rows = csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig')))
    options = []
    for row in rows:
        a, b = math.radians(float(row['Latitude'])), math.radians(float(row['Longitude']))
        x, y = math.radians(lat), math.radians(lon)
        distance = math.sin((a - x) / 2) ** 2 + math.cos(a) * math.cos(x) * math.sin((b - y) / 2) ** 2
        options.append((distance, 'wss://' + row['Relay URL']))
    return [url for _, url in sorted(options)[:5]]


def build_message(identity, cell, nickname, text):
    """Create a signed location event with the required tags and proof of work."""
    cell = valid_cell(cell)
    if not text.strip() or len(text.encode('utf-8')) > 4096:
        raise ValueError('Invalid location message size')
    keys = keys_for(identity, cell)
    unsigned = ns.EventBuilder(ns.Kind(20000), text).tags([
        ns.Tag.custom('g', [cell]), ns.Tag.custom('n', [nickname]),
        ns.Tag.custom('t', ['teleport'])]).finalize_unsigned(keys.public_key())
    return unsigned.mine(ns.SingleThreadPow(), 8).sign(keys)
