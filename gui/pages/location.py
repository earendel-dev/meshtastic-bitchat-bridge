"""Independent public internet channels; no bridge routing controls."""
from collections import deque

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QVBoxLayout, QWidget)

import bridge
from i18n import tr
from message_attribution import own_message
from .base import Page
from ..core import events as ev
from .chat import Composer


class LocationPage(Page):
    title = 'Location channels'
    TEXT_LIMIT = 4096

    def __init__(self, session, runtime):
        """Initialize Location Page state and its owned resources."""
        super().__init__(session)
        self.head.hide()
        self.runtime, self.cell = runtime, ''
        self._messages = deque(maxlen=200)
        self._future = None
        self._action = ''
        self._sent_draft = None
        row = QHBoxLayout()
        self.channel = QLineEdit()
        self.channel.setPlaceholderText(tr('Geohash'))
        self.channel.setAccessibleName(tr('Geohash'))
        self.channel.setToolTip(tr('Geohash, for example 9q8yy'))
        self.channel.setMaxLength(13)
        row.addWidget(self.channel, 1)
        self.join = QPushButton(tr('Join'))
        self.join.clicked.connect(self._join)
        row.addWidget(self.join)
        self.leave = QPushButton(tr('Leave'))
        self.leave.clicked.connect(lambda: self._call('leave', getattr(self.runtime, 'leave_location', None)))
        self.leave.setEnabled(False)
        row.addWidget(self.leave)
        self.body.addLayout(row)
        self.status = QLabel(tr('Disabled'))
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)
        self.messages = QPlainTextEdit()
        self.messages.setReadOnly(True)
        self.messages.setUndoRedoEnabled(False)
        self.messages.document().setMaximumBlockCount(1000)
        self.messages.setMinimumHeight(100)
        self.layout().takeAt(self.layout().count() - 1)  # Let messages use the spare height.
        self.body.addWidget(self.messages, 1)
        self.fixed_footer = QWidget()
        footer = QVBoxLayout(self.fixed_footer)
        footer.setContentsMargins(0, 4, 0, 0)
        footer.setSpacing(6)
        self.composer = Composer()
        self.composer.setFixedHeight(70)
        self.composer.setPlaceholderText(tr('Message'))
        self.composer.textChanged.connect(self._enabled)
        self.composer.submit.connect(self._send)
        footer.addWidget(self.composer)
        bottom = QHBoxLayout()
        self.counter = QLabel()
        self.counter.setWordWrap(True)
        bottom.addWidget(self.counter, 1)
        self.send = QPushButton(tr('Send'))
        self.send.clicked.connect(self._send)
        bottom.addWidget(self.send)
        footer.addLayout(bottom)
        self.body.addWidget(self.fixed_footer)
        self._enabled()

    def _join(self):
        """Toggle membership of the manually selected location channel."""
        from location_channels import valid_cell
        try:
            cell = valid_cell(self.channel.text())
        except ValueError:
            self.status.setText(tr('Invalid geohash'))
            return
        self._call('join', getattr(self.runtime, 'join_location', None), cell)

    def _call(self, action, method, *args):
        """Call the current state for Location Page."""
        if self._future is not None:
            return
        if method is None or not getattr(self.runtime, 'loop', None) or not self.runtime.loop.is_running():
            self.status.setText(tr('Not ready'))
            return
        try:
            self._future = self.runtime.call(method, *args)
        except RuntimeError:
            self.status.setText(tr('Not ready'))
            return
        self._action = action
        if action == 'send':
            self._sent_draft = (self.cell, self.composer.document().revision())
        self._enabled()
        QTimer.singleShot(100, self._poll)

    def _compose_text(self):
        text = self.composer.toPlainText().strip()
        formatter = getattr(self.window(), 'format_own_text', None)
        return formatter(text) if formatter else own_message(text)

    def _send(self):
        """Send the draft to the cell currently displayed by the composer."""
        draft = self._compose_text()
        if self.cell and draft.fits(self.TEXT_LIMIT):
            self._call('send', getattr(self.runtime, 'send_location', None),
                       self.cell, bridge.seal_text(draft.text))

    def _poll(self):
        """Poll the current state for Location Page."""
        if self._future is None:
            return
        if not self._future.done():
            QTimer.singleShot(100, self._poll)
            return
        future, self._future = self._future, None
        if future.cancelled() or future.exception():
            self.status.setText(tr('Location channel operation failed. Check internet and relay settings.'))
        elif self._action == 'send' and self._sent_draft == (self.cell, self.composer.document().revision()):
            self.composer.clear()
        self._sent_draft = None
        self._enabled()

    def _enabled(self):
        """Enable chat actions only when their recipient and transport are usable."""
        draft = self._compose_text()
        self.counter.setText(draft.counter(self.TEXT_LIMIT, tr))
        self.send.setEnabled(bool(self.cell and draft.fits(self.TEXT_LIMIT) and self._future is None))
        self.join.setEnabled(self._future is None)
        self.leave.setEnabled(bool(self.cell and self._future is None))

    def on_event(self, event):
        """Consume a runtime event and update this view on the Qt thread."""
        if isinstance(event, ev.HistoryExpiredEvent):
            self._messages = deque((row for row in self._messages if row.get('timestamp', 0) >= event.before), maxlen=200)
            self._render()
            return
        if not isinstance(event, ev.InternetEvent):
            return
        values = event.values
        if event.kind == 'cell':
            cell = values.get('cell', '')
            if cell != self.cell:
                self.cell = cell
                self._messages.clear()
                self.messages.clear()
                self.composer.clear()
            self._enabled()
        elif event.kind == 'state':
            states = dict(disabled=tr('Disabled'), online=tr('Online'), connecting=tr('Connecting'),
                          waiting_tor=tr('Waiting for Tor'), not_joined=tr('Not selected'))
            self.status.setText(states.get(values.get('status'), tr('Not ready')) +
                f" · {values.get('connected', 0)}/{values.get('total', 0)} " + tr('Relays'))
        elif event.kind == 'message' and values.get('cell') == self.cell:
            self._messages.append(values)
            self._render()

    def _render(self):
        """Render the current state for Location Page."""
        from chat_scroll import update_transcript
        update_transcript(self.messages, '\n'.join(
            (row['author'] or '@' + row['public_key'][:8]) + ': ' + bridge.open_text(row['sealed'])
            for row in self._messages), self.cell)
