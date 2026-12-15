"""Search for a radio and a phone without blocking the window.

Scanning takes seconds (a Wi-Fi sweep, a Bluetooth pass, a probe of every
advertiser that looks like Bitchat), so it runs in its own thread and reports
back through a Qt signal.  The searches themselves are the engine's own
functions, so the window accepts exactly what the console accepts.

What is searched:

* radio — the same four ways as the console menu: Wi-Fi, Bluetooth, USB and
  an address typed by hand;
* chat — after the radio answers: its channels, or a direct chat with one
  node from its node database;
* phone — ``scan_bitchat_peers``, which keeps only devices that answer a
  Bitchat announce.  The confirmation of the chosen phone is a separate
  step (one cached identity dialog), never part of the search.
"""

from __future__ import annotations

from i18n import tr

import contextlib
import threading
import logging
import time
from typing import Callable, List, Optional

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot, QTimer

import bridge
log = logging.getLogger(__name__)


def _read_chats(handler) -> tuple:
    """Channels and nodes of a connected radio, read together."""
    return bridge.list_chat_entries(handler), bridge.list_nodes(handler)


def _same_endpoint(first, second):
    """Compare transport kind, address and effective port without display labels."""
    first, second = first or {}, second or {}
    kind = first.get('kind')
    return (kind == second.get('kind') and str(first.get('target', '')).casefold() == str(second.get('target', '')).casefold()
            and (kind != 'tcp' or int(first.get('port') or 4403) == int(second.get('port') or 4403)))


class Finder(QObject):
    """Runs one search function on a thread and keeps its result.

    The real finder is :class:`DeviceSearch`; the self-test uses a helper
    that returns canned lists, so the window's flow is checked without a
    radio or a phone.

    The signals live here, not in the real class, so that the window can
    wire a fake searcher exactly the way it wires the real one.
    """

    radios = Signal(list, str)           # found radios, networks searched
    radios_partial = Signal(list, str)
    radios_failed = Signal(str, str)     # nothing there / no Bluetooth,
    #                                      networks searched
    phones = Signal(list)                # identified Bitchat phones
    chats = Signal(list, list)           # channels, nodes of a radio
    chats_failed = Signal(str)           # the radio's chat list failed
    failed = Signal(str)                 # any search ended with an error

    # ------------------------------------------------------------- calling
    def find_radios(self, kind: str, name_prefix: str = "") -> None:
        """Start a radio search and deliver candidates through the finder signals."""
        raise NotImplementedError

    def find_phones(self, seconds: float) -> None:
        """Return shared client discovery results or run the bounded fallback search."""
        raise NotImplementedError

    def find_chats(self, transport: Optional[dict]) -> None:
        """Read channels and peers, reusing the active radio interface when applicable."""
        raise NotImplementedError

    def cancel_queued(self, tag: str) -> None:
        """Forget the searches waiting under ``tag`` (a fake has none)."""

    def wait_idle(self, timeout_ms: int = 0) -> bool:
        """Block until every search ended; a fake one is always idle."""
        return True

    def shutdown(self) -> None:
        """Stop whatever is running (a fake one has nothing to stop)."""


class _Job(QObject):
    """One search on one thread; the thread cleans itself up."""

    done = Signal(object)

    def __init__(self, fn: Callable[[], object], parent: Optional[QObject] = None):
        """Initialize Job state and its owned resources."""
        super().__init__(parent)
        self._fn = fn

    @Slot()
    def run(self) -> None:
        """Run the owned Job operation within this lifecycle."""
        log.debug('Device search started')
        try:
            result = self._fn()
        except Exception as exc:  # noqa: BLE001
            log.warning('Device search failed', exc_info=True)
            result = ("error", str(exc))
        log.debug('Device search completed')
        self.done.emit(result)


class DeviceSearch(Finder):
    """The real searches, each on its own thread."""

    def __init__(self, parent: Optional[QObject] = None):
        """Initialize Device Search state and its owned resources."""
        super().__init__(parent)
        self._threads: List[QThread] = []
        self._jobs: List[_Job] = []
        # What waits for the running search (see ``run_queued``).  The lock
        # is held by no one between searches; it is not used to wait.
        self._queue_lock = threading.Lock()
        self._pending: List[tuple] = []
        self._closing = False
        self._callbacks = {}
        self._client_session = None
        self._client_phone_waiting = False
        self._client_phone_timer = QTimer(self)
        self._client_phone_timer.setSingleShot(True)
        self._client_phone_timer.setInterval(45000)
        self._client_phone_timer.timeout.connect(self._client_phone_timeout)

    def attach_client(self, session):
        """Attach client for Device Search."""
        self._client_session = session
        session.phones_changed.connect(self._client_phones, Qt.ConnectionType.QueuedConnection)

    @Slot(int, list)
    def _client_phones(self, generation, phones):
        """Ignore obsolete client generations and deliver current named participants."""
        if self._closing or generation != self._client_session.generation:
            return
        self._client_phone_waiting = False
        self._client_phone_timer.stop()
        self.phones.emit(list(phones))

    @Slot()
    def _client_phone_timeout(self):
        """Complete a pending phone search with a bounded timeout result."""
        if self._client_phone_waiting:
            self._client_phone_waiting = False
            self.failed.emit(tr('Phone search timed out.'))

    # ------------------------------------------------------------- plumbing
    def run_queued(self, fn: Callable[[], object],
                   on_done: Callable[[object], None],
                   on_error: Optional[Callable[[str], None]] = None,
                   queued: bool = False,
                   tag: str = "") -> bool:
        """Run one search on its own thread; ``False`` if one still runs.

        One search at a time: Windows BLE is not reliable from two threads,
        and two results arriving at once would fight over the same list.
        The caller is told at once instead of waiting — a wait here holds
        the window's own thread, which is exactly the freeze a search must
        not cause.

        ``queued`` starts this search after the running one instead
        (refresh reads, which nobody waits for); the thread starts on the
        window's thread, so the next one is never started from a thread of
        this class.
        """
        with self._queue_lock:
            if self._closing:
                return False
            if self.busy:
                if not queued:
                    return False
                if tag:
                    self._pending = [item for item in self._pending if item[3] != tag]
                self._pending.append((fn, on_done, on_error, tag))
                return True
            self._start(fn, on_done, on_error)
        return True

    def _start(self, fn: Callable[[], object],
               on_done: Callable[[object], None],
               on_error: Optional[Callable[[str], None]]) -> None:
        """Start the current state for Device Search."""
        thread = QThread(self)
        job = _Job(fn)
        job.moveToThread(thread)
        self._threads.append(thread)

        self._callbacks[job] = (thread, on_done, on_error)
        job.done.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        thread.finished.connect(job.deleteLater)
        thread.started.connect(job.run)
        thread.start()
        # Python must keep the job alive: the thread itself holds no
        # reference to it, only the signal connection does.
        self._jobs.append(job)

    @Slot(object)
    def _finished(self, result: object) -> None:
        """Deliver results on this QObject's GUI thread, never a Python proxy."""
        job = self.sender()
        thread, on_done, on_error = self._callbacks.pop(job)
        thread.quit()
        thread.wait()
        self._threads.remove(thread)
        self._jobs.remove(job)
        thread.deleteLater()
        if not self._closing:
            try:
                if on_error is not None and isinstance(result, tuple) and \
                        len(result) == 2 and result[0] == 'error':
                    on_error(str(result[1]))
                else:
                    on_done(result)
            finally:
                self._next_queued()

    def _next_queued(self) -> None:
        """Start the search that waited for the one just finished."""
        if not self._queue_lock.acquire(blocking=False):
            return
        try:
            if not self._pending:
                return
            fn, on_done, on_error, _tag = self._pending.pop(0)
            self._start(fn, on_done, on_error)
        finally:
            self._queue_lock.release()

    def wait_idle(self, timeout_ms: int = 30000) -> bool:
        """Block until every search thread ended (used by the self-test)."""
        for thread in list(self._threads):
            if not thread.wait(timeout_ms):
                return False
        return True

    def shutdown(self) -> bool:
        """Keep live workers owned until their bounded I/O calls finish."""
        self._client_phone_timer.stop()
        self._client_phone_waiting = False
        self._closing = True
        self._pending.clear()
        # _finished owns quit/deletion. Quitting here can delete the sender
        # before its queued result reaches the GUI thread.
        return not self._threads

    def resume(self):
        """Complete the Device Search worker step on its owning execution context."""
        if self._threads:
            raise RuntimeError('Search workers have not stopped')
        self._closing = False

    @property
    def busy(self) -> bool:
        """Report the current busy condition for Device Search."""
        return any(thread.isRunning() for thread in self._threads)

    # -------------------------------------------------------------- radios
    def find_radios(self, kind: str, name_prefix: str = "") -> None:
        """``wifi``, ``ble``, ``serial`` — the console's first three items.

        ``name_prefix`` is the radio's own name, when the owner knows it:
        only for the Bluetooth search, where a radio that advertises under a
        name of its own would otherwise be missed.  Every search also
        reports where it looked, so "nothing found" can say which network or
        which port list was checked.
        """
        where = bridge.search_place(kind, name_prefix)
        if kind == "wifi":
            from radio_ownership import active_selections
            mesh = getattr(self._client_session, 'mesh', None)
            active = [row for row in active_selections() if row['kind'] == 'tcp']
            if mesh is not None and mesh.interface is not None and mesh.transport.get('kind') == 'tcp':
                if not any(_same_endpoint(row, mesh.transport) for row in active):
                    active.append(dict(mesh.transport, label=mesh._describe_transport()))
            def fn():
                """Complete the find radios worker step on its owning execution context."""
                def partial(items):
                    """Publish rows while keeping the search completion signal separate."""
                    if not self._closing:
                        self.radios_partial.emit(active + items, where)
                found = bridge.scan_wifi_devices_quiet(exclude_hosts=[item['target'] for item in active], on_found=partial)
                return active + found
            empty = tr('Meshtastic was not found on this network.')
        elif kind == "ble":
            from radio_ownership import active_selections
            active = [row for row in active_selections() if row['kind'] == 'ble']
            partial_rows = {row['target'].casefold(): row for row in active}

            def partial_ble(row):
                """Show each BLE candidate while discovery continues for other radios."""
                partial_rows[row['target'].casefold()] = row
                if not self._closing:
                    self.radios_partial.emit(list(partial_rows.values()), where)

            fn = lambda: active + bridge.scan_ble_devices(  # noqa: E731
                8.0, quiet=True, name_prefix=name_prefix or "meshtastic",
                on_found=partial_ble)
            empty = tr('Meshtastic was not found over Bluetooth.')
        elif kind == "serial":
            # Match Meshtastic chat: include an already owned COM connection
            # instead of relying only on the operating system's port list.
            from gui.radio_adapter import discover
            fn = lambda: discover('serial')  # noqa: E731
            empty = tr('No Meshtastic device on the COM ports.')
        else:
            self.radios_failed.emit(tr('unknown search method: {kind}',
                                        kind=kind,
                                    ), "")
            return

        def done(found: object) -> None:
            """Complete the find radios worker step on its owning execution context."""
            items = list(found or [])
            if items:
                self.radios.emit(items, where)
            else:
                self.radios_failed.emit(empty, where)

        if not self.run_queued(fn, done,
                               lambda text: self.radios_failed.emit(
                                   tr('The search failed: {text}',
                                       text=text,
                                   ), where)):
            self.radios_failed.emit(tr('Another search is running — wait for'
                                       ' it to finish.'), where)

    def probe(self, transport: dict) -> None:
        """Check a typed address before the window offers it."""
        def fn() -> object:
            """Complete the probe worker step on its owning execution context."""
            kind = transport.get("kind")
            if kind == "tcp":
                from meshtastic.tcp_interface import TCPInterface
                iface = TCPInterface(transport["target"], connectNow=True,
                                     timeout=8)
                iface.close()
            elif kind == "serial":
                from meshtastic.serial_interface import SerialInterface
                iface = SerialInterface(transport["target"], connectNow=True,
                                        timeout=8)
                iface.close()
            else:
                from meshtastic.ble_interface import BLEInterface
                iface = BLEInterface(transport["target"], timeout=15)
                iface.close()
            return [dict(transport)]

        if not self.run_queued(fn, lambda found: self.radios.emit(list(found),
                                                                 ""),
                               lambda text: self.radios_failed.emit(
                                   tr('The device did not answer: {text}',
                                       text=text,
                                   ), "")):
            self.radios_failed.emit(tr('Another search is running — wait for'
                                       ' it to finish.'), "")

    # -------------------------------------------------------------- phones
    def find_phones(self, seconds: float) -> None:
        """Return shared client discovery results or run the bounded fallback search."""
        if self._client_session is not None:
            self._client_session.start_client()
            state = self._client_session._last_client_state
            self._client_phones(self._client_session.generation,
                                list(state.neighbors or state.peers) if state else [])
            return
        if not self.run_queued(
                lambda: bridge.scan_bitchat_peers(seconds, raise_on_error=True),
                lambda found: self.phones.emit(list(found or [])),
                lambda text: self.failed.emit(tr('Phone search: {text}',
                                                  text=text,
                                              ))):
            self.failed.emit(tr('A phone search is already running — wait for'
                                ' it to finish.'))

    def cancel_queued(self, tag: str) -> None:
        """Forget the searches still waiting, by their tag (refreshes only)."""
        self._pending = [item for item in self._pending if item[3] != tag]

    # The old private name stays for callers that still use it; it never
    # waits on the window's thread any more.
    _run = run_queued

    # -------------------------------------------------------------- chains
    def find_chats(self, transport: Optional[dict],
                   refresh: bool = False) -> None:
        """Connect once to the radio and read its channels and node list.

        Same question as the console asks after a radio is chosen.  The
        connection is opened directly here, so it fails fast when the radio
        is unreachable instead of retrying in the background the way the
        bridge itself does.

        ``refresh`` marks the read nobody pressed for (the open list asks
        again by itself): it waits for the running search instead of
        breaking it, and ``cancel_queued`` drops it when the list closes.
        """
        def fn() -> object:
            """Complete the find chats worker step on its owning execution context."""
            mesh = getattr(self._client_session, 'mesh', None)
            if mesh is not None and _same_endpoint(mesh.transport, transport):
                # Reading the SDK cache must not open a second PhoneAPI
                # socket and evict the bridge's working connection.
                if mesh.interface is None:
                    raise RuntimeError(tr('the radio did not answer'))
                return _read_chats(mesh)
            import asyncio
            loop = asyncio.new_event_loop()
            handler = bridge.MeshtasticHandler(loop, transport)
            try:
                if not handler._try_connect():
                    raise RuntimeError(tr('the radio did not answer'))
                entries, nodes = _read_chats(handler)
                # A second try costs little when the radio's answer is thin.
                if len(entries) <= 1 or not nodes:
                    time.sleep(1.5)
                    again_entries, again_nodes = _read_chats(handler)
                    if len(again_entries) > len(entries) or not nodes:
                        entries, nodes = again_entries, again_nodes
                return entries, nodes
            finally:
                with contextlib.suppress(Exception):
                    handler.stop()
                loop.close()

        if not self.run_queued(fn, lambda result: self.chats.emit(*result),
                               lambda text: self.chats_failed.emit(
                                   tr('Chat list: {text}',
                                       text=text,
                                   )),
                               queued=refresh,
                               tag="refresh" if refresh else "chats"):
            self.chats_failed.emit(tr('Chat list: another search is running — '
                                      'wait for it to finish.',
                                   ))
