"""Default Bitchat nicknames are labels, independent of cryptographic IDs."""
import re
import secrets

import safe_text


def random_nickname(previous=''):
    """Use four decimal digits and never reuse the immediately wiped name."""
    match = re.fullmatch(r'(?:bridge|MeshBridge)([0-9]{4})', previous)
    number = ((int(match[1]) + 1 + secrets.randbelow(9999)) % 10000
              if match else secrets.randbelow(10000))
    return f'bridge{number:04d}'


def resolve_nickname(value):
    """Resolve nickname for generated client nicknames."""
    name = safe_text.plain(value, limit=32)
    legacy = re.fullmatch(r'MeshBridge([0-9]{4})', name)
    if legacy:
        return 'bridge' + legacy[1]
    return random_nickname() if name in ('', 'bridge', 'Bridge', 'MeshBridge') else name
