"""Explicit opt-in relay settings, with strict URLs and fail-closed Tor."""
from dataclasses import asdict, dataclass, field
from tor_settings import TorOptions
import ipaddress
from urllib.parse import urlsplit, urlunsplit

BUILTIN_RELAYS = ('wss://relay.damus.io', 'wss://nos.lol',
                  'wss://relay.primal.net', 'wss://offchain.pub')


def normalize_relay(raw, tor=False):
    """Validate a secure relay URL and normalize its canonical spelling."""
    if not isinstance(raw, str) or len(raw) > 2048 or any(ord(c) <= 32 for c in raw.strip()):
        raise ValueError('Invalid relay address')
    parts = urlsplit(raw.strip() if '://' in raw else 'wss://' + raw.strip())
    scheme = {'https': 'wss', 'http': 'ws'}.get(parts.scheme, parts.scheme)
    if (scheme not in ('wss', 'ws') or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.fragment):
        raise ValueError('Invalid relay address')
    host = parts.hostname.encode('idna').decode('ascii').lower()
    if host.endswith('.onion') and not tor:
        raise ValueError('Onion relays require Tor')
    # Cleartext WebSockets are useful only for loopback test/local relays.
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == 'localhost'
    if scheme == 'ws' and not loopback and not (tor and host.endswith('.onion')):
        raise ValueError('Use a secure wss relay address')
    port = parts.port
    authority = '[' + host + ']' if ':' in host else host
    if port and port != (443 if scheme == 'wss' else 80):
        authority += ':' + str(port)
    return urlunsplit((scheme, authority, '' if parts.path == '/' else parts.path, parts.query, ''))


def parse_proxy(value):
    # Only numeric loopback endpoints; the relay hostname is resolved by Tor.
    """Validate a numeric loopback SOCKS endpoint without resolving hostnames."""
    if not isinstance(value, str) or len(value) > 128:
        raise ValueError('Invalid local SOCKS5 endpoint')
    parts = urlsplit('socks5://' + value.strip())
    if (parts.username or parts.password or parts.path or parts.query or parts.fragment
            or not parts.hostname or not parts.port or not 1 <= parts.port <= 65535
            or not ipaddress.ip_address(parts.hostname).is_loopback):
        raise ValueError('Use a local SOCKS5 proxy such as 127.0.0.1:9150')
    return parts.netloc


@dataclass(frozen=True)
class InternetSettings:
    enabled: bool = False
    tor: bool = False
    proxy: str = '127.0.0.1:9150'
    custom_relays: tuple = ()
    embedded_tor: bool = True
    tor_options: TorOptions = field(default_factory=TorOptions)

    @classmethod
    def from_config(cls, values):
        """Validate stored preferences and supply compatible defaults."""
        if not isinstance(values, dict):
            values = {}
        tor = values.get('tor') is True
        proxy = parse_proxy(values.get('proxy', '127.0.0.1:9150'))
        custom = values.get('custom_relays', ())
        if not isinstance(custom, (list, tuple)) or len(custom) > 8:
            raise ValueError('At most eight custom relays are allowed')
        relays = tuple(dict.fromkeys(normalize_relay(raw, tor) for raw in custom))
        relays = tuple(url for url in relays if url not in BUILTIN_RELAYS)
        # Existing active external-proxy profiles retain their provider.
        embedded = values.get('embedded_tor', not tor) is True
        options = TorOptions.from_config(values.get('tor_options'))
        return cls(values.get('enabled') is True, tor, proxy, relays, embedded, options)

    def values(self):
        """Return JSON-compatible preferences for the protected profile."""
        return asdict(self)
