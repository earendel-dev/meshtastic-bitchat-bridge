"""Fail-closed prerequisites for the explicit one-to-one Meshtastic route."""
import base64
import re


def public_key(interface, node_number: int) -> bytes | None:
    """Validate the selected radio peer public key before private forwarding."""
    metadata = getattr(interface, 'metadata', None)
    firmware = getattr(metadata, 'firmware_version', '')
    if not isinstance(firmware, str):
        return None
    match = re.match(r'^(\d+)\.(\d+)', firmware)
    if not match or tuple(map(int, match.groups())) < (2, 5):
        return None
    node = None
    numbered = getattr(interface, 'nodesByNum', None)
    if isinstance(numbered, dict):
        node = numbered.get(node_number)
    if node is None:
        nodes = getattr(interface, 'nodes', None)
        if isinstance(nodes, dict):
            node = next((item for item in nodes.values() if item.get('num') == node_number), None)
    if not isinstance(node, dict):
        return None
    value = (node.get('user') or {}).get('publicKey')
    try:
        key = base64.b64decode(value, validate=True) if isinstance(value, str) else bytes(value)
    except (TypeError, ValueError):
        return None
    return key if len(key) == 32 and any(key) else None
