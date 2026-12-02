"""One filtered neighbor list for public chat, private chat and bridge binding."""
import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QSizePolicy, QVBoxLayout, QWidget

from gui.list_hints import list_hint
import safe_text
from gui.themes import theme_color
from peer_snapshot import is_named_peer
from i18n import tr
from ..status_text import status_text
from .common import MUTED, OK, WARN
from .device_list import DeviceList


def peer_key(record):
    """Return the cryptographic peer identity used by roster selection."""
    return record.get('_roster_key') or record.get('peer') or record.get('target') or record.get('address')


def peer_label(record):
    """Format the named peer for a compact roster row."""
    name = safe_text.plain(record.get('nickname') or record.get('name') or 'Bitchat', limit=40)
    identity = record.get('peer') or record.get('address') or record.get('target') or ''
    label = name + (' · ' + str(identity)[:6] if identity else '')
    if record.get('connection') == 'tor':
        label += ' · Tor'
    return label + (' · ' + tr('Forwarding blocked') if record.get('forwarding_blocked') else '')


def peer_tooltip(record):
    """Format escaped peer details for the roster tooltip."""
    fields = [
        tr('Name: {value}', value=safe_text.plain(record.get('nickname') or record.get('name') or '—', limit=64)),
        tr('Status: {value}', value=status_text(record.get('state', 'offline'))),
        'ID: ' + str(record.get('peer') or '—'),
        'MAC: ' + str(record.get('address') or '—'),
    ]
    if record.get('target') and record['target'] != record.get('address'):
        fields.append(tr('Endpoint: {value}', value=safe_text.plain(record['target'], limit=160)))
    if record.get('rssi') is not None:
        fields.append('RSSI: ' + str(record['rssi']) + ' dBm')
    fields.append(tr('Identity: {value}', value=tr('Verified') if record.get('verified') is not False else status_text('unconfirmed')))
    if record.get('fingerprint'):
        fields.append(tr('Fingerprint: {value}', value=record['fingerprint']))
    # Qt tooltips auto-detect rich text. Escape all remotely supplied fields.
    return '<qt>' + html.escape('\n'.join(fields)).replace('\n', '<br/>') + '</qt>'


class PeerRoster(QWidget):
    selected = Signal(object)

    def __init__(self, *, selectable=False, rows=10, stretch=False, parent=None):
        """Initialize Peer Roster state and its owned resources."""
        super().__init__(parent)
        self.selectable = selectable
        self.rows = rows
        self.stretch = stretch
        self.records = []
        self.selected_peer = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr('Name, ID or MAC'))
        self.filter.setClearButtonEnabled(True)
        self.filter.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.filter.textChanged.connect(self._filter)
        layout.addWidget(self.filter)
        self.list = DeviceList() if selectable else QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setSpacing(0)
        self.list.setStyleSheet('QListWidget::item { padding: 3px 5px; }')
        self.list.setAccessibleName(tr('Bitchat participants'))
        if selectable:
            self.list.choiceChanged.connect(self._choose)
        self.empty_hint = list_hint(self.list, tr('Waiting for nearby participants'))
        layout.addWidget(self.list, 1)
        self._fit()

    def _fit(self):
        """Fit the current state for Peer Roster."""
        row_height = max(self.list.sizeHintForRow(0), self.list.fontMetrics().height() + 8, 24)
        if self.stretch:
            self.list.setMinimumHeight(6 * row_height + 2 * self.list.frameWidth())
            self.list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            self.list.setFixedHeight(self.rows * row_height + 2 * self.list.frameWidth())

    def set_records(self, records):
        """Update records and synchronize dependent Peer Roster state."""
        position = self.list.verticalScrollBar().value()
        selected = self.selected_peer
        if self.selectable:
            row = self.list.chosen_row()
            if 0 <= row < len(self.records):
                selected = peer_key(self.records[row])
        self.records = [dict(record) for record in records if is_named_peer(record)]
        self.list.blockSignals(True)
        try:
            self.list.clear()
            for record in self.records:
                label, tooltip = peer_label(record), peer_tooltip(record)
                item = self.list.add_device(label, tooltip) if self.selectable else QListWidgetItem(label)
                if not self.selectable:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                    item.setToolTip(tooltip)
                    self.list.addItem(item)
                elif record.get('verified') is False:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                item.setData(Qt.ItemDataRole.UserRole, peer_key(record))
                state = record.get('state', 'offline')
                item.setForeground(QColor(theme_color(self, WARN if record.get('forwarding_blocked') else OK if state == 'online' else WARN if state == 'connecting' else MUTED)))
            if self.selectable:
                index = next((i for i, record in enumerate(self.records)
                              if peer_key(record) == selected and record.get('verified') is not False), -1)
                self.list.choose(index)
                self.selected_peer = selected if index >= 0 else None
        finally:
            self.list.blockSignals(False)
        self._fit()
        self._filter()
        self.list.verticalScrollBar().setValue(position)

    def set_selected(self, peer):
        """Update selected and synchronize dependent Peer Roster state."""
        self.selected_peer = peer
        if self.selectable:
            index = next((i for i, record in enumerate(self.records)
                          if peer_key(record) == peer and record.get('verified') is not False), -1)
            self.list.choose(index)

    def _choose(self, row):
        """Choose the current state for Peer Roster."""
        record = self.records[row] if 0 <= row < len(self.records) else None
        self.selected_peer = peer_key(record) if record and record.get('verified') is not False else None
        if record and self.selected_peer is None:
            self.list.choose(-1)
        self.selected.emit(self.selected_peer)

    def _filter(self, *_args):
        """Filter the current state for Peer Roster."""
        query = self.filter.text().strip().casefold()
        for index, record in enumerate(self.records):
            text = ' '.join(str(record.get(key) or '') for key in ('nickname', 'name', 'peer', 'address', 'target'))
            self.list.setRowHidden(index, bool(query and query not in text.casefold()))

    def clear(self):
        """Discard retained Peer Roster state for this lifecycle."""
        self.selected_peer = None
        self.records.clear()
        self.list.clear()
        self.filter.clear()
