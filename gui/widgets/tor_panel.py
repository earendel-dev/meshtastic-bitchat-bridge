"""Tor process controls, separate from saving relay preferences."""
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout)
from internet_settings import InternetSettings
from i18n import tr


class TorPanel(QGroupBox):
    """Edit connection options and explicitly invoke the owned Tor service."""
    changed = Signal()

    def __init__(self, runtime, parent=None):
        """Build controls without starting Tor or accessing the network."""
        super().__init__(tr('Tor'), parent)
        self.runtime = runtime
        self._pending = {}
        self._completion_timer = QTimer(self, interval=100)
        self._completion_timer.timeout.connect(self._poll)
        self._applied = True
        self._state = dict(getattr(runtime, '_last_tor_state', {}) or {})
        layout = QVBoxLayout(self)
        self.embedded = QCheckBox(tr('Use built-in Tor'))
        layout.addWidget(self.embedded)
        self.transport = QComboBox()
        for label, value in [('Smart connection', 'auto'), ('Direct Tor', 'direct'), ('obfs4', 'obfs4'),
                              ('Snowflake', 'snowflake'), ('WebTunnel', 'webtunnel')]:
            self.transport.addItem(tr(label), value)
        layout.addWidget(self.transport)
        self.exit_country = QLineEdit()
        self.exit_country.setMaxLength(2)
        self.exit_country.setPlaceholderText(tr('Exit country: Auto, or a two-letter code'))
        layout.addWidget(self.exit_country)
        label = QLabel(tr('Tor bridge lines (optional; required for WebTunnel)'))
        label.setWordWrap(True)
        layout.addWidget(label)
        self.bridges = QPlainTextEdit()
        self.bridges.setUndoRedoEnabled(False)
        self.bridges.setMaximumHeight(90)
        self.bridges.setPlaceholderText('obfs4 … / webtunnel …')
        layout.addWidget(self.bridges)
        self.auto_update = QCheckBox(tr('Automatically update Tor'))
        layout.addWidget(self.auto_update)
        row = QHBoxLayout()
        self.start = QPushButton(tr('Start Tor'))
        self.stop = QPushButton(tr('Stop Tor'))
        self.circuit = QPushButton(tr('New circuit'))
        for button, action in ((self.start, 'start'), (self.stop, 'stop'), (self.circuit, 'circuit')):
            button.clicked.connect(lambda _checked=False, value=action: self._run(value))
        row.addWidget(self.start, 1)
        row.addWidget(self.stop, 1)
        layout.addLayout(row)
        layout.addWidget(self.circuit)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)
        self.process_status = QLabel()
        self.process_status.setWordWrap(True)
        layout.addWidget(self.process_status)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.hide()
        layout.addWidget(self.status)
        self.update = QPushButton(tr('Check Tor updates'))
        self.update.clicked.connect(lambda: self._run('update'))
        layout.addWidget(self.update)
        self.update_status = QLabel()
        self.update_status.setWordWrap(True)
        layout.addWidget(self.update_status)
        self._render_update(getattr(runtime, '_last_tor_update', {}) or {})
        self.check_route = QComboBox()
        self.check_route.addItem(tr('HTTPS through Tor'), 'tor')
        self.check_route.addItem(tr('HTTPS through system network'), 'direct')
        self.check = QPushButton(tr('Check Google / Cloudflare'))
        self.check.clicked.connect(lambda: self._run('check', dict(route=self.check_route.currentData())))
        layout.addWidget(self.check_route)
        layout.addWidget(self.check)
        self.check_status = QLabel()
        self.check_status.setWordWrap(True)
        layout.addWidget(self.check_status)
        self.restore(runtime.cfg.internet_settings)
        for signal in (self.embedded.toggled, self.transport.currentIndexChanged, self.exit_country.textChanged,
                       self.bridges.textChanged, self.auto_update.toggled):
            signal.connect(self._edited)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(1000)
        self._refresh()

    def _edited(self, *_args):
        """Notify the settings page that staged preferences have changed."""
        self.changed.emit()
        self._refresh()

    def values(self):
        """Return raw form data; validation happens only when it is applied."""
        return dict(transport=self.transport.currentData(), exit_country=self.exit_country.text(),
                    bridges=[line.strip() for line in self.bridges.toPlainText().splitlines() if line.strip()],
                    auto_update=self.auto_update.isChecked())

    def restore(self, values):
        """Restore saved preferences without launching their selected provider."""
        settings = InternetSettings.from_config(values)
        self.embedded.setChecked(settings.embedded_tor)
        self.transport.setCurrentIndex(max(0, self.transport.findData(settings.tor_options.transport)))
        self.exit_country.setText(settings.tor_options.exit_country)
        self.bridges.setPlainText('\n'.join(settings.tor_options.bridges))
        self.auto_update.setChecked(settings.tor_options.auto_update)

    def set_applied(self, value):
        """Prevent process launch with unapplied transport preferences."""
        self._applied = value
        self._refresh()

    def _refresh(self):
        """Render cached state and enforce provider, privacy and busy guards."""
        memory = self.runtime.cfg.privacy_mode
        settings = InternetSettings.from_config(self.runtime.cfg.internet_settings)
        manager = getattr(self.runtime, '_tor', None)
        if manager is not None:
            latest = manager.snapshot()
            if isinstance(latest, dict):
                self._state = latest
        state = self._state
        busy = bool(self._pending)
        running = state.get('running', False)
        loop = getattr(self.runtime, 'loop', None)
        ready = loop is not None and loop.is_running()
        self.start.setEnabled(bool(ready and not memory and self._applied and settings.tor
                                   and settings.embedded_tor and not running and not busy))
        hint = 'Not ready' if not ready else 'Apply Tor settings before starting.' if not self._applied else ''
        self.start.setToolTip(tr(hint) if hint else '')
        self.stop.setEnabled((running or 'start' in self._pending) and 'stop' not in self._pending)
        self.circuit.setEnabled(state.get('status') == 'ready' and not busy and not state.get('new_circuit_wait', 0))
        self.update.setEnabled(not memory and not busy)
        self.check.setEnabled(not busy or self._pending.keys() == {'start'})
        self.embedded.setEnabled(not memory)
        self.auto_update.setEnabled(not memory)
        for widget in (self.transport, self.exit_country, self.bridges):
            widget.setEnabled(not memory and self.embedded.isChecked())
        states = dict(stopped=tr('Stopped'), stopping=tr('Stopping'), starting=tr('Starting'), connecting=tr('Connecting'),
                      ready=tr('Ready'), failed=tr('Connection failed'), paused=tr('Network paused'))
        label = states.get(state.get('status'), tr('Stopped'))
        if memory:
            label = tr('Use external Tor in a memory-only session.')
        elif state.get('fallback'):
            label += ' · ' + tr('Bundled component')
        index = self.transport.findData(state.get('transport'))
        transport = self.transport.itemText(index) if index >= 0 else ''
        self.process_status.setText(' · '.join(filter(None, (label, transport, state.get('version')))))
        self.progress.setValue(state.get('progress', 0))

    def _run(self, action, values=None):
        """Dispatch a user action; Stop remains usable during bootstrap."""
        if not getattr(self, action).isEnabled():
            return
        names = dict(start='start_tor', stop='stop_tor', circuit='new_tor_circuit', update='update_tor', check='check_network')
        method = getattr(self.runtime, names[action], None)
        loop = getattr(self.runtime, 'loop', None)
        if method is None or loop is None or not loop.is_running():
            self._show_action_result(action, tr('Not ready'))
            return
        try:
            future = self.runtime.call(method, **(values or {}))
        except RuntimeError:
            future = None
        if future is None:
            self._show_action_result(action, tr('Not ready'))
            return
        self._show_action_result(action, '')
        self._pending[action] = future
        self._refresh()
        self._completion_timer.start()

    def _poll(self):
        """Complete an action only while the owning Qt page still exists."""
        for action, future in tuple(self._pending.items()):
            if future.done():
                del self._pending[action]
                if not future.cancelled() and future.exception() is not None:
                    self._show_action_result(action, tr('Tor operation failed. Check connection settings.'))
        if not self._pending:
            self._completion_timer.stop()
        self._refresh()

    def _show_action_result(self, action, text):
        """Keep action feedback independent of the periodically refreshed process state."""
        if action == 'check':
            self.check_status.setText(text)
        elif action == 'update':
            if text:
                self.update_status.setText(text)
        else:
            self.status.setText(text)
            self.status.setVisible(bool(text))

    def on_event(self, event):
        """Consume sanitized Tor, updater and reachability status events."""
        if event.kind == 'tor':
            self._state = dict(event.values)
            self._refresh()
        elif event.kind == 'tor_update':
            self._render_update(event.values)
        elif event.kind == 'network_check':
            route = tr('HTTPS through Tor') if event.values.get('route') == 'tor' else tr('HTTPS through system network')
            values = []
            for name in ('Google', 'Cloudflare'):
                result = event.values.get(name, {})
                values.append(name + ': ' + (f"HTTP {result['status']} · {result['milliseconds']:.0f} ms" if result.get('ok') else tr('Unavailable')))
            self.check_status.setText(route + '\n' + '\n'.join(values))

    def _render_update(self, values):
        """Translate updater state instead of displaying raw implementation errors."""
        states = dict(idle=tr('Tor component: {version}', version=values.get('version', '—')),
                      checking=tr('Checking Tor updates'),
                      downloading=tr('Downloading Tor: {progress}%', progress=values.get('progress', 0)),
                      verifying=tr('Verifying Tor signature'),
                      current=tr('Tor component {version} is up to date.', version=values.get('version', '—')),
                      installed=tr('Tor {version} installed; used at next start.', version=values.get('version', '—')),
                      failed=tr('Tor update failed; current component retained.'))
        states['invalid'] = tr('Installed component failed verification; bundled Tor will be used.')
        states['fallback'] = tr('Bundled Tor is being used because the updated component could not start.')
        self.update_status.setText(states.get(values.get('status', 'idle'), states['idle']))
