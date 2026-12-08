"""Stable Bitchat identities excluded from relay routing, not chat access."""
import re

import safe_text


def mac_address(value):
    """Normalize a native Bluetooth address for known-alias matching."""
    compact = re.sub('[:-]', '', str(value or '')).upper()
    return ':'.join(compact[i:i + 2] for i in range(0, 12, 2)) if re.fullmatch('[0-9A-F]{12}', compact) else ''


class RelayBlocklist:
    def __init__(self, entries=()):
        """Initialize Relay Blocklist state and its owned resources."""
        self._entries = {}
        for entry in entries or ():
            if not isinstance(entry, dict):
                raise ValueError('Invalid relay blocklist entry')
            peer = str(entry.get('peer') or '').lower()
            key = entry.get('signing_pub')
            if not re.fullmatch('[0-9a-f]{16}', peer) or not isinstance(key, bytes) or len(key) != 32:
                raise ValueError('A blocked participant requires a verified ID and signing key')
            addresses = {mac_address(value) for value in (
                entry.get('address'), entry.get('target'), *entry.get('addresses', ()))} - {''}
            self._entries[peer] = dict(peer=peer, signing_pub=key,
                nickname=safe_text.plain(entry.get('nickname'), limit=64), addresses=sorted(addresses))
        self._peers = frozenset(self._entries)
        self._keys = frozenset(entry['signing_pub'] for entry in self._entries.values())
        self._addresses = frozenset(addr for entry in self._entries.values() for addr in entry['addresses'])

    def entries(self):
        """Return normalized identity blocks and known native-address aliases."""
        return [dict(entry, addresses=list(entry['addresses'])) for entry in self._entries.values()]

    def blocked(self, peer, signing_pub=None, addresses=()):
        """Check verified identity and address aliases without relying on nickname."""
        return (str(peer or '').lower() in self._peers
                or (isinstance(signing_pub, bytes) and signing_pub in self._keys)
                or any(mac_address(address) in self._addresses for address in addresses if mac_address(address)))
