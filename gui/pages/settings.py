"""Application preferences and public identity, separate from bridge routing."""
import copy
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QFormLayout, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget,
                               QLineEdit, QFileDialog, QListWidget, QListWidgetItem, QGroupBox, QSizePolicy)

from gui.themes import THEME_CHOICES, normalize_theme
from .bridge_settings import PolicyComboBox
from app_preferences import AppPreferences
from desktop_notices import NOTICES
from i18n import tr
from .base import Page
from ..widgets.verification import qr_image, decode_qr, CameraDialog
from identity_verification import make_url, parse_url
from internet_settings import InternetSettings, normalize_relay, BUILTIN_RELAYS


class ToggleLabel(QLabel):
    clicked = Signal()

    def mouseReleaseEvent(self, event):
        """Dispatch the supported mouse action to the linked control."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def preference_row(text):
    """Pair an accessible checkbox with a wrapping clickable preference label."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    check = QCheckBox()
    check.setAccessibleName(text)
    label = ToggleLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.clicked.connect(check.toggle)
    layout.addWidget(check, 0, Qt.AlignmentFlag.AlignTop)
    layout.addWidget(label, 1)
    return row, check


class SettingsPage(Page):
    title = 'Settings'
    themeChanged = Signal(str)
    applyRequested = Signal(dict)
    passwordAction = Signal(str)

    def __init__(self, session, runtime):
        """Initialize Settings Page state and its owned resources."""
        super().__init__(session)
        self.runtime = runtime
        self._applying = False
        self._applied_values = None
        self.identity_values = {}
        appearance = QGroupBox(tr('Appearance'))
        appearance_form = self.appearance_form = QFormLayout(appearance)
        self.theme = PolicyComboBox()
        for title, value in THEME_CHOICES:
            self.theme.addItem(tr(title), value)
        self.theme.setCurrentIndex(self.theme.findData(normalize_theme(runtime.cfg.ui_theme)))
        self.theme.currentIndexChanged.connect(lambda: self.themeChanged.emit(self.theme.currentData()))
        appearance_form.addRow(tr('Theme'), self.theme)
        self.theme_status = QLabel()
        self.theme_status.setTextFormat(Qt.TextFormat.PlainText)
        self.theme_status.setWordWrap(True)
        appearance_form.addRow(self.theme_status)
        self.body.addWidget(appearance)
        privacy = QGroupBox(tr('Privacy and local data'))
        privacy_layout = QVBoxLayout(privacy)
        row, self.no_storage = preference_row(tr('Do not save data to disk'))
        self.no_storage.setChecked(runtime.cfg.privacy_mode)
        privacy_layout.addWidget(row)
        detail = QLabel(tr('Messages, keys, contacts, settings and logs stay in memory in this mode.'))
        detail.setWordWrap(True)
        detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        privacy_layout.addWidget(detail)
        privacy_link = QLabel('<a href="readme">' + tr('Privacy and protection limits — README') + '</a>')
        privacy_link.setWordWrap(True)
        privacy_link.linkActivated.connect(self._privacy_help)
        privacy_layout.addWidget(privacy_link)
        self.pending_status = QLabel('')
        self.pending_status.setWordWrap(True)
        self.pending_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.password_status = QLabel('')
        self.password_status.setWordWrap(True)
        privacy_layout.addWidget(self.password_status)
        self.password_buttons = []
        for title, action in [('Set or change password', 'change'), ('Remove password', 'remove'),
                              ('Lock and close', 'lock')]:
            button = QPushButton(tr(title))
            button.clicked.connect(lambda _checked=False, value=action: self.passwordAction.emit(value))
            self.password_buttons.append(button)
            privacy_layout.addWidget(button)
        self.body.addWidget(privacy)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.identity_labels = {}
        for key, title in [('nickname', 'Nickname'), ('peer', 'Peer ID'), ('fingerprint', 'Fingerprint'), ('npub', 'Nostr public key')]:
            row = QWidget()
            row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            row.setMinimumWidth(0)
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            label = QLabel('—')
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setMinimumWidth(0)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(label, 1)
            button = QPushButton(tr('Copy'))
            button.clicked.connect(lambda _checked=False, name=key: self._copy(name))
            layout.addWidget(button)
            form.addRow(tr(title), row)
            form.labelForField(row).setWordWrap(True)
            self.identity_labels[key] = label
        self.body.addLayout(form)
        protection = QLabel(tr('Identity and settings are encrypted for this Windows account.'))
        self.protection_note = protection
        protection.setWordWrap(True)
        protection.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        protection.setObjectName('Muted')
        self.body.addWidget(protection)
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body.addWidget(self.qr)
        self._qr_url = ''
        qr_buttons = QHBoxLayout()
        for title, action in [('Copy link', self._copy_link), ('New code', self._new_qr)]:
            button = QPushButton(tr(title))
            button.clicked.connect(action)
            qr_buttons.addWidget(button)
        self.body.addLayout(qr_buttons)
        self.verify_link = QLineEdit()
        self.verify_link.setMaxLength(4096)
        self.verify_link.setPlaceholderText('bitchat://verify?...')
        self.body.addWidget(self.verify_link)
        verify_button = QPushButton(tr('Verify contact'))
        verify_button.clicked.connect(self._verify)
        self.body.addWidget(verify_button)
        scan_buttons = QHBoxLayout()
        for title, action in [('QR image', self._open_image), ('Camera', self._camera)]:
            button = QPushButton(tr(title))
            button.clicked.connect(action)
            scan_buttons.addWidget(button)
        self.body.addLayout(scan_buttons)
        self.verification_result = QLabel('')
        self.verification_result.setWordWrap(True)
        self.body.addWidget(self.verification_result)
        self._verification_future = None
        self._verify_peer = None
        self._qr_timer = QTimer(self)
        self._qr_timer.timeout.connect(self._new_qr)
        self._qr_timer.start(240000)
        self.checks = {}
        desktop = QGroupBox(tr('Desktop'))
        desktop_layout = QVBoxLayout(desktop)
        notifications = QGroupBox(tr('Notifications'))
        notice_layout = QVBoxLayout(notifications)
        labels = [('close_to_tray', 'Keep running when the window closes'),
                  ('start_at_login', 'Start at Windows login'),
                  ('stay_awake', 'Prevent automatic sleep while bridging on AC power'),
                  ('save_public_history', 'Save public chat history (encrypted)'),
                  ('notifications', 'Notify about private messages and mentions'), *NOTICES]
        for key, label in labels:
            row, check = preference_row(tr(label))
            self.checks[key] = check
            (notice_layout if key == 'notifications' or key.startswith('notify_') else desktop_layout).addWidget(row)
        self.body.insertWidget(1, desktop)
        self.body.insertWidget(2, notifications)
        network_box = QGroupBox(tr('Internet and relays'))
        network = QVBoxLayout(network_box)
        row, self.internet_enabled = preference_row(tr('Enable internet channels'))
        network.addWidget(row)
        row, self.tor_enabled = preference_row(tr('Route all relay connections through Tor'))
        network.addWidget(row)
        self.proxy = QLineEdit()
        self.proxy.setMaxLength(64)
        self.proxy.setPlaceholderText('127.0.0.1:9150')
        network.addWidget(self.proxy)
        from ..widgets.tor_panel import TorPanel
        self.tor_panel = TorPanel(runtime)
        self.tor_panel.changed.connect(self._update_dirty)
        self.tor_panel.embedded.toggled.connect(lambda checked: self.proxy.setEnabled(not checked))
        self.proxy.setEnabled(not self.tor_panel.embedded.isChecked())
        network.addWidget(self.tor_panel)
        self.relay_list = QListWidget()
        self.relay_list.setMaximumHeight(140)
        for url in BUILTIN_RELAYS:
            item = QListWidgetItem(url)
            item.setData(Qt.ItemDataRole.UserRole, 'builtin')
            self.relay_list.addItem(item)
        network.addWidget(self.relay_list)
        relay_row = QHBoxLayout()
        self.relay_input = QLineEdit()
        self.relay_input.setPlaceholderText('wss://relay.example.org')
        self.relay_input.setMaxLength(2048)
        relay_row.addWidget(self.relay_input, 1)
        self.add_relay = QPushButton(tr('Add'))
        self.add_relay.clicked.connect(self._add_relay)
        relay_row.addWidget(self.add_relay)
        self.remove_relay = QPushButton(tr('Remove'))
        self.remove_relay.clicked.connect(self._remove_relay)
        relay_row.addWidget(self.remove_relay)
        network.addLayout(relay_row)
        self.network_status = QLabel('')
        self.network_status.setWordWrap(True)
        network.addWidget(self.network_status)
        self.body.addWidget(network_box)
        self.apply_button = QPushButton(tr('Apply'))
        self.apply_button.clicked.connect(lambda: self.applyRequested.emit(self.values()))
        self.body.addWidget(self.apply_button)
        self.result = QLabel('')
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.body.addWidget(self.result)
        self.restore(runtime.cfg.app_preferences)
        self.restore_internet(runtime.cfg.internet_settings)
        self.refresh_identity()
        self._new_qr()
        self.contact_filter = QLineEdit()
        self.contact_filter.setPlaceholderText(tr('Name or ID'))
        self.contact_filter.setClearButtonEnabled(True)
        self.contact_filter.textChanged.connect(self._filter_contacts)
        self.contacts = QListWidget()
        self.contacts.setMaximumHeight(100)
        self.body.insertWidget(self.body.count() - 2, QLabel(tr('Verified internet contacts')))
        self.body.insertWidget(self.body.count() - 2, self.contact_filter)
        self.body.insertWidget(self.body.count() - 2, self.contacts)
        self._refresh_contacts()
        self.refresh_security()
        self.fixed_footer = QWidget()
        footer = QVBoxLayout(self.fixed_footer)
        footer.setContentsMargins(16, 6, 16, 10)
        footer.addWidget(self.pending_status)
        self.body.removeWidget(self.result)
        self.body.removeWidget(self.apply_button)
        row = QHBoxLayout()
        self.result.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.result, 1)
        row.addWidget(self.apply_button)
        footer.addLayout(row)
        for check in [self.no_storage, self.internet_enabled, self.tor_enabled, *self.checks.values()]:
            check.toggled.connect(self._update_dirty)
        self.proxy.textChanged.connect(self._update_dirty)
        for signal in (self.relay_list.model().rowsInserted, self.relay_list.model().rowsRemoved,
                       self.relay_list.model().dataChanged):
            signal.connect(self._update_dirty)
        self.mark_applied()

    def _privacy_help(self, _link):
        """Open the bundled privacy documentation without a network request."""
        from ..widgets.readme import show_privacy
        show_privacy(self)

    def mark_applied(self, values=None):
        """Remember the submitted settings while preserving any newer edits."""
        self._applied_values = copy.deepcopy(self.values() if values is None else values)
        self._applying = False
        self._update_dirty()

    def set_applying(self, value):
        """Prevent duplicate Apply actions while settings are being applied."""
        self._applying = value
        self._update_dirty()

    def _update_dirty(self, *_args):
        """Compare staged preferences with the applied snapshot and update controls."""
        dirty = self._applied_values is not None and self.values() != self._applied_values
        self.apply_button.setEnabled(dirty and not self._applying)
        if hasattr(self, 'tor_panel'):
            self.tor_panel.set_applied(not dirty and not self._applying)
        if dirty and not self._applying:
            self.result.clear()
        self.pending_status.setText(tr('Applying changes…') if self._applying else
                                    tr('Unsaved changes. Press Apply.') if dirty else '')
        self.pending_status.setVisible(dirty)

    def refresh_security(self):
        """Refresh security for Settings Page."""
        import secure_config
        memory = self.runtime.cfg.privacy_mode
        if memory:
            self.tor_panel.embedded.setChecked(False)
            self.tor_panel.auto_update.setChecked(False)
        self.tor_panel._refresh()
        self.protection_note.setVisible(not memory)
        protected = secure_config.password_protected(self.runtime.cfg.config_path)
        self.password_status.setText(tr('Memory-only session') if memory else tr('Password protected')
                                     if protected else tr('Protected by this Windows account'))
        for index, button in enumerate(self.password_buttons):
            button.setEnabled(not memory and (protected or index == 0))
        for name in ('notifications', 'close_to_tray', 'start_at_login', 'save_public_history'):
            if memory:
                self.checks[name].setChecked(False)
            self.checks[name].setEnabled(not memory)

    def _refresh_contacts(self):
        """Refresh contacts for Settings Page."""
        self.contacts.clear()
        for peer, contact in self.runtime.cfg.internet_contacts.items():
            self.contacts.addItem(str(contact.get('nickname') or '@' + peer[:8]) + ' · @' + peer[:8])
            self.contacts.item(self.contacts.count() - 1).setToolTip(str(peer))
        self._filter_contacts(self.contact_filter.text())

    def _filter_contacts(self, text):
        """Search verified contacts by nickname or full identity without changing trust."""
        query = text.strip().casefold()
        for index in range(self.contacts.count()):
            item = self.contacts.item(index)
            item.setHidden(query not in (item.text() + ' ' + item.toolTip()).casefold())

    def _new_qr(self):
        """New qr for Settings Page."""
        if self.runtime.cfg.client_identity is None:
            return
        self._qr_url = make_url(self.runtime.cfg.client_identity, self.runtime.cfg.name,
                                self.identity_values.get('npub', ''))
        self.qr.setPixmap(QPixmap.fromImage(qr_image(self._qr_url)).scaled(
            260, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))

    def _copy_link(self):
        """Copy link for Settings Page."""
        if self._qr_url:
            QApplication.clipboard().setText(self._qr_url)

    def _open_image(self):
        """Open image for Settings Page."""
        path, _ = QFileDialog.getOpenFileName(self, tr('Open QR image'), '', 'Images (*.png *.jpg *.jpeg *.bmp *.webp)')
        if path:
            try:
                self.verify_link.setText(decode_qr(QImage(path)))
                self._verify()
            except Exception:
                self.verification_result.setText(tr('Unable to decode QR'))

    def _camera(self):
        """Open the camera verification dialog and validate a decoded contact link."""
        dialog = CameraDialog(self)
        if dialog.exec() and dialog.value:
            self.verify_link.setText(dialog.value)
            self._verify()
        dialog.deleteLater()

    def _verify(self):
        """Verify the current state for Settings Page."""
        if self._verification_future is not None:
            return
        try:
            values = parse_url(self.verify_link.text())
            if not self.runtime.loop or not self.runtime.loop.is_running():
                raise ValueError('Client is not running')
            self._verify_peer = values['peer']
            self._verification_future = self.runtime.call(self.runtime.verify_contact, self.verify_link.text())
            self.verification_result.setText(tr('Awaiting live identity proof'))
            QTimer.singleShot(100, self._verify_done)
        except Exception:
            self.verification_result.setText(tr('Invalid or expired verification code'))

    def _verify_done(self):
        """Verify done for Settings Page."""
        if self._verification_future is None:
            return
        if not self._verification_future.done():
            QTimer.singleShot(100, self._verify_done)
            return
        future, self._verification_future = self._verification_future, None
        if future.cancelled() or future.exception():
            self.verification_result.setText(tr('Unable to verify contact'))

    def _copy(self, name):
        """Copy the current state for Settings Page."""
        QApplication.clipboard().setText(self.identity_values.get(name, ''))

    def refresh_identity(self):
        """Refresh identity for Settings Page."""
        if hasattr(self.runtime, 'identity_snapshot'):
            self.identity_values = self.runtime.identity_snapshot()
        elif self.runtime.cfg.client_identity:
            identity = self.runtime.cfg.client_identity
            from location_channels import keys_for
            self.identity_values = dict(nickname=self.runtime.cfg.name, peer=identity.peer,
                fingerprint=identity.fingerprint, npub=keys_for(identity).public_key().to_bech32())
        for key, label in self.identity_labels.items():
            value = self.identity_values.get(key) or '—'
            label.setText('\n'.join(value[index:index + 16] for index in range(0, len(value), 16))
                          if key == 'npub' and value != '—' else value)

    def on_event(self, event):
        """Consume a runtime event and update this view on the Qt thread."""
        from ..core.events import ClientStateEvent
        if isinstance(event, ClientStateEvent):
            old_peer = self.identity_values.get('peer')
            self.refresh_identity()
            if old_peer != self.identity_values.get('peer'):
                self._new_qr()
        from ..core.events import VerificationEvent
        if isinstance(event, VerificationEvent) and event.peer == self._verify_peer and event.status != 'favorite':
            self.verification_result.setText(tr('Identity verified') if event.status == 'verified'
                                            else tr('Verification expired') if event.status == 'expired'
                                            else tr('Awaiting live identity proof'))
            self._refresh_contacts()
        from ..core.events import InternetEvent
        if isinstance(event, InternetEvent) and event.kind == 'state':
            self.network_status.setText(f"{event.values.get('connected', 0)}/{event.values.get('total', 0)} " + tr('Relays'))
        if isinstance(event, InternetEvent):
            self.tor_panel.on_event(event)

    def values(self):
        """Return JSON-compatible preferences for the protected profile."""
        return dict({key: check.isChecked() for key, check in self.checks.items()}, no_storage=self.no_storage.isChecked(),
                    internet=dict(enabled=self.internet_enabled.isChecked(), tor=self.tor_enabled.isChecked(),
                                  proxy=self.proxy.text(), custom_relays=self._custom_relays(),
                                  embedded_tor=self.tor_panel.embedded.isChecked(), tor_options=self.tor_panel.values()))

    def _custom_relays(self):
        """Return user-added relay URLs without duplicating built-in entries."""
        return [self.relay_list.item(index).text() for index in range(self.relay_list.count())
                if self.relay_list.item(index).data(Qt.ItemDataRole.UserRole) != 'builtin']

    def _add_relay(self):
        """Add relay for Settings Page."""
        try:
            url = normalize_relay(self.relay_input.text(), self.tor_enabled.isChecked())
            existing = self._custom_relays()
            if url in existing or url in BUILTIN_RELAYS or len(existing) >= 8:
                raise ValueError('Duplicate relay or limit reached')
            self.relay_list.addItem(url)
            self.relay_input.clear()
            self.result.clear()
        except ValueError:
            self.result.setText(tr('Invalid or duplicate relay; at most eight custom relays.'))

    def _remove_relay(self):
        """Remove relay for Settings Page."""
        item = self.relay_list.currentItem()
        if item and item.data(Qt.ItemDataRole.UserRole) != 'builtin':
            self.relay_list.takeItem(self.relay_list.row(item))

    def restore_internet(self, values):
        """Restore internet for Settings Page."""
        settings = InternetSettings.from_config(values)
        self.internet_enabled.setChecked(settings.enabled)
        self.tor_enabled.setChecked(settings.tor)
        self.proxy.setText(settings.proxy)
        self.tor_panel.restore(values)
        while self.relay_list.count() > len(BUILTIN_RELAYS):
            self.relay_list.takeItem(self.relay_list.count() - 1)
        self.relay_list.addItems(list(settings.custom_relays))

    def restore(self, values):
        """Restore the current state for Settings Page."""
        validated = AppPreferences.from_config(values)
        for key, check in self.checks.items():
            check.setChecked(getattr(validated, key))
