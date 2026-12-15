"""Shared synchronization choices for the desktop and console clients."""
from dataclasses import dataclass


@dataclass(frozen=True)
class SyncPolicy:
    direction: str = 'both'
    mode: str = 'automatic'
    interval_seconds: int = 60

    def __post_init__(self):
        """Validate bridge synchronization policy invariants after construction."""
        if self.direction not in ('bitchat', 'meshtastic', 'both'):
            raise ValueError('Unknown synchronization direction')
        if self.mode not in ('automatic', 'manual', 'once'):
            raise ValueError('Unknown synchronization mode')
        if not 10 <= self.interval_seconds <= 86400:
            raise ValueError('Synchronization interval must be 10–86400 seconds')

    @property
    def to_bitchat(self):
        """Report whether the applied policy permits to bitchat forwarding."""
        return self.direction in ('bitchat', 'both')

    @property
    def to_meshtastic(self):
        """Report whether the applied policy permits to meshtastic forwarding."""
        return self.direction in ('meshtastic', 'both')

    @property
    def automatic_to_bitchat(self):
        """Report whether the applied policy permits automatic to bitchat forwarding."""
        return self.mode == 'automatic' and self.to_bitchat

    @property
    def automatic_to_meshtastic(self):
        """Report whether the applied policy permits automatic to meshtastic forwarding."""
        return self.mode == 'automatic' and self.to_meshtastic


BOTH_DIRECTIONS_WARNING = (
    'Two-way synchronization sends messages between Bitchat and Meshtastic in both directions. '
    'Messages allowed by your source selection may reach participants on either side. Continue?'
)
