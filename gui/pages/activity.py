"""Activity log: what the bridge did. No message text — facts only."""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtWidgets import QPlainTextEdit, QWidget

from i18n import tr

# A nickname or a node name in a line is text written elsewhere.
import safe_text

from ..core import events as ev
from ..widgets import ERROR, MUTED, OK, WARN
from .base import Page
from .session_bridge import EngineSession

_COLOURS = {
    ev.Level.INFO: "",
    ev.Level.OK: OK,
    ev.Level.WARN: WARN,
    ev.Level.ERROR: ERROR,
}


class LogPage(Page):
    title = 'Log'
    subtitle = (
        'Bridge events: links, buffers, sends, refusals. Message text '
        'never appears here — only counters and names.'
    )

    MAX_LINES = 500

    def __init__(self, session: Optional[EngineSession],
                 parent: Optional[QWidget] = None):
        """Initialize Log Page state and its owned resources."""
        super().__init__(session, parent)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(self.MAX_LINES)
        self.view.setPlaceholderText(tr('Nothing yet.'))
        self.view.setMinimumHeight(200)
        self.body.addWidget(self.view, 1)

    def on_event(self, event: ev.Event) -> None:
        """Consume a runtime event and update this view on the Qt thread."""
        if isinstance(event, ev.LogEvent):
            self.append(event.text, event.level)
        elif isinstance(event, ev.LinkEvent):
            what = tr('Radio') if event.name == "radio" else tr('Phone')
            if event.connected:
                self.append(tr('{what}: connected. {detail}',
                                what=what,
                                detail=event.detail,
                            ).strip(),
                            ev.Level.OK)
            else:
                self.append(tr('{what}: no link.',
                                what=what,
                            ), ev.Level.WARN)
        elif isinstance(event, ev.ForwardedEvent):
            where = "LoRa" if event.direction == "to_lora" else tr('phone')
            who = tr(' from "{author}"',
                      author=event.author,
                  ) if event.author else ""
            self.append(tr('Delivered to {where}{who}: {count} ({kind}).',
                            where=where,
                            who=who,
                            count=event.count,
                            kind=event.kind or tr('message'),
                        ), ev.Level.OK)
        elif isinstance(event, ev.BindingEvent):
            if event.bound:
                self.append(tr('Phone "{label}" bound.',
                                label=event.label,
                            ), ev.Level.OK)
            else:
                self.append(tr('No phone is bound.'), ev.Level.WARN)

    def append(self, text: str, level: ev.Level = ev.Level.INFO) -> None:
        """Append a bounded plain-text entry to the activity view."""
        stamp = time.strftime("%H:%M:%S")
        colour = _COLOURS.get(level, "")
        # The line may carry a nickname or a node name written by someone
        # else: everything but the markup built here is escaped.
        safe = safe_text.html(text, limit=safe_text.TEXT_LIMIT)
        line = f'<span style="color:{MUTED}">{stamp}</span> '
        if colour:
            line += f'<span style="color:{colour}">{safe}</span>'
        else:
            line += safe
        self.view.appendHtml(line)

    def on_core_state(self, name: str) -> None:
        """Update controls for the engine lifecycle transition."""
        if name == "starting":
            self.append(tr('Starting the bridge…'))
        elif name == "stopped":
            self.append(tr('The bridge is stopped.'), ev.Level.WARN)
