"""Validated client-side Tor options; arbitrary torrc directives are not accepted."""
from dataclasses import asdict, dataclass
import re


@dataclass(frozen=True)
class TorOptions:
    """Connection preferences for the application-owned Tor process."""
    transport: str = 'auto'
    bridges: tuple = ()
    exit_country: str = ''
    auto_update: bool = True

    @classmethod
    def from_config(cls, values):
        """Validate transport, bridge lines and an optional ISO country code."""
        values = values if isinstance(values, dict) else {}
        transport = values.get('transport', 'auto')
        if transport not in ('auto', 'direct', 'obfs4', 'snowflake', 'webtunnel'):
            raise ValueError('Unsupported Tor transport')
        country = values.get('exit_country', '')
        if not isinstance(country, str):
            raise ValueError('Invalid exit country')
        country = country.strip().lower()
        if country and not re.fullmatch('[a-z]{2}', country):
            raise ValueError('Use a two-letter exit country code')
        bridges = values.get('bridges', ())
        if not isinstance(bridges, (list, tuple)) or len(bridges) > 8:
            raise ValueError('At most eight Tor bridge lines are allowed')
        cleaned = []
        for line in bridges:
            if (not isinstance(line, str) or len(line.encode('utf-8')) > 2048
                    or any(ord(char) < 32 or ord(char) == 127 for char in line)):
                raise ValueError('Invalid Tor bridge line')
            line = line.strip()
            if line.startswith('Bridge '):
                line = line[7:]
            if line:
                name = line.split()[0]
                if name not in ('obfs4', 'snowflake', 'webtunnel') or ' ' not in line:
                    raise ValueError('Unsupported Tor bridge transport')
                if transport not in ('auto', name):
                    raise ValueError('Bridge lines do not match the selected transport')
                cleaned.append(line)
        if transport == 'webtunnel' and not cleaned:
            raise ValueError('WebTunnel requires a bridge line')
        return cls(transport, tuple(dict.fromkeys(cleaned)), country, values.get('auto_update', True) is True)

    def values(self):
        """Return JSON-compatible options for the encrypted profile."""
        return asdict(self)
