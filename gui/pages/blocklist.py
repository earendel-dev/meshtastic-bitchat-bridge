"""Multi-select relay exclusions; administrator chats remain available."""
import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QListWidget, QListWidgetItem

from i18n import tr
from relay_blocklist import RelayBlocklist
from peer_snapshot import is_named_peer
from ..core.events import ClientStateEvent
from ..widgets.peer_roster import peer_label, peer_tooltip
from .base import Page


class BlocklistPage(Page):
    title = 'Blocklist'
    changed = Signal(list)

    def __init__(self, session):
        """Initialize Blocklist Page state and its owned resources."""
        super().__init__(session)
        self._blocked = RelayBlocklist(session.cfg.relay_blocklist).entries()
        self._records = []
        hint = QLabel(tr('Checked participants are excluded from the bridge. Administrator chats remain available.'))
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr('Name, ID or MAC'))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._filter)
        self.body.addWidget(self.filter)
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setMinimumHeight(240)
        self.list.setStyleSheet('QListWidget::item { padding: 3px 5px; }')
        self.list.itemChanged.connect(self._changed)
        self.body.addWidget(self.list)
        self.set_entries(self._blocked)

    def set_entries(self, entries):
        """Update entries and synchronize dependent Blocklist Page state."""
        self._blocked = RelayBlocklist(entries).entries()
        self._render()

    def on_event(self, event):
        """Consume a runtime event and update this view on the Qt thread."""
        if isinstance(event, ClientStateEvent):
            records = event.neighbors or event.peers
            self._records = [dict(record) for record in records
                if is_named_peer(record) and isinstance(record.get('signing_pub'), bytes)
                and len(record['signing_pub']) == 32]
            self._render()

    def _render(self):
        """Render the current state for Blocklist Page."""
        policy = RelayBlocklist(self._blocked)
        records = {record['peer']: dict(record) for record in self._blocked}
        records.update({record['peer']: record for record in self._records})
        position = self.list.verticalScrollBar().value()
        self.list.blockSignals(True)
        try:
            self.list.clear()
            for record in sorted(records.values(), key=lambda record: peer_label(record).casefold()):
                item = QListWidgetItem(peer_label(record))
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setData(Qt.ItemDataRole.UserRole, copy.deepcopy(record))
                item.setToolTip(peer_tooltip(record))
                checked = policy.blocked(record['peer'], record.get('signing_pub'),
                    [record.get('address'), record.get('target'), *record.get('addresses', ())])
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                self.list.addItem(item)
        finally:
            self.list.blockSignals(False)
        self._filter()
        self.list.verticalScrollBar().setValue(position)

    def _changed(self, item):
        """Publish the edited selection and update dependent controls."""
        record = item.data(Qt.ItemDataRole.UserRole)
        blocked = RelayBlocklist([record])
        entries = [entry for entry in self._blocked if not blocked.blocked(
            entry['peer'], entry['signing_pub'], entry.get('addresses', ()))]
        if item.checkState() == Qt.CheckState.Checked:
            entries.append(record)
        self.changed.emit(RelayBlocklist(entries).entries())

    def _filter(self, *_args):
        """Filter the current state for Blocklist Page."""
        query = self.filter.text().strip().casefold()
        for index in range(self.list.count()):
            item = self.list.item(index)
            record = item.data(Qt.ItemDataRole.UserRole)
            haystack = ' '.join(str(record.get(key) or '') for key in ('nickname', 'peer', 'address', 'target', 'addresses'))
            item.setHidden(bool(query and query not in haystack.casefold()))
