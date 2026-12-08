"""One private bridge policy form, separate from administrator chat views."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QPushButton, QSpinBox, QVBoxLayout, QWidget

from i18n import tr
from sync_policy import BOTH_DIRECTIONS_WARNING
from ..core import events as ev
from ..widgets.dialogs import confirm_once
DIRECTIONS = (('bitchat', 'To Bitchat'), ('meshtastic', 'To Meshtastic'), ('both', 'Both directions'))
MODES = (('automatic', 'Automatic'), ('manual', 'Manual'), ('once', 'One-time'))


class PolicyComboBox(QComboBox):
    """Keep page scrolling from changing a closed bridge policy selector."""

    def wheelEvent(self, event):
        """Allow scrolling inside the opened popup only."""
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


class BridgeSettingsPage(QWidget):
    """Configure one selected Bitchat peer and one private Meshtastic recipient."""
    settingsChanged = Signal()
    publicResult = Signal(object)

    def __init__(self, session, parent=None):
        """Build the single-column form without a public forwarding option."""
        super().__init__(parent)
        self.session = session
        self._running = self._updating = self._both_confirmed = False
        self._peer = ''
        self._node = None
        self._links = dict(radio=False, phone=False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        from gui.public_controls import PublicControls, ModeSwitch
        self.private_switch = ModeSwitch(tr('Private Bridge — On / Off'))
        self.private_switch.setChecked(True)
        layout.addWidget(self.private_switch)
        self.public = PublicControls('Bitchat', tr)
        self.public.changed.connect(self._changed)
        self.public.refreshRequested.connect(self._public_channels)
        self.public.createRequested.connect(self._public_channels)
        self.public.syncRequested.connect(self._public_sync)
        self.publicResult.connect(self._public_result)
        self.transport = lambda: None
        self.private_switch.toggled.connect(self._changed)
        form = QFormLayout()
        self.direction = PolicyComboBox()
        self.mode = PolicyComboBox()
        for value, title in DIRECTIONS:
            self.direction.addItem(tr(title), value)
        self.direction.setCurrentIndex(self.direction.findData('both'))
        for value, title in MODES:
            self.mode.addItem(tr(title), value)
        self.interval = QSpinBox()
        self.interval.setRange(10, 86400)
        self.interval.setValue(60)
        self.interval.setSuffix(tr(' sec'))
        form.addRow(tr('Direction'), self.direction)
        form.addRow(tr('Mode'), self.mode)
        form.addRow(tr('Transfer interval'), self.interval)
        layout.addLayout(form)
        self.btn_send = QPushButton(tr('Synchronize once'))
        self.btn_send.clicked.connect(self._send)
        layout.addWidget(self.btn_send)
        self.direction.currentIndexChanged.connect(self._changed)
        self.mode.currentIndexChanged.connect(self._changed)
        self.interval.valueChanged.connect(self._changed)
        self._render()

    @property
    def bridge_kind(self):
        """Expose the only supported bridge profile to status and lifecycle owners."""
        return 'private'

    @property
    def active(self):
        """Return this single policy form for shared readiness integration."""
        return self

    def set_session(self, session):
        """Attach the current session without changing route identities."""
        self.session = session

    def select_peer(self, phone):
        """Use only the phone explicitly selected and confirmed by the device list."""
        self._peer = (phone or {}).get('peer') or ''
        self._source = (phone or {}).get('source', 'ble')

    def select_node(self, chat):
        """Accept an explicit numeric unicast node, rejecting channels and broadcasts."""
        node = (chat or {}).get('node') if (chat or {}).get('kind') == 'dm' else None
        self._node = node if type(node) is int and 0 < node < 0xffffffff else None

    def selected_chat(self, unused=None):
        """Return the selected private recipient without a public fallback."""
        return dict(kind='dm', node=self._node) if self._node is not None else None

    def set_target_available(self, available):
        """Update the policy controls after a recipient enables a saved mode preference."""
        self.private_switch.set_available(available)
        self._render()

    def valid(self):
        """Require at least one configured route."""
        return bool((self.private_switch.isChecked() and self._peer and self._node is not None)
                    or (self.public.enabled.isChecked() and self.public.valid()))

    def confirm_start(self, *, private=None):
        """Keep exactly one confirmation for bidirectional synchronization."""
        if not self.valid():
            return False
        if private is None:
            private = self.private_switch.isChecked() and bool(self._peer and self._node is not None)
        if private and self.direction.currentData() == 'both' and not self._both_confirmed:
            if not confirm_once(self, tr('Both directions'), tr(BOTH_DIRECTIONS_WARNING)):
                return False
            self._both_confirmed = True
        return True

    def _changed(self, *_args):
        """Publish pending settings while active routes keep their applied policy."""
        if not self._updating:
            self._both_confirmed = False
            self._render()
            self.settingsChanged.emit()

    def _render(self):
        """Match the Briar form's compact controls and explicit one-shot action."""
        private = self.private_switch.isChecked()
        runtime = getattr(self.session, 'session', None)
        locked = self._running and bool(getattr(getattr(runtime, 'mesh', None), 'private_mode_enabled', False))
        self.direction.setEnabled(not locked and private)
        self.mode.setEnabled(not locked and private)
        self.interval.setEnabled(not locked and private and self.mode.currentData() == 'manual')
        self.btn_send.setEnabled(self._running and private and self.mode.currentData() == 'once'
                                 and all(self._links.values()))

    def _send(self):
        """Dispatch one explicitly requested batch for the applied private route."""
        if (self._running and self.session and self.private_switch.isChecked()
                and self._peer and self._node is not None):
            self.session.sync_now()

    def settings(self):
        """Persist the private route draft without reviving obsolete public settings."""
        values = dict(direction=self.direction.currentData(), mode=self.mode.currentData(),
                      interval=self.interval.value())
        return dict(values, version=2, bridge_kind='private', private_enabled=self.private_switch.requested(),
            public=self.public.settings(), private=dict(values, peer=self._peer, node=self._node))

    def restore_settings(self, settings):
        """Keep compatible timing preferences while endpoint selection remains explicit."""
        self._updating = True
        try:
            self.private_switch.set_requested(settings.get('private_enabled', True))
            self.public.restore(settings.get('public') if settings.get('version') == 2 else {})
            private = settings.get('private') or {}
            values = private if private else settings
            for combo, key, default in ((self.direction, 'direction', 'both'), (self.mode, 'mode', 'automatic')):
                index = combo.findData(values.get(key, default))
                combo.setCurrentIndex(index if index >= 0 else combo.findData(default))
            self.interval.setValue(values.get('interval', 60))
            self._both_confirmed = False
            self._peer, self._node = '', None
        finally:
            self._updating = False
        self._render()

    def configure(self, cfg, readiness=None):
        """Force an exact private route regardless of previous saved profile fields."""
        cfg.private_enabled = self.private_switch.isChecked()
        cfg.public_settings = self.public.settings()
        if readiness is not None:
            cfg.private_enabled = readiness.private
            cfg.public_settings['enabled'] = readiness.public
        cfg.bridge_kind, cfg.private_peer = 'private', self._peer
        cfg.private_source = getattr(self, '_source', 'ble')
        cfg.chat_target, cfg.channel = self.selected_chat(), 0
        cfg.forward_mode = 'custom'
        cfg.forward_sources = (self._peer,) if self._peer else ()
        cfg.sync_direction, cfg.sync_mode = self.direction.currentData(), self.mode.currentData()
        cfg.sync_interval = self.interval.value()

    def set_available_phones(self, phones):
        """Leave discovery display and explicit phone choice to the device roster."""

    def set_mesh_nodes(self, nodes):
        """Leave node discovery and explicit recipient choice to the radio section."""

    def on_core_state(self, name):
        """Lock the applied form until the bridge stops."""
        self._running = name == 'running'
        self._render()

    def on_state(self, state):
        """Update observed links without replacing the route draft."""
        self._links.update(radio=state.radio_connected, phone=state.phone_connected)
        self.public.set_running(self._running)
        self._render()

    def on_event(self, event):
        """Apply only link state events to the explicit one-shot action."""
        if isinstance(event, ev.LinkEvent):
            self._links[event.name] = event.connected
            self._render()

    def summary_text(self):
        """Return the draft's direction and timing without a public source label."""
        return self.direction.currentText() + ' · ' + self.mode.currentText()


    def _public_channels(self, create=None):
        """Read or explicitly create channels through the existing shared radio owner."""
        runtime = getattr(self.session, 'session', None)
        selection = self.transport()
        if not runtime or not selection:
            self.public.status.setText(tr('Choose a radio first'))
            return
        self.public.status.setText(tr('Reading channels…'))
        future = runtime.call(runtime.public_channels, selection, create if isinstance(create, str) else None)
        if future:
            def done(result):
                """Marshal a worker completion back to the live Qt public-mode control."""
                try:
                    value = (result.result(), '')
                except Exception as error:
                    value = ([], type(error).__name__)
                try:
                    self.publicResult.emit(value)
                except RuntimeError:
                    pass
            future.add_done_callback(done)

    def _public_result(self, value):
        """Apply a channel-list completion on the Qt thread."""
        channels, error = value
        if error:
            self.public.status.setText(tr('Unable to read or create channels'))
        else:
            self.public.update_choices(channels)
            self.public.status.clear()
            self.settingsChanged.emit()

    def _public_sync(self):
        """Arm one explicit public batch on the protocol owner loop."""
        runtime = getattr(self.session, 'session', None)
        if runtime:
            runtime.call(runtime.public_bridge.synchronize_once)
