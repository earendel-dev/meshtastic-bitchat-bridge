"""Standalone Bitchat text conversations; displayed text is never markup."""
import time

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

import bridge
from chat_scroll import update_transcript
from conversation_history import ConversationHistory
from peer_snapshot import is_named_peer
from i18n import tr
from message_attribution import own_message
from public_bridge import radio_text
from ..core import events as ev
from ..widgets.peer_roster import PeerRoster
from ..status_text import status_text
from .base import Page


class Composer(QPlainTextEdit):
    submit = Signal()

    def keyPressEvent(self, event):
        """Handle composer shortcuts while preserving normal text editing."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.submit.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ChatPage(Page):
    title = 'Bitchat'
    TEXT_LIMIT = 255
    sendResult = Signal(object)

    def __init__(self, session, parent=None, *, mode='private'):
        """Initialize Chat Page state and its owned resources."""
        super().__init__(session, parent)
        self.mode = mode
        self.head.hide()
        self.layout().setContentsMargins(12, 10, 12, 10)
        self.layout().takeAt(self.layout().count() - 1)  # Let the transcript use spare height.
        self.body.setSpacing(6)
        self._messages = ConversationHistory()
        self._statuses = {}
        self._runtime = None
        self._ready = False
        self._generation = 0
        self._draft_peer = None
        self._sending = False
        self._send_error = ''

        self.nickname = QLabel('')
        self.nickname.setTextFormat(Qt.TextFormat.PlainText)
        self.nickname.hide()
        self.body.addWidget(self.nickname)
        self.client_state = QLabel(status_text('searching'))
        self.client_state.setObjectName('Muted')
        self.client_state.setWordWrap(True)
        self.body.addWidget(self.client_state)
        self.recipient = QComboBox()
        self.recipient.addItem(tr('Choose participant') if mode == 'private' else tr('Public chat'), None)
        self.recipient.currentIndexChanged.connect(self._render)
        self.recipient.currentIndexChanged.connect(self._enabled)
        self.recipient.hide()  # Stable conversation controller; the roster is the visible selector.
        content = QGridLayout()
        content.setVerticalSpacing(5)
        content.setColumnStretch(0, 1)
        content.setColumnStretch(1, 2)
        content.setRowStretch(1, 1)
        self.roster = PeerRoster(selectable=mode == 'private', stretch=True)
        self.roster.setMinimumWidth(145)
        self.roster.setMaximumWidth(195)
        self.roster.selected.connect(self._select_peer)
        content.addWidget(self.roster, 0, 0, 2, 1)
        content.setRowMinimumHeight(0, self.roster.filter.sizeHint().height())
        self.conversation_title = QLabel('')
        self.conversation_title.setTextFormat(Qt.TextFormat.PlainText)
        self.conversation_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        content.addWidget(self.conversation_title, 0, 1)
        self.messages = QPlainTextEdit()
        self.messages.setReadOnly(True)
        self.messages.setUndoRedoEnabled(False)
        self.messages.document().setMaximumBlockCount(3000)
        self.messages.setMinimumHeight(80)
        content.addWidget(self.messages, 1, 1)
        self.body.addLayout(content, 1)
        self.fixed_footer = QWidget()
        footer = QVBoxLayout(self.fixed_footer)
        footer.setContentsMargins(0, 4, 0, 0)
        footer.setSpacing(6)
        self.composer = Composer()
        self.composer.setPlaceholderText(tr('Message'))
        self.composer.setFixedHeight(70)
        self.composer.textChanged.connect(self._enabled)
        self.composer.submit.connect(self._send)
        footer.addWidget(self.composer)
        bottom = QHBoxLayout()
        self.counter = QLabel('')
        self.counter.setObjectName('Muted')
        self.counter.setWordWrap(True)
        bottom.addWidget(self.counter, 1)
        self.notice = QLabel('')
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        self.btn_send = QPushButton(tr('Send'))
        self.btn_send.clicked.connect(self._send)
        bottom.addWidget(self.btn_send)
        footer.addLayout(bottom)
        footer.addWidget(self.notice)
        self.body.addWidget(self.fixed_footer)
        self.sendResult.connect(self._send_finished, Qt.ConnectionType.QueuedConnection)
        self._enabled()

    def attach_runtime(self, runtime):
        """Attach runtime for Chat Page."""
        self._runtime = runtime
        self._generation = getattr(runtime, 'generation', 0)
        if hasattr(runtime, 'chat_snapshot'):
            self._messages.extend(runtime.chat_snapshot())
        state = getattr(runtime, '_last_client_state', None)
        if state:
            self.on_event(state)
        self._render()

    def on_event(self, event):
        """Consume a runtime event and update this view on the Qt thread."""
        if isinstance(event, ev.HistoryExpiredEvent):
            self._messages.expire_before(event.before)
            self._render()
            return
        if isinstance(event, ev.ClientStateEvent):
            self.nickname.setText('@' + event.nickname.lstrip('@'))
            self.nickname.show()
            self.nickname.setToolTip('@' + event.peer)
            self.client_state.setText(status_text('online' if event.connected else 'searching'))
            self._ready = True
            selected = self.recipient.currentData()
            self.recipient.blockSignals(True)
            self.recipient.clear()
            self.recipient.addItem(tr('Choose participant') if self.mode == 'private' else tr('Public chat'), None)
            if self.mode == 'private':
                for record in event.peers:
                    if not is_named_peer(record):
                        continue
                    peer = record['peer']
                    self.recipient.addItem((record.get('nickname') or 'Bitchat') + ' · @' + peer[:8], peer)
            self.recipient.setCurrentIndex(max(0, self.recipient.findData(selected)))
            self.recipient.blockSignals(False)
            self.roster.set_records(event.neighbors or event.peers)
            self.roster.set_selected(self.recipient.currentData())
            self._render()
            self._enabled()
        elif isinstance(event, ev.ChatMessageEvent):
            self._messages.append(event)
            self._render()
        elif isinstance(event, ev.ChatStatusEvent):
            previous = self._statuses.get(event.message_id)
            if (previous == 'read' or (previous == 'delivered' and event.status != 'read')):
                return
            self._statuses[event.message_id] = event.status
            if len(self._statuses) > 1000:
                self._statuses.pop(next(iter(self._statuses)))
            self._render()

    def _select_peer(self, peer):
        """Select peer for Chat Page."""
        self.recipient.setCurrentIndex(max(0, self.recipient.findData(peer)))

    def _render(self, *_args):
        """Render the current state for Chat Page."""
        selected = self.recipient.currentData()
        if self.mode == 'private' and selected != self._draft_peer:
            self._draft_peer = selected
            self._send_error = ''
            self.composer.clear()
        if hasattr(self, 'roster'):
            self.roster.set_selected(selected)
            self.conversation_title.setText(self.recipient.currentText() if selected else
                '')
        lines = []
        status_names = dict(pending=tr('Pending'), sent=tr('Sent'), delivered=tr('Delivered'),
                            read=tr('Read'), failed=tr('Failed'))
        for message in self._messages.conversation(selected):
            if self.mode == 'private' and selected is None:
                continue
            if (selected is None and message.private) or (selected is not None and
                    (not message.private or message.peer != selected)):
                continue
            text = radio_text(bridge.open_text(message.sealed))
            if not text:
                continue
            stamp = time.strftime('%H:%M', time.localtime(message.timestamp))
            status = self._statuses.get(message.message_id, message.status)
            suffix = ' · ' + status_names.get(status, '') if message.outgoing and status else ''
            lines.append(f'{stamp}  {message.author}{suffix}\n{text}')
        update_transcript(self.messages, '\n\n'.join(lines), (self.mode, selected))

    def _compose_text(self):
        text = self.composer.toPlainText()
        formatter = getattr(self.window(), 'format_own_text', None)
        return formatter(text) if formatter else own_message(text)

    def _enabled(self, *_args):
        """Enable chat actions only when their recipient and transport are usable."""
        draft = self._compose_text()
        self.counter.setText(draft.counter(self.TEXT_LIMIT, tr))
        valid = draft.fits(self.TEXT_LIMIT)
        peer = self.recipient.currentData()
        if self.mode == 'private':
            self.composer.setEnabled(bool(peer))
            valid = valid and bool(peer)
        self.btn_send.setEnabled(self._ready and bool(self._runtime) and valid and not self._sending)
        if not self._sending:
            self.notice.setText(self._send_error)
        self.notice.setVisible(bool(self.notice.text()))

    def _send(self):
        """Send the current state for Chat Page."""
        draft = self._compose_text()
        if not self.btn_send.isEnabled() or not draft.fits(self.TEXT_LIMIT):
            return
        self._sending = True
        self._send_error = ''
        self._enabled()
        peer = self.recipient.currentData()
        submission = (self._generation, peer, self.composer.document().revision())
        try:
            future = self._runtime.send_chat(bridge.seal_text(draft.text), peer)
            def finished(completed):
                """Complete the send worker step on its owning execution context."""
                try:
                    error = tr('Failed') if completed.cancelled() else completed.exception()
                    self.sendResult.emit((submission, (str(error) or tr('Failed')) if error is not None else ''))
                except RuntimeError:
                    pass  # The window may have closed before the worker finished.
            future.add_done_callback(finished)
        except Exception as exc:
            self.sendResult.emit((submission, str(exc) or tr('Failed')))

    @Slot(object)
    def _send_finished(self, result):
        """Send finished for Chat Page."""
        (generation, peer, revision), error = result
        if generation != self._generation:
            return
        self._sending = False
        if self.recipient.currentData() == peer:
            self._send_error = error
            if not error and self.composer.document().revision() == revision:
                self.composer.clear()
        self._enabled()

    def clear_profile(self):
        """Clear profile for Chat Page."""
        self._messages.clear()
        self._statuses.clear()
        self.messages.clear()
        self.composer.clear()
        self.recipient.clear()
        self.roster.clear()
        self.nickname.clear()
        self.nickname.hide()
        self.notice.clear()
        self._ready = False
        self._sending = False
        self._send_error = ''
        self._generation = getattr(self._runtime, 'generation', self._generation + 1)
        self._enabled()
