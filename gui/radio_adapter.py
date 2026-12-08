"""Reuse verified radio discovery while excluding every active PhoneAPI endpoint."""
import bridge
from radio_ownership import active_selections, merge_selections


def discover(kind, on_found=None):
    """Return explicit chat choices without probing a bridge or chat-owned connection."""
    active = active_selections()
    if kind == 'wifi':
        rows = [row for row in active if row['kind'] == 'tcp']
        found = bridge.scan_wifi_devices_quiet(exclude_hosts=[row['target'] for row in rows])
    elif kind == 'ble':
        rows = [row for row in active if row['kind'] == 'ble']
        found = bridge.scan_ble_devices(8, quiet=True, on_found=on_found)
    elif kind == 'serial':
        rows = [row for row in active if row['kind'] == 'serial']
        found = bridge.scan_serial_devices(quiet=True)
    else:
        raise ValueError('Unsupported search')
    return merge_selections(rows, found)
