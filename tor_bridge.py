"""Verified Tor contact descriptors, independent from BLE discovery and geochats."""
from collections import Counter
import hashlib
import re

FAVORITE_FIELDS = ('peer_favorite', 'favorite_control_at', 'favorite_control_id')


def private_contact_key(contact):
    """Read a stored Nostr public key in canonical hexadecimal form."""
    import nostr_sdk as ns
    if not isinstance(contact, dict) or not isinstance(contact.get('npub'), str):
        return ''
    try:
        return ns.PublicKey.parse(contact['npub']).to_hex()
    except (ns.NostrSdkError, ValueError):
        return ''


def contact_key_is_unique(contacts, peer, key):
    """Allow a Nostr key to identify exactly one Bitchat conversation."""
    return bool(key and all(other == peer or private_contact_key(contact) != key
                            for other, contact in contacts.items()))


def unique_contact_key(contacts, peer):
    """Read a canonical key only while its stored association is unambiguous."""
    key = private_contact_key(contacts.get(peer))
    return key if contact_key_is_unique(contacts, peer, key) else ''


def favorite_control(text):
    """Read Android FavoriteControlMessage without treating control text as chat."""
    value = text.strip()
    marker, _, key = value.partition(':')
    if marker == '[FAVORITED]':
        return True, private_contact_key({'npub': key.strip()})
    if marker == '[UNFAVORITED]':
        return False, ''
    if not value.startswith(('[FAVORITED]', '[UNFAVORITED]')):
        return None
    return None, ''


def favorite_order(contact):
    """Rank an authenticated control by time, preferring revocation at a tie."""
    stamp = contact.get('favorite_control_at')
    return (stamp if type(stamp) is int and stamp > 0 else 0, contact.get('peer_favorite') is False)


def inherit_favorite_state(contacts, protected):
    """Retain newer controls when an unrelated profile save used an earlier snapshot."""
    if not isinstance(contacts, dict) or not isinstance(protected, dict):
        return
    for peer, contact in contacts.items():
        previous = protected.get(peer)
        token = contact_token(peer, contact)
        if token and contact_token(peer, previous) == token and favorite_order(previous) > favorite_order(contact):
            contact.update({field: previous[field] for field in FAVORITE_FIELDS if field in previous})


def save_favorite_state(path, peer, contact):
    """Persist a permission only while the exact verified contact still owns that key."""
    import secure_config

    def change(values):
        contacts = values.get('internet_contacts')
        if not isinstance(contacts, dict) or not unique_contact_key(contacts, peer):
            return None
        previous = contacts.get(peer)
        token = contact_token(peer, contact)
        if not token or contact_token(peer, previous) != token or favorite_order(previous) > favorite_order(contact):
            return None
        previous.update({field: contact[field] for field in FAVORITE_FIELDS})
        return values

    return secure_config.update(path, change)


def contact_token(peer, contact):
    """Bind a source to the confirmed peer, signing key and Nostr recipient key."""
    if not isinstance(contact, dict) or not re.fullmatch('[0-9a-f]{16}', str(peer)):
        return ''
    signing = contact.get('signing_pub')
    if not isinstance(signing, bytes) or len(signing) != 32:
        return ''
    key = private_contact_key(contact)
    if not key:
        return ''
    return 'tor:' + peer + ':' + hashlib.sha256(signing + key.encode()).hexdigest()[:32]


def contact_rows(contacts):
    """Describe only previously confirmed Internet contacts, never relay discovery."""
    keys = {peer: private_contact_key(row) for peer, row in contacts.items()}
    counts = Counter(keys.values())
    return [dict(row, peer=peer, source=token, connection='tor', verified=True,
                 nickname_known=True, state='offline', target='', address='')
            for peer, row in contacts.items()
            if keys[peer] and counts[keys[peer]] == 1 and (token := contact_token(peer, row))]
