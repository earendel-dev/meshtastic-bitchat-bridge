"""Bounded anonymous diagnostics. Raw log messages and values are never retained."""
from collections import deque
from datetime import datetime, timezone
import hashlib
import hmac
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from diagnostic_catalog import TEMPLATES
from journal_export import record


EVENT_TYPES = frozenset((
    'application.start', 'application.stop', 'bridge.devices.updated', 'bridge.settings.updated',
    'bridge.start.blocked', 'bridge.start.request', 'bridge.stop.request', 'bridge.readiness',
    'delivery.failed', 'engine.log.event', 'link.client.failed', 'link.radio.connected',
    'link.radio.disconnected', 'link.phone.connected', 'link.phone.disconnected',
    'relay.blocklist.updated', 'updates_checked', 'updates_available', 'updates_check_failed',
    'updates_verified', 'updates_verification_failed',
))
LOG_TYPES = {name: name + '.log' for name in (
    'bridge', 'gui.core.desktop', 'gui.core.search', 'gui.radio_chat', 'private_route',
    'public_bridge', 'tor_updates', 'tor_signature', 'tor_runtime', 'phone_discovery',
    'connection_health', 'internet_client', 'gui.window')}
PUBLIC_TYPES = frozenset('public_bridge.' + name for name in (
    'started', 'message_too_large', 'gateway_origin', 'queue_full', 'route_changed',
    'radio_handoff', 'radio_uncertain', 'chat_handoff'))
SAFE_TYPES = EVENT_TYPES | set(LOG_TYPES.values()) | PUBLIC_TYPES


class AnonymousJournal(logging.Handler):
    def __init__(self, max_events=5000, max_bytes=2 * 1024 * 1024):
        """Initialize Anonymous Journal state and its owned resources."""
        super().__init__(logging.DEBUG)
        self.max_events, self.max_bytes = max_events, max_bytes
        self._lines = deque()
        self._size = self.sequence = self.dropped = 0
        self._secret = os.urandom(32)
        self._started = time.monotonic()
        self._lock = threading.RLock()

    def _value(self, value):
        """Anonymize a dynamic diagnostic argument without retaining its raw value."""
        if isinstance(value, BaseException):
            codes = ' '.join(f'{key}={getattr(value, key)}' for key in ('errno', 'winerror')
                if isinstance(getattr(value, key, None), int))
            return '<' + type(value).__name__ + (' ' + codes if codes else '') + '>'
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and abs(value) < 10000:
            return value
        if isinstance(value, (tuple, list, dict, set)):
            return f'<{type(value).__name__}:{len(value)}>'
        # Never call arbitrary __str__/__repr__ on device or exception objects.
        if isinstance(value, (str, bytes, int, float)):
            data = value.encode('utf8', 'replace') if isinstance(value, str) else value if isinstance(value, bytes) else str(value).encode()
            token = hmac.new(self._secret, data[:4096] + str(len(data)).encode(), hashlib.sha256).hexdigest()[:10]
            return f'<value:{token}>'
        return '<' + type(value).__name__ + '>'

    @staticmethod
    def _literal_template(record):
        """Resolve a static diagnostic template without formatting private arguments."""
        return isinstance(record.msg, str) and (Path(record.pathname).name, record.lineno, record.msg) in TEMPLATES

    def emit(self, record):
        """Emit the current state for anonymous diagnostics."""
        try:
            message = 'event'
            if self._literal_template(record):
                message = record.msg
                args = record.args
                safe_args = {key: self._value(value) for key, value in args.items()
                    if isinstance(key, str) and re.fullmatch('[a-z_]{1,32}', key)
                    and '%(' + key + ')' in message} if isinstance(args, dict) else tuple(self._value(value) for value in args)
                if args:
                    try:
                        message = message % safe_args
                    except (TypeError, ValueError):
                        message += ' | ' + repr(safe_args)
            # Remove literal endpoint/path examples as well as accidental raw IDs.
            message = re.sub(r'(?i)\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b|\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-f]{16,}\b', '<identifier>', message)
            message = re.sub(r'[A-Za-z]:[\\/][^\s]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '<location>', message)
            message = message.replace('\r', ' ').replace('\n', ' ')[:1000]
            source = record.name if re.fullmatch(r'[A-Za-z0-9_.-]{1,90}', record.name) else 'other'
            detail = f'{source}.{record.funcName}:{record.lineno} {message}'
            if record.exc_info and record.exc_info[0]:
                detail += ' exception=' + record.exc_info[0].__name__
            event_type = LOG_TYPES.get(source, 'logging.event')
            self.note(record.levelname, detail, event_type=event_type,
                      source_line=record.lineno if self._literal_template(record) else None)
        except Exception:
            # Diagnostics must never interrupt the worker or recursively log itself.
            self.note('ERROR', 'diagnostic formatting failed')

    def note(self, level, detail, *, event_type=None, source_line=None):
        """Note the current state for anonymous diagnostics."""
        now = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        line = f'{now} +{time.monotonic() - self._started:.3f}s {level} {detail}'
        size = len(line.encode('utf8')) + 1
        entry_type = event_type or detail.partition(' ')[0]
        if entry_type not in SAFE_TYPES:
            entry_type = 'logging.event' if event_type else 'system.event'
        fields = {'source_line': source_line} if type(source_line) is int and 0 < source_line < 100000 else {}
        entry = record(now, entry_type, 'WARNING' if level == 'WARN' else level, **fields)
        with self._lock:
            self.sequence += 1
            self._lines.append((entry, line, size))
            self._size += size
            while len(self._lines) > self.max_events or self._size > self.max_bytes:
                _, _, removed = self._lines.popleft()
                self._size -= removed
                self.dropped += 1

    @staticmethod
    def header(retained, dropped):
        return f'meshtastic-bitchat-bridge diagnostics | retained={retained} | overwritten={dropped}'

    def snapshot(self):
        """Return a bounded anonymous copy of the current diagnostic journal."""
        with self._lock:
            header = self.header(len(self._lines), self.dropped)
            return self.sequence, header + '\n' + '\n'.join(line for _, line, _ in self._lines) + '\n'

    def journal_snapshot(self):
        with self._lock:
            return self.sequence, tuple((entry, line) for entry, line, _ in self._lines), self.dropped

    def export(self, path):
        """Export the current state for anonymous diagnostics."""
        Path(path).write_text(self.snapshot()[1], encoding='utf-8')


JOURNAL = AnonymousJournal()
_installed = False
_gui_seen = 0.0
_gui_watchdog_enabled = False
_stop = threading.Event()
_crash_directory = None
_disk_enabled = False
_disk_lock = threading.RLock()


def set_disk_enabled(enabled):
    """Enable diagnostic persistence only when session storage policy allows it."""
    global _disk_enabled
    with _disk_lock:
        _disk_enabled = bool(enabled)


def clear_memory():
    """Clear retained diagnostic entries and transient anonymization state."""
    with JOURNAL._lock:
        JOURNAL._lines.clear()
        JOURNAL._size = 0
        JOURNAL.dropped = 0
        JOURNAL.sequence += 1


def gui_pulse():
    """Record the latest Qt event-loop heartbeat for stall detection."""
    global _gui_seen
    _gui_seen = time.monotonic()


def enable_gui_watchdog():
    """Enable bounded GUI-stall monitoring after startup is complete."""
    global _gui_watchdog_enabled
    _gui_watchdog_enabled = True
    gui_pulse()


def save_error():
    """Save a bounded anonymous error snapshot when disk output is permitted."""
    with _disk_lock:
        if _disk_enabled and _crash_directory is not None:
            try:
                _crash_directory.mkdir(parents=True, exist_ok=True)
                JOURNAL.export(_crash_directory / 'last-error.txt')
            except OSError:
                JOURNAL.note('ERROR', 'diagnostic export failed')


def report_exception(kind, error, traceback):
    """Record an unexpected exception without exposing dynamic private values."""
    frames = []
    cursor = traceback
    while cursor:
        code = cursor.tb_frame.f_code
        frames.append(f'{Path(code.co_filename).name}:{cursor.tb_lineno}:{code.co_name}')
        cursor = cursor.tb_next
    JOURNAL.note('ERROR', 'unhandled ' + kind.__name__ + ' ' + ' > '.join(frames))
    save_error()


def qt_message(kind, context, message):
    # Native Qt messages can embed window titles, paths and device names.
    """Route Qt diagnostics through the anonymous application journal."""
    JOURNAL.note('WARNING', 'qt.' + kind.name)
    if kind.name == 'QtFatalMsg':
        save_error()


def _watchdog():
    """Detect a missing GUI pulse without periodically persisting the journal."""
    reported = False
    while not _stop.wait(2):
        stalled = _gui_watchdog_enabled and _gui_seen and time.monotonic() - _gui_seen > 20
        if stalled and not reported:
            JOURNAL.note('ERROR', 'GUI unresponsive for over 20 seconds')
            save_error()
        if reported and not stalled:
            JOURNAL.note('INFO', 'GUI responsive again')
        reported = bool(stalled)


def install():
    """Install the current state for anonymous diagnostics."""
    global _installed, _crash_directory
    if _installed:
        return
    _installed = True
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(JOURNAL)
    sys.excepthook = report_exception
    threading.excepthook = lambda args: report_exception(args.exc_type, args.exc_value, args.exc_traceback)
    directory = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent / 'var'
    _crash_directory = directory / 'diagnostics'
    JOURNAL.note('INFO', 'application.start')
    threading.Thread(target=_watchdog, name='diagnostic-watchdog', daemon=True).start()


def stop():
    """Stop owned anonymous diagnostics work and release its resources."""
    _stop.set()
    JOURNAL.note('INFO', 'application.stop')
