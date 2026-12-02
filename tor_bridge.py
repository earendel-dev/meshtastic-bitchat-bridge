"""Verified Tor contact descriptors, independent from BLE discovery and geochats."""
import hashlib
import re


def favorite_control(text):
    """Read Android FavoriteControlMessage without treating control text as chat."""
    value = text.strip()
    if value.startswith('[FAVORITED]'):
        favorite = True
    elif value.startswith('[UNFAVORITED]'):
        favorite = False
    else:
        return None
    import nostr_sdk as ns
    try:
        key = ns.PublicKey.parse(value.partition(':')[2].strip()).to_bech32()
    except Exception:
        key = ''
    return favorite, key


def contact_token(peer, contact):
    """Bind a source to the confirmed peer, signing key and Nostr recipient key."""
    import nostr_sdk as ns
    if not isinstance(contact, dict) or not re.fullmatch('[0-9a-f]{16}', str(peer)):
        return ''
    signing = contact.get('signing_pub')
    if not isinstance(signing, bytes) or len(signing) != 32:
        return ''
    try:
        key = ns.PublicKey.parse(contact.get('npub', '')).to_hex()
    except Exception:
        return ''
    return 'tor:' + peer + ':' + hashlib.sha256(signing + key.encode()).hexdigest()[:32]


def contact_rows(contacts):
    """Describe only previously confirmed Internet contacts, never relay discovery."""
    return [dict(row, peer=peer, source=token, connection='tor', verified=True,
                 nickname_known=True, state='offline', target='', address='')
            for peer, row in contacts.items() if (token := contact_token(peer, row))]
