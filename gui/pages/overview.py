"""Overview: whether the bridge is alive and what has passed through it.

Two independent indicators:

* ``heart`` pulses while the engine sends second ticks; with no
  tick for five seconds the dot turns red and is labelled «stalled».  The
  indicator is about the process, not about the network.
* the «forwarding» bar at the bottom of the window flashes on every message
  that leaves; the counters and the time of the last forward are here too.
"""

from __future__ import annotations

from gui.themes import set_tone

import time
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QSizePolicy,
                               QVBoxLayout, QWidget)

from i18n import tr

from ..core import events as ev
from ..widgets import Counter, LinkRow, LiveDot, MUTED, OK, WARN
from .base import Page
from .session_bridge import EngineSession


class OverviewPage(Page):
    title = 'Overview'
    subtitle = (
        'On the left: whether the bridge and both links are alive. On '
        'the right: what is waiting and what has gone. Message text is '
        'never shown.'
    )

    def __init__(self, session: Optional[EngineSession],
                 parent: Optional[QWidget] = None):
        """Initialize Overview Page state and its owned resources."""
        super().__init__(session, parent)
        top = QVBoxLayout()
        top.setSpacing(6)

        card = QWidget()
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(12)
        self.heart = LiveDot(size=26)
        card_layout.addWidget(self.heart, 0, Qt.AlignmentFlag.AlignTop)
        text = QWidget()
        text_layout = QVBoxLayout(text)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        self.alive_label = QLabel(tr('The bridge is not running'))
        self.alive_label.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.alive_label.setWordWrap(True)
        self.alive_detail = QLabel("—")
        self.alive_detail.setObjectName("Muted")
        self.alive_detail.setWordWrap(True)
        self.alive_detail.setSizePolicy(QSizePolicy.Policy.Ignored,
                                        QSizePolicy.Policy.Preferred)
        text_layout.addWidget(self.alive_label)
        text_layout.addWidget(self.alive_detail)
        card_layout.addWidget(text, 1)
        top.addWidget(card)

        self.traffic = QLabel("")
        self.traffic.setObjectName("Muted")
        self.traffic.setWordWrap(True)
        top.addWidget(self.traffic)
        self.body.addLayout(top)

        self.radio = LinkRow(tr('LoRa radio'))
        self.phone = LinkRow(tr('Bitchat phone'))
        self.body.addWidget(self.radio)
        self.body.addWidget(self.phone)

        grid = QGridLayout()
        grid.setSpacing(10)
        self.c_to_phone = Counter(tr('waiting\nto be sent to the phone'))
        self.c_to_lora = Counter(tr('buffered\nfor LoRa'))
        self.c_blocked = Counter(tr('buffered,\nblocked by the mode'))
        self.c_queue = Counter(tr('queued\nfor the LoRa air'))
        for column, counter in enumerate((self.c_to_phone, self.c_to_lora,
                                          self.c_blocked, self.c_queue)):
            grid.addWidget(counter, 0, column)
        self.body.addLayout(grid)

        self.last_box = QLabel(tr('The last action appears here (without the'
                                  ' message text).'))
        self.last_box.setObjectName("Muted")
        self.last_box.setWordWrap(True)
        self.last_box.setSizePolicy(QSizePolicy.Policy.Ignored,
                                    QSizePolicy.Policy.Preferred)
        self.body.addWidget(self.last_box)

        self._last_forward_at = 0.0
        self._sent_total = 0
        self._radio_on = False
        self._phone_on = False
        self._core = "stopped"
        self._beat_age = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ------------------------------------------------------------- hooks
    def on_event(self, event: ev.Event) -> None:
        """Consume a runtime event and update this view on the Qt thread."""
        if isinstance(event, ev.MessageCountsEvent):
            self._set_counts(event)
        elif isinstance(event, ev.LinkEvent):
            self._set_link(event)
        elif isinstance(event, ev.ForwardedEvent):
            self._forwarded(event)
        elif isinstance(event, ev.LogEvent) and event.level == ev.Level.ERROR:
            self.heart.flash()

    def on_state(self, state: ev.StateEvent) -> None:
        """Render the current engine snapshot without changing routing."""
        self._set_counts(state.counts)
        self._radio_on = state.radio_connected
        self._phone_on = state.phone_connected
        self._render_running()
        self.radio.set_state(state.radio_connected, state.radio_detail)
        self.phone.set_state(state.phone_connected, state.phone_detail)

    def on_core_state(self, name: str) -> None:
        """Update controls for the engine lifecycle transition."""
        self._core = name
        if name == "running":
            self.alive_label.setText(tr('The bridge is running'))
            self.alive_label.setStyleSheet("font-size: 18px; font-weight: 600;")
            set_tone(self.alive_label, OK)
            self.heart.set_state(OK, alive=True)
            self.alive_detail.setText(tr('A pulse every second. If it stops,'
                                         ' the bridge is stuck.'))
            self._render_running()
        elif name == "starting":
            self.alive_label.setText(tr('Starting…'))
            self.alive_label.setStyleSheet("font-size: 18px; font-weight: 600;")
            set_tone(self.alive_label, WARN)
            self.heart.set_state(WARN, alive=True)
            self.alive_detail.setText(tr('Searching for the radio and the'
                                         ' phone.'))
        else:
            self.alive_label.setText(tr('The bridge is stopped'))
            self.alive_label.setStyleSheet("font-size: 18px; font-weight: 600;")
            set_tone(self.alive_label, MUTED)
            self.heart.set_state(MUTED, alive=False)
            self.alive_detail.setText(tr('Press "Start" to begin.'))

    def on_heartbeat(self, gap: float) -> None:
        """Called by the window with the gap between two engine ticks."""
        self._beat_age = gap

    # ---------------------------------------------------------- internals
    def _set_counts(self, counts: ev.MessageCountsEvent) -> None:
        """Update counts and synchronize dependent Overview Page state."""
        self.c_to_phone.set_value(counts.lora_to_bitchat,
                                  tr('From LoRa, not delivered to the phone'
                                     ' yet'))
        self.c_to_lora.set_value(counts.bitchat_to_lora,
                                 tr('From Bitchat, waiting for a sync to LoRa'))
        self.c_blocked.set_value(counts.bitchat_blocked,
                                 tr('Arrived, but the chosen mode blocks it'))
        self.c_queue.set_value(counts.lora_queue,
                               tr('Goes on air one by one, with an interval'))

    def _set_link(self, event: ev.LinkEvent) -> None:
        """Update link and synchronize dependent Overview Page state."""
        if event.name == "radio":
            self._radio_on = event.connected
            self.radio.set_state(event.connected, event.detail)
        elif event.name == "phone":
            self._phone_on = event.connected
            self.phone.set_state(event.connected, event.detail)

    def _forwarded(self, event: ev.ForwardedEvent) -> None:
        """Flash activity indicators for completed transport handoffs."""
        self._last_forward_at = time.time()
        self._sent_total += max(0, event.count)
        where = tr('to LoRa') if event.direction == "to_lora" else tr('to the phone')
        kind = event.kind or tr('message')
        who = tr(' from "{author}"',
                  author=event.author,
              ) if event.author else ""
        self.last_box.setText(tr('{kind}{who}: sent {where} — {count}',
                                  kind=kind,
                                  who=who,
                                  where=where,
                                  count=event.count,
                              ))
        (self.radio if event.direction == "to_lora" else self.phone).flash()
        self.heart.flash()
        self._tick()

    def _tick(self) -> None:
        """Tick the current state for Overview Page."""
        if self._last_forward_at:
            age = int(time.time() - self._last_forward_at)
            when = tr('{count} s ago',
                       count=age,
                   ) if age < 60 else tr('{count} min ago',
                                                               count=age // 60,
                                                           )
            base = self.last_box.text().split("  ·  ")[0]
            self.last_box.setText(f"{base}  ·  {when}")
            self.traffic.setText(tr('total forwarded: {count}',
                                     count=self._sent_total,
                                 ))
        if self._core == "running" and self._beat_age > 5.0:
            self.heart.set_state("#f85149", alive=True)
            self.alive_label.setText(tr('The bridge is not answering'))
            self.alive_label.setStyleSheet(
                "font-size: 18px; font-weight: 600; color: #f85149;")
            self.alive_detail.setText(tr('The engine has been silent for more '
                                         'than five seconds. See the log.',
                                      ))
        elif self._core == "running" and self._beat_age <= 5.0:
            self._render_running()

    def _render_running(self):
        """Render running for Overview Page."""
        if self._core != 'running':
            return
        linked = self._radio_on and self._phone_on
        self.alive_label.setText(tr('The bridge is running') if linked else tr('Connecting devices…'))
        color = OK if linked else WARN
        self.alive_label.setStyleSheet("font-size: 18px; font-weight: 600;")
        set_tone(self.alive_label, color)
        self.heart.set_state(color, alive=True)
        self.alive_detail.setText(tr('Both devices are connected.') if linked
                                 else tr('Waiting for the selected devices. See the log for connection errors.'))
