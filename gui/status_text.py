"""Short status vocabulary shared by the desktop views."""
from i18n import tr

KEYS = {
    'ready': 'Ready', 'not_ready': 'Not ready', 'running': 'Running',
    'stopped': 'Stopped', 'connecting': 'Connecting…', 'stopping': 'Stopping…',
    'searching': 'Searching…', 'online': 'Online', 'offline': 'No link',
    'detected': 'Detected', 'radio': 'No radio selected',
    'conversation': 'No conversation selected', 'phone': 'No phone selected',
    'unconfirmed': 'Not confirmed', 'no_response': 'No response',
}


def status_text(state):
    """Return the localized concise text for an application state."""
    return tr(KEYS[state])
