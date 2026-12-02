"""Shared worker lifecycle, configuration and GUI event delivery.

Concrete authenticated transport ownership lives in DesktopSession. This base
provides thread control and state snapshots; its retired public forwarding
worker cannot be started. Qt widgets stay on the application thread and
protocol mutations are marshalled onto the private client loop.
"""

from __future__ import annotations

from bridge_diagnostics import startup_failure

import asyncio
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import QObject, Signal

import bridge
from connection_health import SystemAwake

from i18n import tr

# Author names are written by a phone, not by this program.
import safe_text
from . import events as ev

# The default repeat: LoRa → the phone and back every minute, the last 10
# messages.  It lives in the engine configuration and in the window alike
# (gui.pages.session_bridge repeats the same numbers for its own defaults).
DEFAULT_REPEAT_COUNT = 10
DEFAULT_REPEAT_MINUTES = 1

log = logging.getLogger("gui.session")

# How often the engine thread reports that it is still alive.  The window
# turns "no tick for 5 s" into a visible stall, so this must stay well below.
TICK_SECONDS = 1.0


@dataclass
class EngineConfig:
    """Everything the engine needs to start; mirrors ``bridge.run``."""

    transport: Optional[dict] = None
    name: str = "Bridge"
    scan_seconds: float = 8.0
    channel: int = 0
    chat_target: Optional[dict] = None
    history_limit: int = 1000
    lora_send_interval: float = 10.0
    lora_stale_seconds: float = 1800.0
    bitchat_target: Optional[str] = None
    full_sync: bool = False
    sync_direction: str = 'both'
    sync_mode: str = 'automatic'
    sync_interval: int = 60
    forward_sources: tuple = ()
    saved_choices: dict = field(default_factory=dict)
    relay_blocklist: list = field(default_factory=list)
    relay_radio_blocks: list = field(default_factory=list)
    bitchat_peer: Optional[str] = None
    forward_mode: str = "custom"
    config_path: Optional[str] = None
    # The window chooses the devices before any engine exists: the radio and
    # the confirmed phone are handed in here and the engine starts bound to
    # them, exactly as the console menu does before calling ``bridge.run``.
    ready: bool = False
    label: str = ""
    # The signature the phone published in its announce, so the binding check
    # starts with the key instead of learning it on the first packet.
    bitchat_key: Optional[bytes] = None
    bitchat_nickname: str = ""
    bitchat_fingerprint: str = ""
    # True only when the radio was named on the command line: such a start is
    # an explicit instruction, so the window may show it as already chosen.
    # A radio remembered in the config file is never pre-selected: the owner
    # picks it with the search buttons.
    preselect: bool = False
    desktop_client: bool = False
    enable_peripheral: bool = False
    bridge_kind: str = 'private'
    private_peer: str = ''
    private_source: str = 'ble'
    private_enabled: bool = True
    public_settings: dict = field(default_factory=dict)
    client_identity: object = field(default=None, repr=False)
    autonomy: dict = field(default_factory=dict)
    radio_expectation: dict = field(default_factory=dict)
    ui_theme: str = 'bitchat'
    app_preferences: dict = field(default_factory=dict)
    internet_settings: dict = field(default_factory=dict)
    internet_contacts: dict = field(default_factory=dict)
    contact_book: dict | None = None
    profile_path: str | None = None
    privacy_mode: bool = False


class BridgeSession(QObject):
    """Own the engine thread and expose its state to the window."""

    event = Signal(object)          # one of gui.core.events.Event
    started = Signal()
    stopped = Signal(str)           # reason, empty when it was a clean stop
    heartbeat = Signal(float)       # seconds between two engine ticks

    def __init__(self, cfg: EngineConfig, parent: Optional[QObject] = None):
        """Initialize Bridge Session state and its owned resources."""
        super().__init__(parent)
        self.cfg = cfg
        self.ble: Optional["bridge.BitchatBLEHandler"] = None
        self.mesh: Optional["bridge.MeshtasticHandler"] = None
        self.scheduler: Optional["bridge.SyncScheduler"] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._stop: Optional[asyncio.Event] = None
        self._ready = threading.Event()
        self._stop_requested = threading.Event()
        self._schedule_direction = "lora2bit"
        self._error = ""
        self._last_tick = time.monotonic()
        self._last_forward_count = 0
        self._last_last_tx = 0.0

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        """Run the owned Bridge Session operation within this lifecycle."""
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._stop_requested.clear()
        self._error = ""
        self._last_tick = time.monotonic()
        self._thread = threading.Thread(target=self._run_engine,
                                        name="bridge-engine", daemon=True)
        self._thread.start()

    @property
    def alive(self) -> bool:
        """True while the engine thread runs."""
        return bool(self._thread and self._thread.is_alive())

    def _run_engine(self) -> None:
        """Start the engine loop in its owned worker thread."""
        with SystemAwake():
            self._run_engine_loop()

    def _run_engine_loop(self) -> None:
        """Create the worker event loop and release it after engine shutdown."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self.loop = loop
        try:
            loop.run_until_complete(self._main())
        except Exception as exc:  # noqa: BLE001
            log.exception("engine stopped with an error")
            self._error = startup_failure(exc)
            self._emit(self.event, ev.LogEvent(
                tr('The bridge stopped on an error: {exc}',
                    exc=tr(self._error),
                ), ev.Level.ERROR))
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            finally:
                loop.close()
                self._ready.set()
                self._emit(self.stopped, self._error)

    def _emit(self, signal, value) -> None:
        """Emit from the engine thread unless PySide already freed us.

        The window is closed and destroyed on the GUI thread while this
        thread may still be finishing a stop; a signal of a deleted QObject
        raises ``RuntimeError`` and would print a traceback nobody can act
        on.  The window is gone at that point, so dropping the signal is
        exactly what closing means.
        """
        try:
            if value is None:
                signal.emit()
            else:
                signal.emit(value)
        except RuntimeError:
            log.debug("engine event after the window was gone: %r", value)

    async def _main(self) -> None:
        """Require a concrete authenticated runtime; no legacy public worker is available."""
        raise NotImplementedError("Use DesktopSession for private bridge transport")

    def _background_done(self, task) -> None:
        """Report a failed background task without discarding its exception."""
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            self._error = startup_failure(error)
            log.error("Background task failed", exc_info=(type(error), error, error.__traceback__))
            self.request_stop()

    def _apply_default_repeat(self) -> None:
        """The usual settings, so a fresh bridge works without setup.

        LoRa → the phone and the phone → LoRa every minute, the last 10
        messages each way.  The engine rate-limits LoRa sends itself, so
        this is a caught-up phone, not a flooded air band.
        """
        if self.scheduler is None:
            return
        for direction in ("lora2bit", "bit2lora"):
            self.scheduler.add(direction, DEFAULT_REPEAT_COUNT,
                               DEFAULT_REPEAT_MINUTES * 60.0)

    async def _ticker(self) -> None:
        """One tick a second: liveness, both links, counters, the phone."""
        previous = {}
        while True:
            await asyncio.sleep(TICK_SECONDS)
            ble, mesh = self.ble, self.mesh
            if ble is None or mesh is None:
                continue
            now = time.monotonic()
            gap = now - self._last_tick
            self._last_tick = now
            self._emit(self.heartbeat, gap)
            self._emit(self.event, self.counts_event())
            for key, event in (
                ('binding', _binding_event(ble)),
                ('radio', ev.LinkEvent('radio', mesh.interface is not None, mesh.describe_target())),
                ('phone', ev.LinkEvent('phone', bool(ble.connected), ', '.join(sorted(ble.connected)))),
            ):
                if previous.get(key) != event:
                    self._emit(self.event, event)
                    previous[key] = event
            self._emit_new_forwardings(ble)

    def _emit_new_forwardings(self, ble) -> None:
        """Turn the handler's forwarding counter into one activity event.

        The handler bumps its counter every time a message really goes out
        from Bitchat to LoRa; comparing with the last value read tells the
        window "something moved" without asking the engine for history.
        """
        stats = ble.get_stats()
        sent = int(stats.get("_sent") or 0)
        if sent > self._last_forward_count:
            delta = sent - self._last_forward_count
            latest = stats.get("_latest_tx") or stats.get("_latest") or {}
            author = safe_text.plain(latest.get("author", ""), limit=40) \
                if isinstance(latest, dict) else ""
            self._emit(self.event, ev.ForwardedEvent("to_lora", delta,
                                                     author,
                                                     tr('message')))
        self._last_forward_count = sent

    def counts_event(self) -> ev.MessageCountsEvent:
        """Build an immutable queue-count snapshot for the GUI."""
        ble, mesh = self.ble, self.mesh
        if ble is None or mesh is None:
            return ev.MessageCountsEvent()
        stats = ble.get_stats()
        undelivered = sum(1 for entry in list(mesh.history_lora)
                          if not entry.get("delivered"))
        return ev.MessageCountsEvent(
            lora_to_bitchat=undelivered,
            bitchat_to_lora=stats["queued_to_lora"],
            bitchat_blocked=stats["blocked"],
            lora_queue=len(mesh.pending_texts),
        )

    async def _periodic_sync(self) -> None:
        """Guard the repeat: it lives on its own, with or without full sync.

        The repeat is a schedule the owner set ("the last 10 messages to the
        phone every minute") and it does not depend on two-way sync; it only
        needs a live phone link, and a tick without one is simply skipped.
        """
        while True:
            await asyncio.sleep(1.0)
            scheduler = self.scheduler
            ble = self.ble
            if scheduler is None or ble is None:
                continue
            for job in scheduler.due():
                await self._run_scheduled(ble, scheduler, job)

    async def _run_scheduled(self, ble, scheduler, job: dict) -> None:
        """One due tick of a repeating job; a silent phone is skipped."""
        scheduler.mark_sent(job)
        try:
            if not ble.connected:
                return
            if job["direction"] == "lora2bit":
                await ble.resend_lora(int(job["count"]), only_new=True)
            else:
                await ble.resend_bitchat(int(job["count"]), only_new=True)
        except Exception as exc:  # noqa: BLE001
            log_event = ev.LogEvent(tr('The repeat skipped a tick: {text}',
                                       text=str(exc)[:80],
                                       ), ev.Level.WARN)
            self._emit(self.event, log_event)

    def schedule_state(self) -> dict:
        """The one repeat the window shows: direction, count, minutes."""
        scheduler = self.scheduler
        jobs = list(scheduler.jobs) if scheduler is not None else []
        if not jobs:
            return {"direction": "", "count": 0, "minutes": 0, "on": False}
        job = next((job for job in jobs
                    if job["direction"] == self._schedule_direction), jobs[0])
        return {"direction": job.get("direction", ""),
                "count": int(job.get("count") or 0),
                "minutes": int(round(float(job.get("interval") or 0) / 60.0)),
                "on": True}

    # ------------------------------------------------------------- controls
    def call(self, fn, *args, **kwargs):
        """Run ``fn`` on the engine loop and return a concurrent future."""
        if not self.loop or not self.loop.is_running():
            raise RuntimeError(tr('the bridge is not running yet'))
        return asyncio.run_coroutine_threadsafe(
            _maybe_await(fn, *args, **kwargs), self.loop)

    def request_stop(self) -> None:
        """Request relay shutdown on its owning event loop without blocking Qt."""
        self._stop_requested.set()
        if self.loop and self._stop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._stop.set)

    def shutdown(self, timeout: float = 12.0) -> bool:
        """Stop the engine and wait for its thread (buffers die with it)."""
        self.request_stop()
        if self._thread:
            self._thread.join(timeout)
        return not (self._thread and self._thread.is_alive())

    @property
    def alive(self) -> bool:
        """Report the current alive condition for Bridge Session."""
        return bool(self._thread and self._thread.is_alive())

    def wait_ready(self, timeout: float = 15.0) -> bool:
        """Block until the handlers exist (used by the self-test)."""
        return self._ready.wait(timeout) and self.ble is not None

    def last_tick_age(self) -> float:
        """Measure elapsed monotonic time since the engine heartbeat."""
        return time.monotonic() - self._last_tick


async def _maybe_await(fn, *args, **kwargs):
    """Await an asynchronous result while accepting synchronous test adapters."""
    result = fn(*args, **kwargs)
    if asyncio.iscoroutine(result):
        return await result
    return result


async def _quiet(awaitable, what: str) -> None:
    """Shutdown steps must not keep the thread alive on an error.

    A cancelled step is expected here: the engine is going down.
    """
    try:
        await awaitable
    except BaseException as exc:  # noqa: BLE001
        log.debug("stops: %s — %r", what, exc)


def _binding_event(ble) -> ev.BindingEvent:
    """Build the public binding snapshot without exposing private key material."""
    peer = ble.bound_peer
    if not peer:
        return ev.BindingEvent(False, "", "")
    label = safe_text.plain(ble.peer_nicknames.get(peer, ""),
                            limit=40) or "@" + peer[:4]
    return ev.BindingEvent(True, label, ble.peer_fingerprints.get(peer, ""))
