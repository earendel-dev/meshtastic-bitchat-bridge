"""Radio selection, shared Bitchat neighbors and relay configuration."""

from __future__ import annotations

from gui.themes import set_tone

from typing import List, Optional

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget,
                               QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget, QGroupBox)

import bridge

from i18n import tr
from wifi_security import wifi_warning

# Names that come from the radio or from a phone are data: see safe_text.
import safe_text
from peer_snapshot import is_named_peer
from ..core import events as ev
from ..widgets import MUTED, OK, WARN
from ..widgets.device_list import DeviceList
from ..widgets.peer_roster import PeerRoster
from ..status_text import status_text
from ..widgets.dialogs import confirm_once
from .base import Page
from .session_bridge import EngineSession
from .bridge_settings import BridgeSettingsPage, PolicyComboBox

# A device found by a search has its label; a typed address may only have a
# kind («tcp», «serial», «ble»), so the kind is spelled out for a beginner.
KIND_WORDS = {"tcp": "Wi-Fi", "wifi": "Wi-Fi", "serial": "USB",
              "ble": "Bluetooth", "bitchat": "Bitchat"}
# Keep small result sets visible without reserving empty rows.
LIST_MAX_ROWS = 4
PART_STYLE = ("QFrame#Panel { background: transparent; border: none; } "
              "")
CHAT_REFRESH_MS = 12000   # how often the open chat list asks the radio again


def phone_summary(phone: dict) -> str:
    """One line about a found phone; the text never includes a message."""
    name = safe_text.plain(phone.get("nickname") or phone.get("name"),
                           limit=40) or "Bitchat"
    parts = [name]
    if phone.get('connection') == 'tor':
        parts.append('Tor')
    peer = phone.get("peer") or ""
    if peer:
        parts.append(f"@{safe_text.plain(peer, limit=8)}")
    fingerprint = phone.get("fingerprint") or ""
    if fingerprint:
        parts.append(safe_text.plain(fingerprint.split("-")[0], limit=24))
    rssi = phone.get("rssi")
    if rssi:
        parts.append(f"{int(rssi)} dBm")
    if phone.get("fingerprint") and not phone.get("verified", True):
        # Found by the service data of an earlier search: the id is known,
        # the signature will be checked when the link opens.
        parts.append(tr('unchecked'))
    return " — ".join(part for part in parts if part)


def phone_details(phone: dict) -> str:
    """Everything the console shows before binding, as a dialog text."""
    return bridge.describe_phone(phone).strip()


def _wrap(label: QLabel) -> QLabel:
    """Wrap labels without interpreting endpoint and peer names as markup."""
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored,
                        QSizePolicy.Policy.Preferred)
    return label


def _compact(button: QPushButton) -> QPushButton:
    """Compact the current state for radio."""
    button.setMinimumWidth(38)
    button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    return button


def _bare(part: Page) -> Page:
    """An old page, embedded: no own title, no own card background."""
    part.head.hide()
    if part.sub is not None:
        part.sub.hide()
    part.setStyleSheet(PART_STYLE)
    part.setAutoFillBackground(False)
    part.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
    return part





class SearchLine(QWidget):
    """Compact activity indicator; successful results speak for themselves."""

    def __init__(self, title: str, parent: Optional[QWidget] = None):
        """Initialize Search Line state and its owned resources."""
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.title = QLabel(title)
        self.title.setStyleSheet('font-weight: 600;')
        self.value = QLabel('')
        self.value.setTextFormat(Qt.TextFormat.PlainText)
        self.value.setWordWrap(True)
        self.value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.title)
        layout.addWidget(self.value, 1)
        self._frame = 0
        self._animation = QTimer(self)
        self._animation.setInterval(300)
        self._animation.timeout.connect(self._advance)

    def _advance(self):
        """Advance the current state for Search Line."""
        frames = ('● · ·', '· ● ·', '· · ●')
        self.value.setText(frames[self._frame])
        self._frame = (self._frame + 1) % len(frames)

    def wait(self) -> None:
        """Start the search animation without adding explanatory status prose."""
        self._frame = 0
        set_tone(self.value, WARN)
        self._advance()
        self._animation.start()
        self.show()

    def done(self, text: str = '', level: str = MUTED) -> None:
        """Complete the Search Line worker step on its owning execution context."""
        self._animation.stop()
        self.value.setText(text)
        set_tone(self.value, level)
        self.setVisible(bool(text))

    @property
    def running(self) -> bool:
        """Report whether the bounded search indicator is animating."""
        return self._animation.isActive()

    @property
    def text(self) -> str:
        """Return the visible search-result text."""
        return self.value.text()


class RadioPage(Page):
    dashboardResult = Signal(object)
    dashboardSaveResult = Signal(str)
    """Radio, its channel, the phone, and the Mesh-side settings under them."""

    title = 'Meshtastic'
    subtitle = ''

    # Emitted when the owner moves the chat selector to another row; the
    # window then makes sure the question made sense for this radio.
    chat_picked = Signal(object)
    # Anything that changes whether the bridge can start: the window's
    # button listens to this one signal.
    choices = Signal()
    # The big start button of the last step asks the window to start.

    def __init__(self, session: Optional[EngineSession],
                 parent: Optional[QWidget] = None):
        """Initialize Radio Page state and its owned resources."""
        super().__init__(session, parent)
        self.head.hide()
        self.body.setSpacing(6)
        self.layout().setContentsMargins(12, 10, 12, 10)
        self.transport: Optional[dict] = None
        self.chat: Optional[dict] = None
        self.phone: Optional[dict] = None
        self._phone_confirmed = False
        self._confirmed_phones = set()
        self.finder = None           # gui.core.search.DeviceSearch
        self.config_path = "MeshBridge.config"
        self._radio_items: List[dict] = []
        self._node_items: List[dict] = []
        self._phone_items: List[dict] = []
        # Every phone found this session, by peer id: a later search that
        # does not hear a phone again must not make it disappear.
        self._known_phones: dict = {}
        self._observed_phones = []
        self._refreshing_phones = False
        self._busy_now = False       # any search of this tab still runs
        self._radio_busy = False
        self._phone_busy = False
        self._chats_busy = False
        self._quiet_chats = 0        # reads nobody asked for, one by one
        self._running = False
        self._started = False        # the start button was pressed once

        # The steps below are numbered headings; no extra progress strip:
        # the status line and the enabled buttons already say where the
        # setup stands.

        # ------------------------------------------------- 1. radio
        self.body.addWidget(self._heading(tr('1. Radio')))
        self.radio_search_row = QHBoxLayout()
        self.radio_search_row.setSpacing(6)
        self.btn_ble = _compact(QPushButton("BT"))
        self.btn_ble.setToolTip(tr('Find Meshtastic over Bluetooth'))
        self.btn_ble.clicked.connect(lambda: self._search_radio("ble"))
        self.btn_usb = _compact(QPushButton("COM"))
        self.btn_usb.setToolTip(tr('COM port list'))
        self.btn_usb.clicked.connect(lambda: self._search_radio("serial"))
        self.btn_wifi = _compact(QPushButton("Wi-Fi"))
        self.btn_wifi.setToolTip(tr('Find the radio over Wi-Fi'))
        self.btn_wifi.clicked.connect(lambda: self._search_radio("wifi"))
        for button in (self.btn_ble, self.btn_usb, self.btn_wifi):
            button.setStyleSheet("QPushButton { min-height: 30px; max-height: 30px; padding: 0 8px; }")
            button.setFixedHeight(32)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            self.radio_search_row.addWidget(button, 1)
        self.body.addLayout(self.radio_search_row)
        self.body.addWidget(wifi_warning(tr))
        self.line_radio = SearchLine(tr('Search'))
        self.line_radio.done()
        self.body.addWidget(self.line_radio)

        self.radio_list = DeviceList()
        self._fit_list(self.radio_list)
        self.radio_list.setSizePolicy(QSizePolicy.Policy.Preferred,
                                      QSizePolicy.Policy.Fixed)
        self.radio_list.choiceChanged.connect(self._radio_checked)
        self.radio_list.hide()       # shown only when the search finds more
        self.body.addWidget(self.radio_list)
        outer_body = self.body
        self.private_group = QGroupBox(tr('Private Bridge'))
        private_group_layout = QVBoxLayout(self.private_group)
        self.private_fields = QWidget()
        private_layout = QVBoxLayout(self.private_fields)
        private_layout.setContentsMargins(0, 0, 0, 0)
        private_group_layout.addWidget(self.private_fields)
        self.body = private_layout
        # ------------------------------------------------- 2. channel
        self.body.addWidget(self._heading(tr('2. Meshtastic recipient')))
        self.row_load = QHBoxLayout()
        self.row_load.setSpacing(6)
        self.btn_chats = _compact(QPushButton(tr('Read nodes')))
        self.btn_chats.setToolTip(tr('Read nodes'))
        self.btn_chats.clicked.connect(self._load_chats)
        self.row_load.addWidget(self.btn_chats)
        self.body.addLayout(self.row_load)
        # A radio hears a thousand nodes; nobody scrolls through them.  The
        # filter shortens the very same list as the owner types.
        self.chat_filter = QLineEdit()
        self.chat_filter.setPlaceholderText(tr('Name or ID'))
        self.chat_filter.setClearButtonEnabled(True)
        self.chat_filter.textChanged.connect(lambda _t: self._apply_filter())
        self.chat_filter.returnPressed.connect(self._use_first_match)
        self.chat_filter.hide()      # with the list, after the radio answers
        self.body.addWidget(self.chat_filter)
        self.node_picker = PolicyComboBox()
        self.node_picker.setPlaceholderText(tr('Select recipient'))
        self.node_picker.setMaxVisibleItems(10)
        self.node_picker.setMinimumContentsLength(12)
        self.node_picker.setSizeAdjustPolicy(PolicyComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.node_picker.activated.connect(lambda _index: self._use_selected_chat())
        self.node_picker.hide()
        self.body.addWidget(self.node_picker)
        self.chat_count = _wrap(QLabel(""))
        self.chat_count.setObjectName("Muted")
        self.chat_count.hide()
        self.body.addWidget(self.chat_count)
        self.line_chats = SearchLine(tr('Search'))
        self.line_chats.done()
        self.body.addWidget(self.line_chats)
        self.check_value = _wrap(QLabel(""))
        self.check_value.setObjectName("Muted")
        self.check_value.hide()      # stays hidden until the radio answers
        self.body.addWidget(self.check_value)

        # ------------------------------------------------- 3. phone
        self.body.addWidget(self._heading(tr('3. Bitchat phone')))
        self.line_phone = SearchLine(tr('Search'))
        self.line_phone.done()
        self.body.addWidget(self.line_phone)
        self.phone_roster = PeerRoster(selectable=True, rows=5)
        self.phone_list = self.phone_roster.list
        self.phone_list.choiceChanged.connect(self._phone_checked)
        self.body.addWidget(self.phone_roster)

        # ------------------------------------------------- 4. sync
        # Everything about the radio lives here: what to forward, the
        # schedule, what is bound.  Each block opens on its own press.
        self.body.addWidget(self._heading(tr('4. Bridge settings')))
        self.sync = BridgeSettingsPage(session)
        self.sync.setStyleSheet(PART_STYLE)
        self.body.addWidget(self.sync)
        self.sync.settingsChanged.connect(self._sync_summary)
        self.sync.transport = lambda: self.transport
        private_group_layout.insertWidget(0, self.sync.private_switch)
        self.body = outer_body
        self.body.addWidget(self.private_group)
        self.body.addWidget(self.sync.public)
        self._sync_summary()

        # ------------------------------------------------- 5. summary and start
        # The step has no button of its own: start and stop live in the
        # window's header.  The step lists the choice and says whether the
        # bridge can start.
        self.body.addWidget(self._heading(tr('5. Ready to start')))
        self.ready_value = _wrap(QLabel(""))
        self.body.addWidget(self.ready_value)
        self.ready_light = QLabel("")
        self.ready_light.setWordWrap(True)
        self.ready_light.setSizePolicy(QSizePolicy.Policy.Ignored,
                                       QSizePolicy.Policy.Preferred)
        self.body.addWidget(self.ready_light)
        self.status = _wrap(QLabel(""))
        self.status.setObjectName("Muted")
        self.body.addWidget(self.status)

        # The chat list stays fresh while it is open: a node that answers
        # later (a "hellenbeck", a DM chat) appears without a new press.
        self._chat_timer = QTimer(self)
        self._chat_timer.setInterval(CHAT_REFRESH_MS)
        self._chat_timer.timeout.connect(self._refresh_chats)

        self._refresh_ready()
        self._idle()
        self._build_dashboard()

    def _build_dashboard(self):
        """Compose approved node/route/status cards around the existing session widgets."""
        from gui.bridge_dashboard import BridgeDashboard, park_contents, detach_public_channel
        self.private_fields.setObjectName('CardContent')
        self.sync.setObjectName('CardContent')
        self._legacy = QWidget(self)
        self._legacy.hide()
        park_contents(self.body, self._legacy)
        park_contents(self.private_fields.layout(), self._legacy)
        self.private_fields.layout().addWidget(self.line_phone)
        self.private_fields.layout().addWidget(self.phone_roster)
        self.private_fields.layout().addWidget(self.sync)
        for control in (self.line_phone, self.phone_roster, self.sync, self.private_fields, self.private_group, self.sync.public):
            control.show()
        self.sync.private_switch.setAccessibleName(self.sync.private_switch.text())
        self.sync.private_switch.setText('')
        self.sync.layout().itemAt(0).layout().setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        detach_public_channel(self.sync.public, self._legacy)
        runtime = getattr(self.session, 'session', None)
        value = getattr(getattr(runtime, 'cfg', None), 'autonomy', {})
        self.dashboard = BridgeDashboard('Bitchat', self.private_group, self.sync.public, value, tr)
        self.body.addWidget(self.dashboard)
        self.dashboardResult.connect(lambda data: self.dashboard.result(data[0], *data[1]))
        self.dashboardSaveResult.connect(lambda error: self.dashboard.links.setText(tr('Unable to save settings')) if error else None)
        self.dashboard.queryRequested.connect(self._dashboard_query)
        self.dashboard.activateRequested.connect(self._dashboard_activate)
        self.dashboard.changed.connect(self._dashboard_save)
        self.dashboard.changed.connect(lambda value: self._announce_choice())
        from PySide6.QtCore import QTimer
        self._dashboard_timer = QTimer(self)
        self._dashboard_timer.setInterval(1500)
        self._dashboard_timer.timeout.connect(self._dashboard_state)
        self._dashboard_timer.start()
        for node in self.dashboard.nodes.values():
            for control, kind in ((node.bt, 'ble'), (node.usb, 'serial'), (node.wifi, 'wifi')):
                control.clicked.connect(lambda checked=False, mode=kind: self._search_radio(mode))

    def _dashboard_query(self, role, selection, action, args):
        """Marshal worker-only SDK configuration results to the originating node card."""
        self._announce_choice()
        runtime = getattr(self.session, 'session', None)
        if runtime is None or not runtime.loop or not runtime.loop.is_running():
            self.dashboard.result(role, {}, 'Unavailable', selection)
            return
        future = runtime.call(runtime.radio_setup, selection, action, **args)
        if not future:
            self.dashboard.result(role, {}, 'Unavailable', selection)
            return
        def completed(result):
            """Use the page's Qt completion signal rather than touching widgets on the worker."""
            try:
                value = result.result(), ''
            except Exception:
                value = {}, 'Failed'
            try:
                self.dashboardResult.emit((role, (*value, selection)))
            except RuntimeError:
                pass
        future.add_done_callback(completed)

    def _dashboard_save(self, value):
        """Persist explicitly edited node profiles independently of administrator chat."""
        runtime = getattr(self.session, 'session', None)
        if runtime is None:
            return
        from copy import deepcopy
        if not runtime.loop or not runtime.loop.is_running():
            try:
                from bridge_supervision import settings
                value = settings(value)
                value['was_running'] = runtime.supervisor.value['was_running']
                value['resume_route'] = deepcopy(runtime.supervisor.value['resume_route'])
                if runtime.cfg.config_path and not runtime.cfg.privacy_mode:
                    config = bridge.load_config(runtime.cfg.config_path)
                    config['autonomy'] = value
                    bridge.save_config(runtime.cfg.config_path, config)
                runtime.cfg.autonomy = value
                runtime.supervisor.configure(value)
            except Exception:
                self.dashboardSaveResult.emit('Failed')
            return
        future = runtime.call(runtime.configure_supervision, deepcopy(value))
        def saved(result):
            """Report a protected-write failure without exposing content or paths."""
            try:
                result.result()
                error = ''
            except Exception:
                error = 'Failed'
            try:
                self.dashboardSaveResult.emit(error)
            except RuntimeError:
                pass
        future.add_done_callback(saved)

    def _dashboard_activate(self, role, profile):
        """Choose a checked node while stopped; leave old queues in their original scopes."""
        runtime = getattr(self.session, 'session', None)
        if self._running or self._started or getattr(runtime, '_resume_pending', False):
            return
        if runtime:
            from copy import deepcopy
            runtime.cfg.radio_expectation = deepcopy(profile)
        self.dashboard.apply_profile(role, profile)
        self._adopt_radio(profile['selection'])
        self.set_chat(dict(kind='dm', node=profile['peer']) if profile.get('peer') else None)
        self.sync.public._channel = profile.get('channel', -1)
        self.sync.public.update_choices(self.dashboard.nodes[role].state.get('channels', []))
        self._apply_enabled()
        self.sync._both_confirmed = False
        self._dashboard_save(self.dashboard.value)
        self._sync_summary()
        self._announce_choice()

    def _dashboard_state(self):
        """Read immutable worker snapshots only; never perform blocking IPC on Qt's thread."""
        runtime = getattr(self.session, 'session', None)
        if runtime is None:
            return
        state = dict(getattr(runtime, 'dashboard_state', {}))
        if not runtime.alive:
            state['connected'] = False
        if self.dashboard.sync_active_profile(runtime.cfg.radio_expectation, state, runtime.alive and runtime._radio_ready):
            self.show_applied_route(runtime.cfg, state)
        self.dashboard.update_state(state, runtime.supervisor.snapshot(),
            queued=state.get('private_queued', 0), public_queued=state.get('public_queued', 0),
            phone=bool(runtime.ble and runtime.ble.connected), running=runtime.alive,
            queue_state=dict(public_state=state.get('public_state', {})), restoring=getattr(runtime, '_resume_pending', False))
        self.sync.public.set_running(runtime.public_bridge.active and runtime.alive)

    def show_applied_route(self, cfg, state):
        """Mirror the restored engine choices into the visible controls and checked roster."""
        from PySide6.QtCore import QSignalBlocker
        with QSignalBlocker(self):
            self.set_transport(cfg.transport)
            self.set_chat(cfg.chat_target if cfg.private_enabled else None)
            self.sync.restore_settings(dict(version=2, private_enabled=cfg.private_enabled,
                direction=cfg.sync_direction, mode=cfg.sync_mode, interval=cfg.sync_interval,
                public=cfg.public_settings))
            self.sync.select_node(self.chat)
            self.sync.public.update_choices(state.get('channels', ()))
            if cfg.private_enabled and cfg.bitchat_peer:
                source = cfg.private_source or 'ble'
                phone = dict(peer=cfg.bitchat_peer, source=source, nickname=cfg.bitchat_nickname or cfg.bitchat_peer,
                             fingerprint=cfg.bitchat_fingerprint, signing_pub=cfg.bitchat_key, verified=True,
                             connection='tor' if source.startswith('tor:') else 'ble')
                phone = next((row for row in self._phone_items if self.phone_identity(row) == self.phone_identity(phone)
                              and row.get('source', 'ble') == source), phone)
                self.set_engine_phone(phone)
            elif not cfg.private_enabled:
                self.set_phone(None)
        self._refresh_ready()
        self._announce_choice()

    def _refresh_chats(self) -> None:
        """Ask the radio again for a list already on screen.

        The first read often answers with a partly filled node database:
        a quiet node, or a channel the radio adds a moment later, must show
        up by itself, as the console's menu does when it is opened again.
        """
        if self._started or self._running or not self.node_picker.isVisible() or self._chats_busy or self._phone_busy or self._radio_busy or getattr(self.finder, 'busy', False):
            return
        if self.finder is None or not self.transport:
            return
        self._chats_busy = True
        self._quiet_chats = 1        # its own answer must not rewrite lines
        self.finder.find_chats(self.transport, refresh=True)

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _heading(text: str) -> QLabel:
        """Add a compact numbered section heading to the bridge setup form."""
        label = QLabel(text)
        label.setObjectName("SectionTitle")
        label.setWordWrap(True)
        return label

    def _update_source_peers(self):
        """Update source peers for Radio Page."""
        core = getattr(self.session, 'session', None)
        state = getattr(core, '_last_client_state', None)
        self.sync.set_available_phones(list(state.peers) if state else self._phone_items)

    def attach(self, finder) -> None:
        """Point the page at the searcher that runs the searches."""
        self.finder = finder

    @staticmethod
    def _fit_list(widget: QListWidget, rows: int = 0, row_height: int = 0) -> None:
        """Fit the actual rows, with scrolling after four results."""
        widget.setSpacing(0)
        widget.setStyleSheet("QListWidget::item { padding: 4px 5px; }")
        widget.ensurePolished()
        if row_height <= 0:
            row_height = widget.sizeHintForRow(0)
        if row_height <= 0:
            metrics = widget.fontMetrics().height()
            row_height = metrics + 8
        span = max(1, min(rows, LIST_MAX_ROWS))
        total = span * row_height + 2 * widget.frameWidth()
        widget.setMinimumHeight(total)
        widget.setMaximumHeight(total)

    def _fit_lists(self) -> None:
        """Resize the discovered radio list after a search result."""
        self._fit_list(self.radio_list, len(self._radio_items))

    def _announce_choice(self) -> None:
        """Tell the window that the answer to ``can_start`` may have moved."""
        self.choices.emit()

    def set_session(self, session) -> None:
        """Update session and synchronize dependent Radio Page state."""
        super().set_session(session)
        self.sync.set_session(session)

    def set_transport(self, transport: Optional[dict]) -> None:
        """Update transport and synchronize dependent Radio Page state."""
        self.transport = dict(transport) if transport else None
        if hasattr(self, 'dashboard'):
            proof = self.dashboard.applied
            if proof and (not transport or self._transport_key(proof['selection']) != self._transport_key(transport)):
                self.dashboard.applied = None
            node = self.dashboard.nodes[self.dashboard.value['active']]
            if transport:
                node.add_devices([transport])
            node.endpoint.setCurrentIndex(node.endpoint_index(transport))
        self.radio_list.choose(next((i for i, item in enumerate(self._radio_items)
                                    if self.transport and self._transport_key(item) == self._transport_key(self.transport)), -1))
        self._announce_choice()
        self._refresh_ready()
        self._idle()

    def set_chat(self, chat: Optional[dict]) -> None:
        """Update chat and synchronize dependent Radio Page state."""
        self.chat = dict(chat) if chat and chat.get('kind') == 'dm' else None
        if hasattr(self, 'sync'):
            self.sync.select_node(self.chat)
        self._announce_choice()
        if self.chat and self.chat.get("kind") == "all":
            self.check_value.hide()
        self._render_choice()
        self._refresh_ready()
        self._idle()

    def show_check(self, text: str) -> None:
        """Show the radio's answer about the chosen chat."""
        self.check_value.setText(text or "")
        set_tone(self.check_value, MUTED)
        self.check_value.setVisible(bool(text))


    def _chat_text(self) -> str:
        """Format the selected radio conversation for the readiness summary."""
        chat = self.sync.selected_chat(self.chat)
        if not chat:
            return ""
        label = self._label_for(chat)
        return label or tr('node {node}', node=chat.get('node', ''))

    def route_readiness(self):
        """Evaluate complete routes from the currently available choices."""
        from bridge_readiness import evaluate
        self._update_route_targets()
        private = self.sync.private_switch.requested()
        public = self.sync.public
        core = getattr(self.session, 'session', None)
        applied, peer, channel = self._visible_targets()
        row = self.phone_list.chosen_row()
        checked = self._phone_items[row] if 0 <= row < len(self._phone_items) else None
        phone_selected = (checked is not None and self.phone is not None
                          and checked.get('source', 'ble') == self.phone.get('source', 'ble')
                          and self.phone_identity(checked) == self.phone_identity(self.phone))
        dashboard = getattr(self, 'dashboard', None)
        card = dashboard.nodes[dashboard.value['active']] if dashboard else None
        return evaluate('Bitchat', radio=bool(card and card.endpoint.currentData()), configured=applied, private=private,
            public=public.enabled.requested(), source=phone_selected, confirmed=self._phone_confirmed,
            recipient=peer, local=(dashboard.applied or {}).get('radio_id') if dashboard else None,
            blocked=bool(core and self.phone and core.ble and core.ble.bridge_blocked(self.phone.get('peer'))),
            public_source=public.source.currentData(), available_sources=[public.source.itemData(i) for i in range(public.source.count())],
            channel=channel, available_channels=[public.channel.itemData(i) for i in range(public.channel.count())],
            busy=self._busy_now or self._chats_busy or bool(self.finder and getattr(self.finder, 'busy', False)))

    def readiness_requirements(self):
        """Explain why none of the selected routes can start."""
        return self.route_readiness().missing

    def can_start(self) -> bool:
        """Use the same predicate consumed by the header and actual startup guard."""
        core = getattr(self.session, 'session', None)
        return (not self._started and not self._running and not getattr(core, '_resume_pending', False)
                and not self.readiness_requirements())

    def _on_choices_changed(self) -> None:
        """The chosen phone became confirmed: the bridge may start now.

        The phone gets its confirmation from the page itself (or from the
        start), which does not pass through the window's mirror; without
        this the header's "Start bridge" stayed grey after "Confirm".
        """
        self.set_run_hint(self.can_start())
        self._apply_enabled()

    def set_engine_phone(self, phone: Optional[dict]) -> None:
        """The engine has a phone (bound from the console or the config).

        The page counts it as the chosen one: a running bridge whose phone
        is bound must show a true "Ready", not "choose a phone".
        """
        if phone and phone.get("peer"):
            self._confirmed_phones.add(self.phone_identity(phone))
            self.set_phone(phone)
            self._phone_confirmed = True
            self._refresh_ready()
            self._apply_enabled()

    def set_run_hint(self, ready: bool) -> None:
        """Step 5: the list of what is chosen and how to start.

        There is no button here — "Start bridge" and "Stop bridge"
        sit at the top of the window, as in the console's menu.  The step
        shows the choice, so a beginner can check it before pressing them.
        """
        chosen = [(tr('Radio'), self._chosen_radio()),
                  (tr('Chat'), self._chat_text() or status_text('conversation')),
                  (tr('Phone'), self._chosen_phone())]
        self.ready_value.setText("\n".join(
            f"{title}: {text}" for title, text in chosen))
        set_tone(self.ready_value, MUTED)
        if self._running:
            linked = self.sync._links['radio'] and self.sync._links['phone']
            hint, color = status_text('running' if linked else 'connecting'), OK if linked else WARN
        elif self._started:
            hint, color = status_text('connecting'), WARN
        else:
            hint, color = status_text('ready' if ready else 'not_ready'), OK if ready else MUTED
        self.ready_light.setText(hint)
        set_tone(self.ready_light, color)

    def _chosen_phone(self) -> str:
        """What step 5 says about the phone: the same words as under the list."""
        return phone_summary(self.phone) if self.phone else status_text('phone')

    def _chosen_radio(self) -> str:
        """Format the selected transport or its concise missing-selection status."""
        if not self.transport:
            return status_text('radio')
        kind = (self.transport or {}).get("kind") or ""
        label = ((self.transport or {}).get("label")
                 or f"{KIND_WORDS.get(kind, kind)} "
                    f"{(self.transport or {}).get('target')}")
        return label or status_text('radio')

    def _refresh_ready(self) -> None:
        """Refresh ready for Radio Page."""
        self._apply_enabled()
        self.set_run_hint(self.can_start())
        self.status.clear()

    def _visible_targets(self):
        """Do not let hidden route fields disagree with the chosen radio card."""
        if not hasattr(self, 'dashboard') or not self.transport:
            return False, None, None
        applied, peer, channel = self.dashboard.route_targets()
        proof = self.dashboard.applied or {}
        if not applied or self._transport_key(proof['selection']) != self._transport_key(self.transport):
            return False, None, None
        if peer != (self.sync.selected_chat() or {}).get('node'):
            peer = None
        if channel != self.sync.public.channel.currentData():
            channel = None
        return True, peer, channel

    def _update_route_targets(self):
        """Enable source selectors only for an applied, visible Meshtastic destination."""
        _, peer, channel = self._visible_targets()
        self.sync.set_target_available(peer is not None)
        self.sync.public.set_target_available(channel is not None)

    def _apply_enabled(self) -> None:
        """Apply enabled for Radio Page."""
        free = not self._busy_now
        # Each search has its own button: a phone scan never holds the radio
        # search, and the other way round.
        self.radio_list.setEnabled(not self._started and not self._radio_busy)
        self._update_route_targets()
        private = self.sync.private_switch.isChecked()
        self.private_fields.setEnabled(private)
        runtime = getattr(self.session, 'session', None)
        private_running = self._started and bool(getattr(getattr(runtime, 'mesh', None), 'private_mode_enabled', self._started))
        self.phone_list.setEnabled(private and not private_running and not self._phone_busy)
        self.btn_wifi.setEnabled(not self._started and not self._radio_busy)
        self.btn_ble.setEnabled(not self._started and not self._radio_busy)
        self.btn_usb.setEnabled(not self._started and not self._radio_busy)
        self.btn_chats.setEnabled(not private_running and free and bool(self.transport))
        self.node_picker.setEnabled(not private_running and free)
        self.chat_filter.setEnabled(private and not private_running and free)
        # The start button lives in the window's header: it asks
        # can_start() itself and hears about every change via `choices`.

    # ------------------------------------------------- engine state (window)
    @property
    def is_busy(self) -> bool:
        """True while a search runs."""
        return self._busy_now

    def set_engine_state(self, name: str) -> None:
        """The window's start/stop state; the page mirrors it."""
        self._running = name == "running"
        self._started = name in ("running", "starting", "stopping")
        if self._started:
            self._chat_timer.stop()
            if self.finder is not None:
                self.finder.cancel_queued("refresh")
        if name in ("running", "stopped") and not (self._radio_busy or self._phone_busy):
            self._busy_now = False
        if name == "stopped":
            # The engine is gone: searches that were held back by a start
            # are free again.
            self._busy_now = False
        self.sync.on_core_state(name)
        self._refresh_ready()
        self._apply_enabled()

    def prompt_for_engine(self, bridge_session) -> str:
        """The line under the steps while the bridge runs.

        The engine's configuration is the truth: the window may start the
        bridge on the phone confirmed here, so the page's own ``phone`` is
        not asked — what the engine will actually bind is.
        """
        return status_text('running' if all(self.sync._links.values()) else 'connecting')

    @staticmethod
    def prompt_when_stopped() -> str:
        """What the page says under the steps while no bridge runs.

        The page keeps its own line there ("Start with a radio search", "A
        radio is chosen..."), which is the useful one before a start; a
        generic "bridge stopped" would erase it twice a second.
        """
        return ""

    def show_prompt(self, text: str) -> None:
        """Display the current bridge readiness message in the setup form."""
        if not text:
            return
        if not self._running and self._started:
            return                      # a start in progress: keep its word
        self.status.clear()  # Readiness and the window header already show the current state.

    def show_start(self, text: str = "") -> None:
        """The window took the start and handed it to the engine."""
        if text:
            self.status.setText(text)
            set_tone(self.status, WARN)

    def _busy(self, text: str) -> None:
        """Report the current busy condition for Radio Page."""
        self._busy_now = True
        self._apply_enabled()
        self.status.clear()
        self._announce_choice()

    def _search_over(self) -> None:
        """One search ended; "searching…" in the status only while one runs."""
        if self._radio_busy or self._phone_busy:
            return
        self._busy_now = False

    def _idle(self, text: str = "", level: str = MUTED) -> None:
        """Restore idle setup controls after a device operation."""
        self._apply_enabled()
        if text:
            self.status.setText(text)
            set_tone(self.status, level)
        self._announce_choice()

    def _done(self, text: str = "", level: str = MUTED) -> None:
        """Finish the current setup operation and refresh enabled controls."""
        self._busy_now = False
        self.status.setText(text)
        set_tone(self.status, level)
        self._apply_enabled()
        # A finished search may have freed the radio and the chat: the
        # window's "Start bridge" must hear about it.
        self._announce_choice()

    # -------------------------------------------------------------- radio
    def _search_radio(self, kind: str) -> None:
        """Search radio for Radio Page."""
        if self.finder is None:
            self.line_radio.done(tr('search is unavailable'), WARN)
            self._done(tr('Device search is unavailable.'), WARN)
            return
        self._radio_checked(-1)
        self.radio_list.clear()
        self.radio_list.hide()
        self._radio_items = []
        self._radio_busy = True
        self._busy_now = True
        self.line_radio.wait()
        self._busy('')
        self._apply_enabled()
        self.finder.find_radios(kind)

    def on_radios(self, devices: list, where: str = "", *, partial=False) -> None:
        """Handle radios events for Radio Page."""
        if hasattr(self, 'dashboard'):
            self.dashboard.add_devices(devices)
        if not partial:
            self._radio_busy = False
            self._search_over()
        from radio_ownership import merge_selections
        self._radio_items = merge_selections(devices)
        self.radio_list.blockSignals(True)
        try:
            self.radio_list.clear()
            for device in self._radio_items:
                self.radio_list.add_device(device.get('label') or str(device))
            chosen = next((i for i, d in enumerate(self._radio_items)
                           if self.transport and self._transport_key(d) == self._transport_key(self.transport)), -1)
            self.radio_list.choose(chosen)
        finally:
            self.radio_list.blockSignals(False)
        self._fit_lists()
        if partial:
            self.radio_list.setVisible(bool(self._radio_items))
            return
        if not self._radio_items:
            self.radio_list.hide()
            self.line_radio.done(tr('nothing was found'), WARN)
            self._done()
            return
        # Discovery never chooses a device on the owner's behalf.
        self.radio_list.show()
        self.line_radio.done()
        self._done()

    def on_radios_partial(self, devices: list, where: str = '') -> None:
        """Show DNS-SD results without choosing a radio or ending the scan."""
        self.on_radios(devices, where, partial=True)

    def on_radios_failed(self, text: str, where: str = "") -> None:
        """Handle radios failed events for Radio Page."""
        self._radio_busy = False
        self._search_over()
        if isinstance(text, tuple) and len(text) == 2:
            text, where = text
        self.line_radio.done(text, WARN)
        self._done(text, WARN)

    @staticmethod
    def _transport_key(transport):
        """Normalize a radio endpoint independently of its display label."""
        kind = transport.get('kind')
        return (kind, str(transport.get('target', '')).casefold(),
                int(transport.get('port') or 4403) if kind == 'tcp' else None)

    def _sync_summary(self):
        """Refresh bridge readiness after synchronization preferences change."""
        if hasattr(self, 'ready_light'):
            self._refresh_ready()
            self._announce_choice()

    def _radio_checked(self, row):
        """Apply an explicit checked radio selection without auto-selecting discoveries."""
        if self._started:
            return
        if row < 0:
            self.set_chat(None)
            self.set_transport(None)
            self._chat_timer.stop()
            self._node_items = []
            self.node_picker.clear()
            self.node_picker.hide()
            self.chat_filter.hide()
            self.line_chats.done()
        else:
            self._hold_radio(row)

    def _phone_checked(self, row):
        """Confirm the selected cryptographic phone identity once for this session."""
        if self._started:
            return
        if not 0 <= row < len(self._phone_items):
            self.forget_phone()
            return
        previous = dict(self.phone) if self.phone else None
        confirmed = self._phone_confirmed
        if not self.confirm_phone(self._phone_items[row]):
            self.set_phone(previous)
            self._phone_confirmed = confirmed
            self._refresh_ready()
            self._announce_choice()

    def _use_selected_radio(self) -> None:
        """Adopt the explicitly selected radio and request its chat list."""
        row = self.radio_list.chosen_row()
        if not (0 <= row < len(self._radio_items)):
            self._done(tr('Find the radio first.'), WARN)
            return
        self._hold_radio(row)

    def _hold_radio(self, row: int) -> None:
        """A row of the found list picked: it becomes the chosen radio.

        The list is the search's answer, not a menu that disappears: the
        other radios stay where they are, so a second one is still there
        after the first was chosen.  The row is highlighted by the list.
        """
        if not (0 <= row < len(self._radio_items)):
            return
        device = self._radio_items[row]
        if self.transport and self._transport_key(self.transport) == self._transport_key(device):
            self._done(tr('The radio is chosen. Next the channel — and start.'), OK)
            return
        self._adopt_radio(device)

    def _adopt_radio(self, transport: dict) -> None:
        # A radio picked by hand (typed) has no row of its own: the found
        # list belongs to the last search and is left alone otherwise.
        """Replace the staged transport and invalidate incompatible chat choices."""
        if not any(self._transport_key(item) == self._transport_key(transport)
                   for item in self._radio_items):
            self._radio_items.append(dict(transport))
            self.radio_list.add_device(transport.get('label') or str(transport.get('target', '')))
            self.radio_list.show()
            self._fit_lists()
        # A channel chosen on another radio means nothing on this one, and
        # its chat list is gone with it: the choice starts again.
        if self.chat or self._node_items:
            self.set_chat(None)
            self._node_items = []
            self.node_picker.clear()
            self.node_picker.hide()
            self._fit_lists()
            self.chat_filter.clear()
            self.chat_filter.hide()
            self.line_chats.done()
        self.set_transport(transport)
        # Device choices are persisted through the shared protected configuration.
        bridge.save_transport(self.config_path, transport)
        self._done(tr('The radio is chosen. Next the channel — and start.'), OK)


    # --------------------------------------------------------------- chat
    def _load_chats(self) -> None:
        """Load chats for Radio Page."""
        if self.finder is None or not self.transport:
            self._done(tr('Choose the radio first.'), WARN)
            return
        self._chats_busy = True
        self._quiet_chats = 0
        self.line_chats.wait()
        self._busy(tr('Reading channels and nodes from the radio…'))
        self.finder.find_chats(self.transport)

    def on_chats(self, entries: list, nodes: list) -> None:
        """List explicit unicast node candidates; channel results never become bridge choices."""
        self._node_items = list(nodes)
        self.sync.set_mesh_nodes(self._node_items)
        self._chats_busy = False
        quiet = self._quiet_chats > 0
        if quiet:
            self._quiet_chats -= 1
        if not quiet:
            self._search_over()

        rows = []
        for node in self._node_items:
            label = safe_text.plain(node.get("label"), limit=64) or \
                tr('node {node}', node=node.get('target'))
            target = node.get('target') or {}
            if target.get('kind') == 'dm' and type(target.get('node')) is int and 0 < target['node'] < 0xffffffff:
                rows.append((label, target))

        self.node_picker.blockSignals(True)
        try:
            self.node_picker.clear()
            for label, target in rows:
                self.node_picker.addItem(label, dict(target))
        finally:
            self.node_picker.blockSignals(False)

        # The list itself already carries the names: the summary line keeps
        # the chosen one, so a rename on the radio shows up right there.
        self._labels = {self._key(target): label for label, target in rows}
        self.sync.select_node(self.chat)
        self._render_choice()

        self.line_chats.done()
        self.node_picker.show()
        self.chat_filter.show()
        self._fit_lists()
        self._apply_filter()
        if self.chat and self.chat.get("kind") == "all":
            self.check_value.hide()
        self._chat_timer.start()
        if not quiet:
            self._done()
        self._apply_enabled()
        self._announce_choice()

    def on_chats_failed(self, text: str) -> None:
        """Handle chats failed events for Radio Page."""
        self._chats_busy = False
        quiet = self._quiet_chats > 0
        self._quiet_chats = max(0, self._quiet_chats - 1)
        if not quiet:
            self._search_over()
            self.line_chats.done(text, WARN)
            self._done(text, WARN)


    # ------------------------------------------------------------- filter
    def _apply_filter(self) -> None:
        """Filter the dropdown by name or numeric/hex ID without choosing another node."""
        asked = self.chat_filter.text().strip().casefold()
        for row in range(self.node_picker.count()):
            target = self.node_picker.itemData(row) or {}
            node = target.get('node')
            text = f'{self.node_picker.itemText(row)} {node} {node:08x}'.casefold()
            self.node_picker.view().setRowHidden(row, bool(asked and asked not in text))
        self.chat_count.hide()

    def _use_first_match(self) -> None:
        """Treat Enter as an explicit selection of the first matching recipient."""
        for row in range(self.node_picker.count()):
            if not self.node_picker.view().isRowHidden(row):
                self.node_picker.setCurrentIndex(row)
                self._use_selected_chat()
                return

    def _render_choice(self) -> None:
        """Restore a recipient by immutable node ID rather than display label or position."""
        wanted = self._key(self.chat) if self.chat else None
        index = next((row for row in range(self.node_picker.count())
                      if wanted is not None and self._key(self.node_picker.itemData(row)) == wanted), -1)
        self.node_picker.blockSignals(True)
        self.node_picker.setCurrentIndex(index)
        self.node_picker.blockSignals(False)

    @staticmethod
    def _key(target: Optional[dict]):
        """Build a stable comparison key for the selected channel or peer route."""
        target = target or {}
        return (target.get("kind"),
                int(target.get("index", 0))
                if target.get("kind") == "channel" else 0,
                target.get("node"))

    def _label_for(self, target: Optional[dict]) -> str:
        """Find the current display label for the selected radio conversation."""
        labels = getattr(self, "_labels", {})
        return labels.get(self._key(target), "") if labels else ""

    def _use_selected_chat(self) -> None:
        """Apply only the recipient explicitly activated in the popup or search field."""
        target = self.node_picker.currentData()
        if not target or target.get('kind') != 'dm':
            return
        self.set_chat(target)
        self.chat_picked.emit(dict(target))

    def on_failed(self, text: str) -> None:
        """The searcher's error channel, routed here by the window."""
        if self._phone_busy:
            self._phone_busy = False
            self._search_over()
            self.line_phone.done(text, WARN)
        if self._chats_busy:
            self._chats_busy = False
            self._search_over()
            self.line_chats.done(text, WARN)
        self._done(text, WARN)

    # -------------------------------------------------------------- phone
    def _scan_phones(self) -> None:
        """Look for Bitchat phones beside the radio; never bind one."""
        if self.finder is None:
            self.line_phone.done(tr('search is unavailable'), WARN)
            self._done(tr('Phone search is unavailable.'), WARN)
            return
        if self._phone_busy:
            return
        self._phone_busy = True
        self._busy_now = True
        self.line_phone.wait()
        self._busy('')
        self._apply_enabled()
        # Ten seconds of listening and several questions to a silent phone:
        # the first press used to find nothing while the same phones showed
        # up on the third one.
        self.finder.find_phones(10.0)

    @staticmethod
    def _phone_available(phone):
        """Filter out offline cache entries and Tor sources without a usable route."""
        if phone.get('connection') == 'tor' or phone.get('source', '').startswith('tor:'):
            return phone.get('route_available') is True
        return phone.get('state') in (None, 'online', 'connecting', 'detected')

    def _merge_phones(self, found: list) -> None:
        """Retain offline identities for Contacts while offering live bridge candidates."""
        runtime = getattr(self.session, 'session', None)
        policy = bridge.RelayBlocklist(getattr(getattr(runtime, 'cfg', None), 'relay_blocklist', ()))
        self._observed_phones = [dict(phone) for phone in found if is_named_peer(phone)]
        self._phone_items = [phone for phone in self._observed_phones if self._phone_available(phone)]
        for phone in self._observed_phones:
            phone.pop('forwarding_blocked', None)
            if policy.blocked(phone.get('peer'), phone.get('signing_pub'),
                    [phone.get('address'), phone.get('target')]):
                phone['forwarding_blocked'] = True
        self._known_phones = {p.get('peer') or p.get('target'): p for p in self._observed_phones
                              if p.get('verified') is not False}

    def on_phones(self, phones: list) -> None:
        """Handle phones events for Radio Page."""
        self._phone_busy = False
        self._search_over()
        self._merge_phones(list(phones))
        self.phone_roster.set_records([dict(row, _roster_key=row['source']) if row.get('connection') == 'tor' else row
            for row in self._phone_items])
        public = self.sync.public
        public.update_choices(forums=[dict(id='public', name=tr('Public Chat'))] +
            [dict(id=row['source'], name=phone_summary(row)) for row in self._phone_items if row.get('connection') == 'tor'])
        self._fit_lists()
        self._update_source_peers()
        selected = next((i for i, p in enumerate(self._phone_items)
                         if self.phone and p.get('peer') == self.phone.get('peer')
                         and p.get('source', 'ble') == self.phone.get('source', 'ble')
                         and p.get('signing_pub') == self.phone.get('signing_pub')), -1)
        self.phone_list.choose(selected)
        self._refreshing_phones = True
        try:
            self.set_phone(self._phone_items[selected] if selected >= 0 else self.phone)
        finally:
            self._refreshing_phones = False
        self._update_source_peers()
        self.line_phone.done()
        self._done()
        self._apply_enabled()

    phone_identity = staticmethod(bridge.phone_identity)

    def set_phone(self, phone: Optional[dict]) -> None:
        """Update phone and synchronize dependent Radio Page state."""
        previous = self.phone or {}
        selected = phone or {}
        if self.phone_identity(previous) != self.phone_identity(selected):
            self._phone_confirmed = bool(selected.get('peer')) and self.phone_identity(selected) in self._confirmed_phones
        self.phone = dict(phone) if phone else None
        self.sync.select_peer(self.phone)
        self.phone_list.choose(next((i for i, p in enumerate(self._phone_items)
                                    if self.phone and p.get('peer') == self.phone.get('peer')
                                    and p.get('source', 'ble') == self.phone.get('source', 'ble')
                                    and p.get('signing_pub') == self.phone.get('signing_pub')), -1))
        self._announce_choice()        # step 5 lists the phone too
        self._chat_changed = True      # step 5 shows the phone too
        self._refresh_ready()
        self._apply_enabled()

    def clear_connections(self):
        """Clear connections for Radio Page."""
        self._chat_timer.stop()
        self._phone_busy = self._radio_busy = self._chats_busy = self._busy_now = False
        self._quiet_chats = 0
        self.phone_roster.clear()
        self._confirmed_phones.clear()
        self._known_phones.clear()
        self._observed_phones.clear()
        self._phone_items.clear()
        self._radio_items.clear()
        self._node_items.clear()
        for widget in (self.radio_list, self.phone_list, self.node_picker):
            widget.blockSignals(True)
            widget.clear()
            widget.blockSignals(False)
        self._phone_confirmed = False
        self.set_phone(None)
        self.set_chat(None)
        self.set_transport(None)
        self.sync.restore_settings(dict(direction='both', mode='automatic', sources='all',
                                       interval=60, selected=[], both_confirmed=False))
        self.sync.set_available_phones([])
        self.sync.set_mesh_nodes([])
        self.line_phone.done()
        self.line_radio.done()
        self.line_chats.done()
        self._done(tr('Connections reset. Find and select your devices again.'), OK)

    def forget_phone(self) -> None:
        """"Change": the phone is dropped, the radio and chat stay."""
        self._phone_confirmed = False
        self.set_phone(None)
        self._done(status_text('phone'),
                   MUTED)

    def confirm_phone(self, candidate: Optional[dict] = None) -> bool:
        """Accept each peer/key once; a nickname or Bluetooth address is not identity."""
        phone = candidate if candidate is not None else self.phone
        if not phone or not phone.get('peer') or phone.get('verified') is False:
            self._done(status_text('phone'), WARN)
            return False
        identity = self.phone_identity(phone)
        if identity not in self._confirmed_phones:
            warning = (tr('Bind the phone "{phone}"?', phone=phone_summary(phone))
                       + '\n\n' + phone_details(phone))
            if not confirm_once(self, tr('Phone confirmation'), warning):
                return False
            self._confirmed_phones.add(identity)
        self.set_phone(phone)
        self._phone_confirmed = True
        self._refresh_ready()
        self._announce_choice()
        return True

    def confirm_phone_before_start(self) -> bool:
        """Cached identity acceptance makes normal starts non-interactive."""
        if not self.phone:
            return False
        return self.confirm_phone()

    # --------------------------------------------------------------- events
    def on_event(self, event: ev.Event) -> None:
        """Consume a runtime event and update this view on the Qt thread."""
        self.sync.on_event(event)
        if isinstance(event, ev.LogEvent) and event.level == ev.Level.ERROR \
                and ("radio" in event.text.lower()
                     or "meshtastic" in event.text.lower()):
            self.status.setText(event.text)
            set_tone(self.status, WARN)

    def on_state(self, state: ev.StateEvent) -> None:
        """Render the current engine snapshot without changing routing."""
        self.sync.on_state(state)

    def on_core_state(self, name: str) -> None:
        """Update controls for the engine lifecycle transition."""
        self.set_engine_state(name)
