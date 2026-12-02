"""Opt-in bounded public history. Private chats and relay buffers never persist."""
from pathlib import Path
import time

import secure_config

MAX_MESSAGES = 200
MAX_BYTES = 256 * 1024
MAX_AGE = 7 * 24 * 3600


def history_path(config_path):
    """Resolve the encrypted public-history file next to its owning profile."""
    if not config_path:
        return None
    path = Path(config_path)
    return path.with_name(path.stem + '.history')


def clear(config_path):
    """Delete the recognized public-history file for this profile."""
    path = history_path(config_path)
    if path:
        path.unlink(missing_ok=True)


def save(config_path, events, open_text):
    """Persist bounded public history under the active profile protection key."""
    path = history_path(config_path)
    if not path:
        return
    rows, size = [], 0
    for event in reversed(events):
        if event.private or time.time() - event.timestamp > MAX_AGE:
            continue
        text = open_text(event.sealed)
        size += len(text.encode('utf-8')) + len(event.author.encode('utf-8')) + 256
        if size > MAX_BYTES or len(rows) >= MAX_MESSAGES:
            break
        rows.append(dict(message_id=event.message_id, peer=event.peer, author=event.author,
                         text=text, outgoing=event.outgoing, timestamp=event.timestamp, status=event.status))
    secure_config.write(path, {'messages': list(reversed(rows))}, profile=config_path)


def load(config_path, event_type, seal_text):
    """Authenticate saved public history and discard expired or malformed entries."""
    path = history_path(config_path)
    if not path or not path.exists():
        return []
    values, protected = secure_config.read(path, profile=config_path)
    if not protected:
        raise secure_config.ConfigError('Unprotected chat history refused')
    events = []
    for row in values.get('messages', ())[-MAX_MESSAGES:]:
        if (not isinstance(row, dict) or not isinstance(row.get('text'), str)
                or len(row['text'].encode('utf-8')) > 8192
                or not isinstance(row.get('timestamp'), (int, float))
                or not 0 <= time.time() - row['timestamp'] <= MAX_AGE):
            continue
        events.append(event_type(str(row.get('message_id', ''))[:128], str(row.get('peer', ''))[:128],
            str(row.get('author', ''))[:64], seal_text(row['text']), False,
            row.get('outgoing') is True, row['timestamp'], str(row.get('status', ''))[:16]))
    return events
