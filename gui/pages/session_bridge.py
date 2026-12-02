"""What a page may ask the engine to do, and the live view it gets back.

The window owns one ``EngineSession``; a page holds it as ``self.session``
and only calls the methods below.  When the bridge is restarted the window
builds a new ``EngineSession`` and hands it to every page — a page never
touches the thread, the loop or the BLE stack itself.

Privacy: nothing here returns message text.  Buffers appear as counts, the
phone as its chosen name, the key as a fingerprint.
"""

from __future__ import annotations

import asyncio
from typing import List, Optional

from PySide6.QtCore import QObject, Signal

import bridge

from i18n import tr
from ..core import events as ev
from ..core import session as core_defaults
from ..core.session import BridgeSession

MODES = ("bound", "custom", "all", "replies")

# The default repeat of the window: LoRa → the phone (and back) every minute,
# the last 10 messages.  LoRa air is shared, so the sending side is paced by
# the engine's own rate limit; the phone side is not.
DEFAULT_REPEAT_DIRECTION = "lora2bit"
DEFAULT_REPEAT_COUNT = core_defaults.DEFAULT_REPEAT_COUNT
DEFAULT_REPEAT_MINUTES = core_defaults.DEFAULT_REPEAT_MINUTES


def _repeat_fields(state: dict) -> dict:
    """The schedule part of ``StateEvent``, from ``schedule_state()``."""
    return {"schedule_direction": state.get("direction", ""),
            "schedule_count": int(state.get("count") or 0),
            "schedule_minutes": int(state.get("minutes") or 0),
            "schedule_on": bool(state.get("on"))}


class EngineSession(QObject):
    """Actions + live state for the pages."""

    changed = Signal(object)        # one of gui.core.events.Event
    heartbeat = Signal(float)       # seconds since the previous engine tick

    def __init__(self, session: BridgeSession, parent: Optional[QObject] = None):
        """Initialize Engine Session state and its owned resources."""
        super().__init__(parent)
        self.session = session
        self._private_confirmed = False
        session.event.connect(self.changed)
        session.heartbeat.connect(self.heartbeat)

    # ------------------------------------------------------------ helpers
    def _emit(self, event: ev.Event) -> None:
        """Emit the current state for Engine Session."""
        self.changed.emit(event)

    def log(self, text: str, level: ev.Level = ev.Level.INFO) -> None:
        """Emit a GUI log event through the session event boundary."""
        self._emit(ev.LogEvent(text, level))

    @property
    def ready(self) -> bool:
        """Report the current ready condition for Engine Session."""
        return self.session.ble is not None and self.session.mesh is not None

    def _guard(self, action):
        """Run one engine call; a handler that dies must not take the
        window's slot down with it (the error is logged, not raised)."""
        if not self.ready:
            return None
        try:
            return action()
        except Exception as exc:  # noqa: BLE001
            self.log(tr('The action was not done: {exc}',
                         exc=exc,
                     ), ev.Level.ERROR)
            return None

    def _calm_emit(self, event: ev.Event) -> None:
        """Emit an event that handler threads also trigger.

        The engine thread may publish an event while the window is closing;
        a raise here would end that thread, so the emit is guarded too.
        """
        try:
            self._emit(event)
        except RuntimeError:
            pass

    @property
    def alive(self) -> bool:
        """Report the current alive condition for Engine Session."""
        return self.session.alive

    def _submit(self, fn, *args):
        """Submit the current state for Engine Session."""
        return self.session.call(fn, *args)

    # ------------------------------------------------------------- state
    def snapshot(self) -> Optional[ev.StateEvent]:
        """The current state, or ``None`` while the engine is not up."""
        if not self.ready:
            return None
        ble, mesh = self.session.ble, self.session.mesh
        stats = ble.get_stats()
        return ev.StateEvent(
            forward_mode=stats["forward_mode"],
            forward_name=stats["forward_name"],
            full_sync=stats["full_sync"],
            sync_direction=ble.sync_policy.direction,
            sync_mode=ble.sync_policy.mode,
            sync_interval=ble.sync_policy.interval_seconds,
            bound=stats["bound"],
            bound_label=stats["bound_label"],
            radio_connected=mesh.interface is not None,
            radio_detail=mesh._describe_transport(),
            phone_connected=bool(stats["connected"]),
            phone_detail=", ".join(stats["connected"]),
            chat_target=mesh.describe_target(),
            schedule=(self.session.scheduler.describe()
                      if self.session.scheduler else ""),
            **_repeat_fields(self.session.schedule_state()),
            counts=self.counts(stats),
            sources=tuple(stats["sources"]),
            replied=tuple(stats["replied"]),
            peers=tuple(self.peers()),
            radio_metrics=mesh.radio_metrics(),
        )

    def counts(self, stats: Optional[dict] = None) -> ev.MessageCountsEvent:
        """Return the current bridge queue counts for status rendering."""
        if not self.ready:
            return ev.MessageCountsEvent()
        stats = stats if stats is not None else self.session.ble.get_stats()
        mesh = self.session.mesh
        undelivered = sum(1 for entry in list(mesh.history_lora)
                          if not entry.get("delivered"))
        return ev.MessageCountsEvent(
            lora_to_bitchat=undelivered,
            bitchat_to_lora=stats["queued_to_lora"],
            bitchat_blocked=stats["blocked"],
            lora_queue=len(mesh.pending_texts),
        )

    def stats(self) -> dict:
        """Return the current source and pending-message statistics."""
        if not self.ready:
            return {}
        return self.session.ble.get_stats()

    def peers(self) -> List[ev.PeerEvent]:
        """Return the authenticated source participants known to the shared client."""
        if not self.ready:
            return []
        return [ev.PeerEvent(peer_id=item["id"], label=item["label"],
                             fingerprint=item["fingerprint"],
                             is_bound=item["bound"])
                for item in self.session.ble.get_stats()["peers"]]

    # ------------------------------------------------------------ binding
    def start_with(self, transport: Optional[dict],
                   chat: Optional[dict],
                   phone: Optional[dict]) -> bool:
        """Start the engine on devices the window already chose.

        Same effect as the console menu: the radio is remembered in the
        config file, the confirmed phone is bound before the scanner runs.
        Returns ``False`` when the bridge was already running.
        """
        bridge_session = self.session
        cfg = bridge_session.cfg
        if bridge_session.alive:
            return False
        if transport:
            cfg.transport = dict(transport)
            bridge.save_transport(cfg.config_path, transport)
        if chat:
            cfg.chat_target = dict(chat)
            if chat.get("kind") == "channel":
                cfg.channel = int(chat.get("index", 0))
        if phone and phone.get("peer"):
            cfg.bitchat_peer = str(phone["peer"]).lower()
            cfg.bitchat_key = phone.get("signing_pub")
            cfg.bitchat_nickname = phone.get("nickname") or ""
            cfg.bitchat_fingerprint = phone.get("fingerprint") or ""
            cfg.bitchat_target = None
        cfg.ready = True
        bridge_session.start()
        return True

    # --------------------------------------------------------- forward mode
    def set_forward_mode(self, mode: str, sources=None,
                         confirmed: bool = False) -> bool:
        """Switch what may leave for LoRa.

        ``custom``/``all``/``replies`` widen the rule and need
        ``confirmed=True``; the window shows the warning and asks twice, so
        this flag means "the owner really said so".
        """
        if not self.ready:
            return False
        if mode not in MODES:
            return False
        if mode != "bound" and not confirmed:
            return False
        chosen = set(sources or ())
        if mode == "custom":
            chosen.discard(self.session.ble.bound_peer or "")
            if not chosen:
                return False
        try:
            accepted = self.session.ble.set_forward_mode_gui(
                mode, chosen if mode == "custom" else None)
        except Exception as exc:  # noqa: BLE001
            self.log(tr('The mode was not changed: {exc}',
                         exc=exc,
                     ), ev.Level.ERROR)
            return False
        if not accepted:
            return False
        self._emit_mode()
        return True

    def mark_source(self, peer: str, add: bool = True) -> None:
        """Tick or untick one phone in the ``custom`` list."""
        if not self.ready or not peer or peer == self.session.ble.bound_peer:
            return
        if add:
            self.session.ble.bitchat_sources.add(peer)
        else:
            self.session.ble.bitchat_sources.discard(peer)
        self._emit_mode()

    def _emit_mode(self) -> None:
        """Emit mode for Engine Session."""
        stats = self.stats()
        self._emit(ev.ForwardModeEvent(
            mode=stats["forward_mode"], name=stats["forward_name"],
            sources=tuple(stats["sources"]), replied=tuple(stats["replied"])))

    # ----------------------------------------------------------- full sync
    def set_full_sync(self, enabled: bool, confirmed: bool = False) -> bool:
        """Two-way sync.  Enabling needs the private-channel confirmation."""
        if not self.ready:
            return False
        ble = self.session.ble
        if not enabled:
            ble.full_sync = False
            self._calm_emit(ev.FullSyncEvent(False))
            self.log(tr("Immediate forwarding is off. Scheduled forwarding stays active."))
            return True
        if not (confirmed or self._private_confirmed):
            return False
        self._private_confirmed = True
        try:
            asyncio.run_coroutine_threadsafe(self._enable_full_sync(),
                                             self.session.loop)
        except RuntimeError as exc:
            self.log(tr('The bridge is not running yet: {exc}',
                         exc=exc,
                     ), ev.Level.ERROR)
            return False
        return True

    async def _enable_full_sync(self) -> None:
        """Enable full sync for Engine Session."""
        ble, mesh = self.session.ble, self.session.mesh
        ble.full_sync = True
        self._calm_emit(ev.FullSyncEvent(True))
        if ble.connected:
            asyncio.ensure_future(ble.flush_undelivered())
        queued = 0
        skipped = 0
        for entry in list(ble.history_bitchat):
            if entry.get("sent_lora") or entry.get("queued_lora"):
                continue
            if not ble.may_forward(entry.get("peer")):
                skipped += 1
                continue
            if mesh.send_history_entry(entry):
                queued += 1
        msg = (tr('Full sync is on: a new message goes to the other side at '
                  'once.',
               ))
        if queued:
            msg += tr(' Queued for LoRa: {count}.',
                       count=queued,
                   )
        if skipped:
            msg += tr(' Skipped by the mode: {count}.',
                       count=skipped,
                   )
        self.log(msg, ev.Level.OK)

    def configure_sync(self, policy, mode, sources):
        """Configure sync for Engine Session."""
        if not self.ready:
            return
        def apply():
            """Apply the current state for configure sync."""
            self.session.ble.set_forward_mode_gui(mode, set(sources))
            self.session.ble.configure_sync(policy)
            self._calm_emit(ev.SyncPolicyEvent(policy.direction, policy.mode, policy.interval_seconds))
            self._emit_mode()
        self.session.call(apply)

    def sync_now(self):
        """Dispatch one batch under the active bridge policy."""
        if self.ready:
            self._run(self.session.ble.sync_new, (), tr('Sync'), 'sync')

    # ---------------------------------------------------------------- sync
    def sync_to_lora(self, count: int) -> None:
        """Dispatch eligible pending Bitchat messages to the selected radio route."""
        self._run(self.session.ble.resend_bitchat, (count, False),
                  tr('To the LoRa queue'), "to_lora")

    def sync_to_bitchat(self, count: int) -> None:
        """Dispatch eligible pending radio messages through Bitchat."""
        self._run(self.session.ble.resend_lora, (count, False),
                  tr('To the phone'), "to_bitchat")

    def _run(self, coro_fn, args: tuple, what: str, direction: str) -> None:
        """Submit the requested engine operation and report completion asynchronously."""
        if not self.ready:
            self.log(tr('The bridge is not running yet.'), ev.Level.WARN)
            return
        try:
            future = self._submit(coro_fn, *args)
        except RuntimeError as exc:
            self.log(str(exc), ev.Level.ERROR)
            return

        def done(fut) -> None:
            """Complete the run worker step on its owning execution context."""
            try:
                sent = fut.result()
            except Exception as exc:  # noqa: BLE001
                self.log(tr('{what}: error — {exc}',
                             what=what,
                             exc=exc,
                         ), ev.Level.ERROR)
                return
            if isinstance(sent, tuple):
                sent = sum(sent)
            if sent:
                self.log(f"{what}: {sent}", ev.Level.OK)
                if direction != 'sync':
                    self._calm_emit(ev.ForwardedEvent(direction, int(sent), "", tr('catch-up')))
            else:
                self.log(tr('{what}: nothing to send.',
                             what=what,
                         ))

        future.add_done_callback(done)

    def schedule(self, direction: str, count: int,
                 interval_seconds: float) -> str:
        """Set the repeating job (one direction).  Returns a reason or ``""``.

        The repeat lives on its own: it needs a live phone link, not
        two-way sync, so an owner can have "the last 10 messages to the
        phone every minute" as their usual setting.
        """
        if not self.ready or self.session.scheduler is None:
            return tr('the bridge is not running yet')
        if direction not in ("lora2bit", "bit2lora"):
            return tr('unknown direction')
        if interval_seconds < 60:
            return tr('a period under a minute would flood the air')
        try:
            self.session.scheduler.add(direction, count, interval_seconds)
            self.session._schedule_direction = direction
        except Exception as exc:  # noqa: BLE001
            return tr('the schedule was not accepted: {exc}',
                       exc=exc,
                   )
        state = self.session.schedule_state()
        self._calm_emit(ev.ScheduleEvent(self.session.scheduler.describe(),
                                         direction=state["direction"],
                                         count=state["count"],
                                         minutes=state["minutes"],
                                         on=state["on"]))
        return ""

    def unschedule(self) -> str:
        """Turn the repeat off.  Returns a reason or ``""``."""
        if not self.ready or self.session.scheduler is None:
            return tr('the bridge is not running yet')
        self.session.scheduler.clear()
        self._calm_emit(ev.ScheduleEvent(tr('No repeats.'), on=False))
        return ""

    def apply_defaults(self) -> str:
        """The default settings a fresh bridge starts with.

        Sync LoRa → the phone every minute, the last 10 messages, and 10
        in the other way every minute as well: the window shows both as
        already set, so a bridge with its usual settings works right after
        the start without touching anything.
        """
        if not self.ready or self.session.scheduler is None:
            return tr('the bridge is not running yet')
        for direction in ("lora2bit", "bit2lora"):
            self.session.scheduler.add(direction, DEFAULT_REPEAT_COUNT,
                                       DEFAULT_REPEAT_MINUTES * 60)
        state = self.session.schedule_state()
        self._calm_emit(ev.ScheduleEvent(self.session.scheduler.describe(),
                                         direction=state["direction"],
                                         count=state["count"],
                                         minutes=state["minutes"],
                                         on=state["on"]))
        return ""

    def repeat_defaults(self) -> list:
        """The defaults as ``schedule()`` arguments: [(direction, count, s)]."""
        return [("lora2bit", DEFAULT_REPEAT_COUNT, DEFAULT_REPEAT_MINUTES * 60),
                ("bit2lora", DEFAULT_REPEAT_COUNT, DEFAULT_REPEAT_MINUTES * 60)]

    def check_chat(self, chat: Optional[dict]) -> str:
        """Ask the live radio whether the chosen chat exists there.

        Same question the console puts to the radio after the chat menu;
        the answer is text for the window, the engine still makes its own
        final decision when a message arrives.
        """
        if not self.ready or self.session.mesh is None:
            return ""
        return bridge.describe_chat_target(self.session.mesh, chat or {})

    # ------------------------------------------------------------ binding
    def reset_binding(self) -> None:
        """Let the bound phone go; the scanner binds the next one."""
        if not self.ready:
            return
        try:
            self.session.loop.call_soon_threadsafe(
                self.session.ble.reset_binding_gui)
        except RuntimeError as exc:
            self.log(str(exc), ev.Level.ERROR)
            return
        self._calm_emit(ev.BindingEvent(False, "", ""))
        self.session.request_stop()
        self.log(tr("Choose and confirm a phone, then start the bridge again."), ev.Level.WARN)

    # ---------------------------------------------------------------- exit
    def request_stop(self) -> None:
        """Request relay shutdown on its owning event loop without blocking Qt."""
        self.session.request_stop()


def mode_warning(mode: str) -> str:
    """The same text the console prints before it widens the rule."""
    return {
        "custom": bridge.FORWARD_WARNING_CUSTOM,
        "replies": bridge.FORWARD_WARNING_REPLIES,
        "all": bridge.FORWARD_WARNING_ALL,
    }.get(mode, "")
