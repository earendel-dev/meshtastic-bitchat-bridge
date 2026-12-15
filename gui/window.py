"""Desktop views sharing a client, optional relay and global Wipe.

Qt owns the widgets; device work stays in the client/search workers. Engine
events are marshalled through one GUI-thread relay and checked by generation.
"""

from __future__ import annotations

from app_updates import display_version

import contextlib
import copy
import logging
import time
import json
from typing import List, Optional

import bridge
from gui.themes import apply_theme, normalize_theme
import diagnostics
from PySide6.QtCore import QObject, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QFontDatabase, QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel,
                               QMainWindow, QPushButton, QScrollArea,
                               QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
                               QSystemTrayIcon, QMenu, QStyle)
from app_preferences import AppPreferences
from desktop_integration import set_login_start

from i18n import tr
import i18n

from .core import events as ev
from .status_text import status_text
from .privacy_lifecycle import PrivacyLifecycle
from .core.search import Finder
from .core.session import BridgeSession, EngineConfig
from .pages.bit import BitPage
from .pages.contacts import ContactsPage
from .pages.blocklist import BlocklistPage
from .public_queue import PublicQueueDialog
from .pages.journal import JournalPage
from .pages.chat import ChatPage
from .pages.settings import SettingsPage
from .pages.location import LocationPage
from internet_settings import InternetSettings
from .core.desktop import DesktopSession
from .pages.base import Page
from .pages.overview import OverviewPage
from .meshtastic_chat import ChatController, MeshtasticChatPage
from .app_updates import AppUpdates, UpdatesPanel
from desktop_notices import NOTICE_TEXT, NoticeThrottle
from message_attribution import own_message
from .radio_adapter import discover as discover_admin_radios
from .pages.radio import RadioPage
from .pages.session_bridge import EngineSession
from .widgets.dialogs import confirm_once
from .widgets.common import (ACCENT, ERROR, IDLE_GREY, LiveDot, MUTED, OK,
                             WARN, style_sheet)

# A stall means the engine loop has not ticked for this long.
STALL_SECONDS = 5.0


class EventRelay(QObject):
    """Receives the session's signals on the GUI thread.

    Qt queues a signal that crosses threads to the receiver's thread, so the
    relay is the one place where an engine event becomes a GUI call.
    """

    forwarded = Signal(object)
    heartbeat = Signal(float)


def _default_finder(parent: QObject) -> Finder:
    """The real searcher; ``gui.main`` passes its own so tests can fake it."""
    from .core.search import DeviceSearch
    return DeviceSearch(parent)


def _admin_radio_journal(code):
    """Record allowlisted radio operation codes without endpoint or message data."""
    logging.getLogger('gui.radio_chat').info('Administrator radio event: %s', code)


class MainWindow(PrivacyLifecycle, QMainWindow):
    releaseProfileLock = Signal()
    def __init__(self, cfg: EngineConfig, autostart: bool = True,
                 parent: Optional[QWidget] = None,
                 finder: Optional[Finder] = None):
        """Initialize Main Window state and its owned resources."""
        super().__init__(parent)
        self.setWindowTitle(bridge.APP_NAME)
        # Keep manual resizing available; the initial width fits the tab row.
        self.setMinimumSize(480, 440)
        self.resize(500, 660)
        self._theme = normalize_theme(cfg.ui_theme)
        apply_theme(self, self._theme)

        self.finder = finder if finder is not None else _default_finder(self)
        self.finder.failed.connect(self._search_failed)
        self.session = self._make_session(cfg)
        self._last_beat = 0.0
        self._core_state = "stopped"
        self._link_states = {"radio": False, "phone": False}
        # What the owner picked in this window (radio, chat, phone).  The
        # pages are rebuilt when the language changes, so their own widget
        # state goes away with them; these three survive the rebuild.
        from bridge_preferences import private_choices
        self._own_choices: dict = private_choices(cfg.saved_choices)
        self._last_saved_choices = copy.deepcopy(self._own_choices)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(300)
        self._save_timer.timeout.connect(self._save_choices)
        self.pages: List[Page] = []
        self._quitting = False
        self._preferences_future = None
        self._notification_ids = set()
        self._notice_throttle = NoticeThrottle()
        self._radio_was_connected = False
        self.app_updates = AppUpdates(self, bridge.APP_NAME, bridge.VERSION, tr,
            lambda code: diagnostics.JOURNAL.note('WARNING' if code.endswith('failed') else 'INFO', code),
            self._update_notice, network_route=self._application_update_route,
            storage_allowed=not self._bridge.cfg.privacy_mode)
        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self._tray.setToolTip(bridge.APP_NAME)
        self._tray.activated.connect(lambda reason: self._show_from_tray()
                                    if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self._build_ui()
        self._wipe_shortcut = QShortcut(QKeySequence('Ctrl+Shift+Backspace'), self)
        self._wipe_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._wipe_shortcut.activated.connect(lambda: self.wipe_application(confirmed=True))

        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(300)
        self._idle_timer.timeout.connect(self._check_liveness)
        self._idle_timer.start()

        self._set_core_state("stopped")
        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        width = self.tabs.tabBar().sizeHint().width() + 40
        self.resize(min(max(960, width), available.width() - 24) if available else max(960, width),
                    min(780, available.height() - 60) if available else 780)
        if cfg.desktop_client:
            QTimer.singleShot(0, self._bridge.start_client)
        if autostart:
            QTimer.singleShot(0, self.start_bridge)

    def _build_ui(self) -> None:
        """Every widget of the window, in the current language.

        Called once from ``__init__`` and again by ``_relabel`` when the
        owner picks another language: nothing here starts the engine or the
        searcher, so a rebuild is safe at any moment.
        """
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)
        root.addWidget(self._build_header())

        self.pages = []
        if not hasattr(self, '_radio_chat') or self._radio_chat.closed:
            self._radio_chat = ChatController(discover_admin_radios,
                lambda: copy.deepcopy(self.radio.transport) if self.radio and self.radio.transport else None, self,
                journal=_admin_radio_journal)
        self.tabs = QTabWidget()
        from .widgets.tabs import EqualTabBar
        self.tabs.setTabBar(EqualTabBar())
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setDocumentMode(False)
        self.tabs.setIconSize(QSize(16, 16))
        # Full tab names remain available through horizontal scrolling.
        tabs = (
            (RadioPage(self.session), tr('Bridge'),
             tr('Meshtastic: radio, channel, phone, start')),
            (MeshtasticChatPage(self._radio_chat, tr, compose_text=self.format_own_text),
             tr('Meshtastic chat'), tr('Meshtastic chat')),
            (ChatPage(self.session, mode='public'), tr('Public chat'), tr('Public chat')),
            (ChatPage(self.session, mode='private'), tr('Private chat'), tr('Private conversations')),
            (LocationPage(self.session, self._bridge), tr('Geochats'), tr('Location channels')),
            (ContactsPage(self.session, self._bridge, self._contact_peers, self._contact_nodes),
             tr('Contacts'), tr('Contacts')),
            (BitPage(self.session), tr('Status'),
             tr('Bitchat: the state of the bridge, the log')),
            (JournalPage(self.session, storage_allowed=not self._bridge.cfg.privacy_mode), tr('Journal'), tr('Journal')),
            (SettingsPage(self.session, self._bridge), tr('Settings'), tr('Settings')),
        )
        for page, label, title in tabs:
            page.setProperty("tabTitle", title)
            self.pages.append(page)
            index = self.tabs.addTab(self._scrollable(page), label)
            self.tabs.setTabToolTip(index, title)
        self.tabs.tabBar().setExpanding(False)
        root.addWidget(self.tabs, 1)
        self.setCentralWidget(central)
        self._wire_devices()
        self.settings = next(page for page in self.pages if isinstance(page, SettingsPage))
        self.settings.appearance_form.insertRow(0, tr('Interface language'), self._build_language_row())
        self.settings.body.insertWidget(3, UpdatesPanel(self.app_updates, tr))
        self.settings.body.insertWidget(4, self.devices.sync.public.attribution)
        self.devices.sync.public.attribution.show()
        self.devices.sync.public.presentationChanged.connect(self._remember_presentation)
        self.devices.sync.public.presentationChanged.connect(self._refresh_compose_limits)
        self.settings.themeChanged.connect(self._theme_changed)
        self.contacts_page = next(page for page in self.pages if isinstance(page, ContactsPage))
        self.contacts_page.radioBlockRequested.connect(self._set_radio_block)
        self.devices.choices.connect(self.contacts_page.refresh_contacts)
        self.devices.dashboard.review_public_queue.clicked.connect(self._open_public_queue)
        self.devices.dashboard.bluetooth_recovery.recovered.connect(self.devices._scan_phones)
        self.tabs.currentChanged.connect(self._contacts_tab_selected)
        self.tabs.currentChanged.connect(self._update_core_detail_visibility)
        self.contacts_page.book.deleteRequested.connect(self._delete_saved_contact)
        self.contacts_page.book.bulkDeleteRequested.connect(self._delete_older_contacts)
        self.contacts_page.book.set_pending(getattr(self, '_contact_delete_pending', False))
        self.settings.applyRequested.connect(self._apply_preferences)
        self.settings.passwordAction.connect(self._password_action)
        menu = QMenu(self)
        show_action = menu.addAction(tr('Open'))
        show_action.triggered.connect(self._show_from_tray)
        quit_action = menu.addAction(tr('Quit'))
        quit_action.triggered.connect(self._quit_application)
        old_menu = self._tray.contextMenu()
        self._tray.setContextMenu(menu)
        if old_menu:
            old_menu.deleteLater()
        self._update_tray()
        self._set_core_state(self._core_state)
        self._refresh_compose_limits()
        from gui.bridge_dashboard import compact_actions
        compact_actions(self)

    def _show_from_tray(self):
        """Raise and activate the existing application window."""
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_application(self):
        """Request normal application shutdown instead of close-to-tray behavior."""
        self._quitting = True
        self.close()

    def _update_tray(self):
        """Update tray for Main Window."""
        prefs = AppPreferences.from_config(self._bridge.cfg.app_preferences)
        self._tray.setVisible((prefs.close_to_tray or prefs.notifications
                               or any(getattr(prefs, key) for key in NOTICE_TEXT))
                              and QSystemTrayIcon.isSystemTrayAvailable())

    def _update_notice(self, key):
        if self._notice_throttle.allow(key, self._bridge.cfg.app_preferences, self._tray.isVisible()):
            self._tray.showMessage(bridge.APP_NAME, tr(NOTICE_TEXT[key]))

    def format_own_text(self, text):
        """Compose desktop chat text with the active attribution."""
        devices = getattr(self, 'devices', None)
        if devices is None:
            return own_message(text)
        controls = devices.sync.public
        return own_message(text, self._bridge.cfg.name, controls.show_nickname.isChecked(),
                           show_tag=controls.show_tag.isChecked())

    def _refresh_compose_limits(self):
        for page in self.pages:
            if isinstance(page, (ChatPage, LocationPage)):
                page._enabled()
            elif isinstance(page, MeshtasticChatPage):
                page._controls()

    def _theme_changed(self, value):
        """Persist only appearance and restyle the same live client and widgets."""
        selected = normalize_theme(value)
        previous = self._theme
        if selected == previous:
            return
        try:
            if self._bridge.cfg.config_path and not self._bridge.cfg.privacy_mode:
                values = bridge.load_config(self._bridge.cfg.config_path)
                values['ui_theme'] = selected
                bridge.save_config(self._bridge.cfg.config_path, values)
        except (OSError, ValueError, bridge.secure_config.ConfigError):
            self.settings.theme.blockSignals(True)
            self.settings.theme.setCurrentIndex(self.settings.theme.findData(previous))
            self.settings.theme.blockSignals(False)
            self.settings.theme_status.setText(tr('Unable to save theme'))
            return
        self.settings.theme_status.clear()
        self._theme = selected
        self._bridge.cfg.ui_theme = selected
        apply_theme(self, selected)
        from .widgets.peer_roster import PeerRoster
        for roster in self.findChildren(PeerRoster):
            roster.set_records(roster.records)

    def _apply_preferences(self, values):
        """Apply preferences for Main Window."""
        if getattr(self, '_reset_pending', False) or self._preferences_future is not None:
            return
        if self._apply_storage_mode(values.get('no_storage', self._bridge.cfg.privacy_mode)):
            return
        preferences = AppPreferences.from_config(values)
        if self._bridge.cfg.privacy_mode:
            preferences = preferences.memory_only()
        previous = AppPreferences.from_config(self._bridge.cfg.app_preferences)
        try:
            internet = InternetSettings.from_config(values.get('internet', self._bridge.cfg.internet_settings))
        except (ValueError, TypeError):
            self.settings.result.setText(tr('Invalid proxy or relay settings.'))
            return
        if preferences.close_to_tray and not QSystemTrayIcon.isSystemTrayAvailable():
            self.settings.result.setText(tr('The system tray is unavailable.'))
            return
        path = self._bridge.cfg.config_path
        try:
            if not self._bridge.cfg.privacy_mode:
                set_login_start(preferences.start_at_login)
            if path:
                cfg = bridge.load_config(path)
                cfg['app_preferences'] = preferences.values()
                cfg['internet_settings'] = internet.values()
                bridge.save_config(path, cfg)
        except (OSError, ValueError, bridge.secure_config.ConfigError):
            with contextlib.suppress(OSError):
                set_login_start(previous.start_at_login)
            self.settings.result.setText(tr('Unable to save application settings.'))
            self.settings.restore(previous.values())
            return
        self._bridge.cfg.app_preferences = preferences.values()
        self._bridge.cfg.internet_settings = internet.values()
        self._update_tray()
        if isinstance(self._bridge, DesktopSession) and self._bridge.loop and self._bridge.loop.is_running():
            self._pending_preferences_values = copy.deepcopy(self.settings.values())
            self.settings.set_applying(True)
            self._preferences_future = self._bridge.call(self._bridge.apply_settings, preferences.values(), internet.values(), self._bridge.generation)
            QTimer.singleShot(50, self._preferences_applied)
        else:
            self.settings.mark_applied()
            self.settings.result.setText(tr('Applied'))

    def _preferences_applied(self):
        """Complete the submitted settings snapshot while retaining later edits."""
        if getattr(self, '_reset_pending', False):
            return
        future = self._preferences_future
        if future is None:
            return
        if not future.done():
            QTimer.singleShot(50, self._preferences_applied)
            return
        self._preferences_future = None
        self.settings.set_applying(False)
        failed = future.cancelled() or future.exception() is not None
        if not failed:
            self.settings.mark_applied(self._pending_preferences_values)
        self.settings.result.setText(tr('Unable to apply application settings.') if failed else tr('Applied'))

    # --------------------------------------------------------- engine glue
    def _wire_devices(self) -> None:
        """Connect the two pages to the searcher and to the engine.

        The pages only ask; the window owns the searcher (threads) and the
        engine session, so a restart keeps working without touching pages.
        """
        self.radio = next((page for page in self.pages
                           if isinstance(page, RadioPage)), None)
        self.bit = next((page for page in self.pages
                         if isinstance(page, BitPage)), None)
        self.chat = next(page for page in self.pages if isinstance(page, ChatPage) and page.mode == 'private')
        self.public_chat = next(page for page in self.pages if isinstance(page, ChatPage) and page.mode == 'public')
        self.blocklist = next(page for page in self.pages if isinstance(page, ContactsPage)).blocklist
        self.blocklist.changed.connect(self._set_blocklist)
        for page in (self.chat, self.public_chat):
            page.attach_runtime(self._bridge if isinstance(self._bridge, DesktopSession) else None)
        self.devices = self.radio      # the old name, still used below
        self.devices.attach(self.finder)
        # The header's "Start bridge" button follows the same rule as step 5
        # of the page: whatever is chosen changes the answer.
        self.devices.choices.connect(self._check_start_enabled)
        # The page refreshes its own step 5 when its choice changes (a phone
        # confirmed by "Confirm" is not a window event): the header's button
        # then follows the page instead of staying grey.
        self.devices.choices.connect(self.devices._on_choices_changed)
        self.devices.config_path = (self._bridge.cfg.config_path
                                    or "config.json")
        cfg = self._bridge.cfg
        self.devices.sync.restore_settings({'direction': cfg.sync_direction, 'mode': cfg.sync_mode,
                                              'interval': cfg.sync_interval})
        # Nothing is pre-selected from the config file: a start must follow
        # the owner's own presses, exactly like the console menu.  Only a
        # radio named on the command line is shown as already chosen, because
        # that is an explicit instruction from the same command line.
        if cfg.preselect and cfg.transport:
            self.devices.set_transport(cfg.transport)
            if cfg.chat_target:
                self.devices.set_chat(cfg.chat_target)
        self._restore_choices()
        self.devices.sync.settingsChanged.connect(self._remember_sync)
        self.devices.sync.settingsChanged.connect(self._check_start_enabled)
        self.devices.sync.settingsChanged.connect(self._show_chat_route)
        self._show_chat_route()
        self.devices.choices.connect(self._remember_devices)
        self.devices.chat_picked.connect(self._devices_chat)
        self.finder.radios.connect(self.devices.on_radios)
        self.finder.radios_partial.connect(self.devices.on_radios_partial)
        self.finder.radios_failed.connect(self.devices.on_radios_failed)
        self.finder.chats.connect(self.devices.on_chats)
        self.finder.chats_failed.connect(self.devices.on_chats_failed)
        # The phone is searched and confirmed on the same tab now: every
        # search of the hardware belongs to the page that starts the bridge.
        self.finder.phones.connect(self.devices.on_phones)
        self._dev_watch = QTimer(self)
        self._dev_watch.setInterval(200)
        self._dev_watch.timeout.connect(self._sync_devices)
        self._dev_watch.start()

    def _application_update_route(self):
        """Use the saved relay privacy policy for the independent release check."""
        settings = InternetSettings.from_config(self._bridge.cfg.internet_settings)
        if not settings.enabled:
            return False
        if not settings.tor:
            return None
        try:
            endpoint = self._bridge._network_proxy('tor')
        except ValueError:
            return False
        host, port = endpoint.rsplit(':', 1)
        return host.strip('[]'), int(port)

    def _show_chat_route(self):
        """Update chat controls for the current mutually exclusive bridge route."""
        settings = self.devices.sync
        self.bit.set_profile('private', (self.devices.phone or {}).get('nickname', ''))

    def reset_connections(self):
        """Reset connections for Main Window."""
        self.wipe_application()



    def _contacts_tab_selected(self, _index):
        """Refresh the visible roster from current radio snapshots when opened."""
        if self.tabs.currentWidget() is self.contacts_page:
            self.contacts_page.refresh_contacts()

    def _contact_peers(self):
        """Read the same authenticated phones available to the bridge picker."""
        devices = getattr(self, 'devices', None)
        return getattr(devices, '_observed_phones', ()) or getattr(devices, '_phone_items', ())

    def _contact_nodes(self):
        """List radio participants from the pickers and the current engine snapshot."""
        page = getattr(self, 'radio', None)
        nodes = [dict(id=(row.get('target') or {}).get('node'), name=row.get('label'))
                 for row in getattr(page, '_node_items', ())]
        if page is not None:
            for card in page.dashboard.nodes.values():
                nodes.extend(card.state.get('nodes', ()))
        for page in getattr(self, 'pages', ()):
            if isinstance(page, MeshtasticChatPage):
                nodes.extend(page.state.get('nodes', ()))
        nodes.extend(getattr(self._bridge, 'dashboard_state', {}).get('nodes', ()))
        return nodes

    def _public_command(self, command, *args, done):
        """Execute once on the client owner and ignore results after profile replacement."""
        runtime = self._bridge
        if not isinstance(runtime, DesktopSession) or getattr(self, '_reset_pending', False):
            done(None, True)
            return
        function = dict(public_queue_review=runtime.public_bridge.review,
                        public_queue_action=runtime.public_bridge.queue_action,
                        public_block=runtime.update_relay_blocks)[command]
        if not runtime.loop or not runtime.loop.is_running():
            if runtime.client_alive:
                done(None, True)
                return
            try:
                result = function(*args)
            except (OSError, ValueError, RuntimeError, bridge.secure_config.ConfigError):
                done(None, True)
            else:
                done(result, False)
            return
        generation = runtime.generation
        try:
            future = runtime.call(function, *args)
        except RuntimeError:
            done(None, True)
            return

        def poll():
            """Deliver the completed result on Qt without blocking its event loop."""
            if runtime is not self._bridge or generation != runtime.generation or getattr(self, '_reset_pending', False):
                return
            if not future.done():
                QTimer.singleShot(50, poll)
            elif future.cancelled() or future.exception():
                done(None, True)
            else:
                done(future.result(), False)

        QTimer.singleShot(0, poll)

    def _open_public_queue(self):
        """Open the public forwarding review independently of chat or bridge state."""
        dialog = PublicQueueDialog(self, tr, self._public_command)
        dialog.open()
        dialog.load()

    def _set_blocklist(self, entries):
        """Commit a participant block before updating its forwarding state in the roster."""
        self._change_relay_blocks(entries)

    def _set_radio_block(self, node, blocked):
        """Apply a public-radio sender rule by exact Meshtastic ID."""
        self._change_relay_blocks(None, node, blocked)

    def _change_relay_blocks(self, *args):
        """Keep the identity controls pending until the protected policy is committed."""
        book = self.contacts_page.book
        if book.pending:
            return
        book.set_pending(True)

        def completed(_result, error):
            """Reconcile committed blocks and leave administrator chats available."""
            contacts = self.contacts_page
            contacts.book.set_pending(False)
            contacts.book.note.setText(tr('Unable to save contact settings') if error else '')
            self.blocklist.set_entries(self._bridge.cfg.relay_blocklist)
            contacts.refresh_contacts()
            if hasattr(self, 'devices'):
                self.devices.on_phones(list(self._contact_peers()))

        self._public_command('public_block', *args, done=completed)

    def _remember_devices(self):
        """Remember devices for Main Window."""
        if (getattr(self, '_rebuilding', False) or getattr(self, '_reset_pending', False)
                or getattr(self, '_contact_delete_pending', False)):
            return
        previous = {row.get('peer'): row for row in self._own_choices.get('known_phones', ())}
        observed = self._contact_peers()
        for phone in observed:
            old = previous.get(phone.get('peer'))
            if old is not None:
                phone['added_at'] = old.get('added_at')
                phone['identity_verified'] = old.get('identity_verified', False)
            elif self.devices._phone_confirmed and self.devices.phone and phone.get('peer') == self.devices.phone.get('peer'):
                phone.setdefault('added_at', time.time())
        self._own_choices.update(transport=self.devices.transport, chat=self.devices.chat,
                                 phone=self.devices.phone,
                                 phone_confirmed=self.devices._phone_confirmed,
                                 confirmed_phones=set(self.devices._confirmed_phones),
                                 known_phones=[dict(phone) for phone in observed if phone.get('verified') is not False])
        if self.devices._phone_confirmed and self.devices.phone:
            peer = self.devices.phone.get('peer')
            if peer:
                previous_contact = self._bridge.cfg.contact_book.get(peer)
                added = previous_contact.get('added_at') if previous_contact is not None else time.time()
                verified = previous_contact.get('identity_verified', False) if previous_contact else False
                self._bridge.cfg.contact_book[peer] = {**(previous_contact or {}), **self.devices.phone,
                    'added_at': added, 'identity_verified': verified}
        self._bridge.cfg.saved_choices = copy.deepcopy(self._own_choices)
        if self._bridge.alive and not self.devices._refreshing_phones:
            phone = self.devices.phone or {}
            self._bridge.cfg.bitchat_peer = phone.get('peer')
            self._bridge.cfg.bitchat_key = phone.get('signing_pub')
            self._bridge.cfg.bitchat_nickname = phone.get('nickname', '')
            self._bridge.cfg.bitchat_fingerprint = phone.get('fingerprint', '')
            self._remember_sync()
        self._schedule_save()
        if hasattr(self, 'contacts_page'):
            self.contacts_page.refresh_contacts()
        diagnostics.JOURNAL.note('DEBUG', 'bridge.devices.updated')

    def _delete_saved_contact(self, contact):
        """Confirm one offline or online contact independently of bridge presence."""
        if getattr(self, '_contact_delete_pending', False) or getattr(self, '_reset_pending', False):
            return
        saved = contact.get('saved', True)
        warning = ('Delete this saved contact and its verification? Nearby discovery may find it again.'
                   if saved else 'Forget this previously discovered participant? Nearby discovery may find it again.')
        if confirm_once(self, tr('Delete contact'), tr(warning) + '\n\n' + contact['name'] + '\n' + contact['key']):
            self._remove_contacts([dict(contact, discovered=not saved)])

    def _delete_older_contacts(self, contacts, cutoff):
        """Send the contact book's confirmed age-based selection to its owner."""
        self._remove_contacts(contacts, cutoff)

    def _remove_contacts(self, contacts, cutoff=None):
        """Dispatch to the active client loop or remove locally when no client is running."""
        if getattr(self, '_contact_delete_pending', False) or getattr(self, '_reset_pending', False):
            return
        runtime = self._bridge
        self._contact_delete_pending = True
        self.contacts_page.book.set_pending(True)
        if not runtime.client_alive:
            try:
                result = runtime.forget_contacts_offline(contacts, cutoff)
            except (RuntimeError, ValueError, OSError, bridge.secure_config.ConfigError):
                result = None
            self._finish_contact_removal(result, cutoff is not None)
            return
        try:
            future = runtime.call(runtime.forget_contacts, contacts, cutoff)
        except RuntimeError:
            self._finish_contact_removal(None, cutoff is not None)
            return
        generation = runtime.generation

        def completed():
            """Ignore stale worker callbacks after profile replacement."""
            if (getattr(self, '_reset_pending', False) or runtime is not self._bridge
                    or generation != runtime.generation):
                return
            if not future.done():
                QTimer.singleShot(50, completed)
                return
            result = None if future.cancelled() or future.exception() else future.result()
            self._finish_contact_removal(result, cutoff is not None)

        QTimer.singleShot(0, completed)

    def _finish_contact_removal(self, result, bulk):
        """Reconcile UI choices once and persist the remaining protected contact book."""
        book = self.contacts_page.book
        peers = set(result['deleted']) if result else set()
        if not peers:
            self._contact_delete_pending = False
            book.set_pending(False)
            text = (tr('Contacts deleted · {deleted}. Skipped or failed · {failed}.', deleted=0, failed=result['failed'])
                    if bulk and result else tr('Unable to delete contact'))
            book.note.setText(text)
            return
        self._save_timer.stop()
        choices = self._own_choices
        choices['known_phones'] = [row for row in choices.get('known_phones', ()) if row.get('peer') not in peers]
        choices['confirmed_phones'] = {identity for identity in choices.get('confirmed_phones', ())
                                       if identity and identity[0] not in peers}
        self.devices._confirmed_phones = {identity for identity in self.devices._confirmed_phones if identity[0] not in peers}
        if self.devices.phone and self.devices.phone.get('peer') in peers:
            self.devices.forget_phone()
        if (choices.get('phone') or {}).get('peer') in peers:
            choices.update(phone=None, phone_confirmed=False)
        self.contacts_page.live = tuple(row for row in self.contacts_page.live if row.get('peer') not in peers)
        self.devices.on_phones([row for row in self._contact_peers() if row.get('peer') not in peers])
        self._bridge.cfg.saved_choices = copy.deepcopy(choices)
        try:
            cfg = self._bridge.cfg
            if cfg.config_path and not cfg.privacy_mode:
                saved = bridge.load_config(cfg.config_path)
                saved.update(internet_contacts=copy.deepcopy(cfg.internet_contacts),
                             contact_book=copy.deepcopy(cfg.contact_book),
                             relay_blocklist=copy.deepcopy(cfg.relay_blocklist), gui_session=copy.deepcopy(choices),
                             autonomy=copy.deepcopy(cfg.autonomy))
                if saved.get('bitchat_peer') in peers:
                    saved['bitchat_peer'] = saved['bitchat_target'] = ''
                bridge.save_config(cfg.config_path, saved)
                self._last_saved_choices = copy.deepcopy(choices)
            text = (tr('Contacts deleted · {deleted}. Skipped or failed · {failed}.', deleted=len(peers), failed=result['failed'])
                    if bulk else tr('Contact deleted'))
        except (OSError, ValueError, bridge.secure_config.ConfigError):
            text = tr('Contact removed for this session; unable to save the change')
        self._contact_delete_pending = False
        book.set_pending(False)
        book.note.setText(text)
        self.blocklist.set_entries(self._bridge.cfg.relay_blocklist)
        self.settings._refresh_contacts()
        self.contacts_page.refresh_contacts()

    def _remember_sync(self):
        """Remember sync for Main Window."""
        if getattr(self, '_reset_pending', False) or getattr(self, '_confirming_public_start', False):
            return
        if self._bridge.alive and self.devices.route_readiness().public:
            self._approve_public_start()
        self._own_choices['sync'] = self.devices.sync.settings()
        self.devices.sync.configure(self._bridge.cfg, self.devices.route_readiness())
        self.devices._apply_enabled()
        if self._bridge.alive and self._bridge.loop and self._bridge.loop.is_running():
            # Revoke buffered private sends immediately, before the async policy update.
            if self._bridge.mesh and not self._bridge.cfg.private_enabled:
                self._bridge.mesh.private_mode_enabled = False
            if not self._bridge.cfg.public_settings.get('enabled'):
                self._bridge.public_bridge.stop()
            self._bridge.apply_profile()
        self._schedule_save()
        diagnostics.JOURNAL.note('DEBUG', 'bridge.settings.updated')

    def _remember_presentation(self):
        """Save new prefixes separately from the applied bridge route."""
        if getattr(self, '_reset_pending', False):
            return
        self._own_choices['sync'] = self.devices.sync.settings()
        public = self.devices.sync.public
        flags = dict(show_tag=public.show_tag.isChecked(), show_nickname=public.show_nickname.isChecked())
        self._bridge.cfg.public_settings.update(flags)
        if isinstance(self._bridge, DesktopSession) and self._bridge.loop and self._bridge.loop.is_running():
            try:
                self._bridge.call(self._bridge.apply_presentation)
            except RuntimeError:
                # The client can stop between reading the loop and submitting the update.
                # Startup reads the saved presentation flags.
                pass
        self._schedule_save()

    def _schedule_save(self):
        """Schedule save for Main Window."""
        if not getattr(self, '_rebuilding', False) and self._own_choices != self._last_saved_choices:
            self._save_timer.start()

    def _save_choices(self):
        """Save choices for Main Window."""
        self._save_timer.stop()
        if getattr(self, '_reset_pending', False):
            return
        if not self._bridge.cfg.config_path:
            return
        if self._own_choices == self._last_saved_choices:
            return
        path = self.devices.config_path
        try:
            cfg = bridge.load_config(path)
            cfg['gui_session'] = copy.deepcopy(self._own_choices)
            cfg['contact_book'] = copy.deepcopy(self._bridge.cfg.contact_book)
            cfg['transport'] = dict(self.devices.transport or {})
            settings = self.devices.sync.settings()
            cfg.update(sync_direction=settings['direction'], sync_mode=settings['mode'],
                       sync_interval=settings['interval'])
            bridge.save_config(path, cfg)
            self._last_saved_choices = copy.deepcopy(self._own_choices)
        except (OSError, ValueError, bridge.secure_config.ConfigError) as exc:
            self.receive(ev.LogEvent(tr('Unable to save {path}: {exc}', path=path, exc=exc), ev.Level.ERROR))

    def _restore_choices(self) -> None:
        """Put back what the owner picked before the window was rebuilt.

        A language change throws the pages away; a radio and a chat that
        were already chosen must not go with them, or the window would look
        as if nothing had been set up (and "Start bridge" would go grey).
        """
        picked = self._own_choices
        if not picked or self.devices is None:
            return
        if picked.get('sync'):
            self.devices.sync.restore_settings(picked['sync'])
        if picked.get("transport"):
            self.devices.on_radios([picked['transport']])
            self.devices.set_transport(picked["transport"])
        if picked.get("chat"):
            self.devices.set_chat(picked["chat"])
        self.devices._confirmed_phones = {tuple(identity) for identity in picked.get('confirmed_phones', ())}
        known = picked.get('known_phones') or ([picked['phone']] if picked.get('phone') else [])
        if known:
            self.devices.on_phones([dict(row, state='offline', route_available=False) for row in known])
        if picked.get("phone"):
            self.devices.set_phone(dict(picked["phone"]))
            self.devices._phone_confirmed = self.devices.phone_identity(self.devices.phone) in self.devices._confirmed_phones

    def _search_failed(self, text: str) -> None:
        """A search broke: tell the tab that asked for it.

        The searcher has one error signal; the tab that starts the bridge
        owns every search of the hardware (radio, chats, phone), so the error
        goes there.  ``_search_failed`` is kept so the searcher's wiring does
        not change and the signal is never left unbounded.
        """
        if self.radio is not None:
            self.radio.on_failed(text)

    def _start_from_devices(self) -> None:
        """Start the bridge on what the two pages have chosen."""
        if self.devices is None:
            return
        transport = self.devices.transport
        if getattr(self, '_reset_pending', False) or getattr(self.finder, "busy", False):
            return
        if not transport or not self.devices.can_start():
            return
        # A checked peer keeps its explicit identity acceptance through restarts.
        readiness = self.devices.route_readiness()
        if readiness.missing:
            return
        if readiness.private and not self.devices.confirm_phone_before_start():
            return
        if not self.devices.sync.confirm_start(private=readiness.private):
            return
        if not self.devices.can_start() or self.devices.route_readiness() != readiness:
            return
        phone = self.devices.phone
        # An engine started from the config file (no choice made here) still
        # binds the phone confirmed on the Meshtastic tab, if it has one.
        cfg = self._bridge.cfg
        cfg.bitchat_peer = cfg.bitchat_target = cfg.bitchat_key = None
        cfg.bitchat_nickname = cfg.bitchat_fingerprint = ''
        if phone and phone.get("peer"):
            cfg.bitchat_peer = str(phone["peer"]).lower()
            cfg.bitchat_target = phone.get('target') or None
            cfg.bitchat_key = phone.get("signing_pub")
            cfg.bitchat_nickname = phone.get("nickname") or ""
            cfg.bitchat_fingerprint = phone.get("fingerprint") or ""
        # The chosen radio and chat belong to the engine, not to the widgets:
        # a rebuilt window (a language change) takes them from here.
        self._own_choices = {"sync": self.devices.sync.settings(), "transport": dict(transport),
                             "chat": dict(self.devices.chat)
                             if self.devices.chat else None,
                             "phone": dict(phone) if phone else None,
                             "phone_confirmed": self.devices._phone_confirmed,
                             "confirmed_phones": set(self.devices._confirmed_phones),
                             "known_phones": [dict(item) for item in self.devices._phone_items if item.get('verified') is not False]}
        # The engine is dialled with a fresh transport: the phone's dict
        # carries bytes (the signing key), which JSON cannot hold.
        self.start_bridge(transport=self.devices.transport, chat=self.devices.chat,
                          phone=phone)

    def _sync_devices(self) -> None:
        """Mirror explicit radio, phone and conversation choices into the current session."""
        if getattr(self, '_reset_pending', False):
            return
        """Mirror the engine's state on the pages (prompt and buttons).

        The pages cannot read the engine themselves: the session is replaced
        on every start, so the window tells them what to show.
        """
        if self.devices is None:
            return
        running = bool(self._bridge.alive)
        if running:
            # A phone bound from the console (or the config) is the page's
            # chosen phone too: the step and the header must say so.
            engine = getattr(getattr(self, "radio", None), "sync", None)
            engine = getattr(engine, "session", None)
            snapshot = engine.snapshot() if engine is not None else None
            if snapshot is not None and snapshot.bound and \
                    getattr(self.devices, "phone", None) is None:
                self.devices.set_engine_phone({
                    "peer": getattr(engine.session.ble, "bound_peer", ""),
                    "nickname": getattr(engine.session.ble,
                                        "peer_nicknames", {}).get(
                                            getattr(engine.session.ble,
                                                    "bound_peer", ""), ""),
                    "fingerprint": getattr(engine.session.ble,
                                           "peer_fingerprints", {}).get(
                                               getattr(engine.session.ble,
                                                       "bound_peer", ""), ""),
                })
            self.devices.show_prompt(self.devices.prompt_for_engine(
                self._bridge))
            return
        self.devices.show_prompt(self.devices.prompt_when_stopped())
        self.devices.set_engine_state("stopped")

    # ------------------------------------------------------------- checks
    def _devices_chat(self, chat) -> None:
        """The owner moved the chat selector: check the chat with this radio.

        A direct chat needs a node that exists on that radio; a channel must
        be enabled there.  Until now this was checked by the radio itself;
        the page asks the same question and puts the answer in the status
        line, while the engine keeps making its own final decision.
        """
        if not chat or not self.devices.transport or self.session is None:
            return
        session = self.session
        # The engine is asked only when it is running; while it is stopped
        # the page says so and the check happens at start.
        if not getattr(session, "alive", False) or \
                not getattr(session, "ble", None) or \
                not getattr(session, "mesh", None):
            self.devices.show_check(tr('The radio is not online yet: the check'
                                       ' '
                                       'runs when the bridge starts.',
                                    ))
            return
        try:
            decided = session.check_chat(chat)
        except Exception as exc:  # noqa: BLE001
            self.devices.show_check(tr('The chat was not checked: {exc}',
                                        exc=exc,
                                    ))
            return
        self.devices.show_check(decided)

    # Note: the page's chat signal is wired to the window only, never to
    # the page's own set_chat — the page has no engine to ask.

    def _make_session(self, cfg: EngineConfig) -> EngineSession:
        """One engine thread + one action layer for every page."""
        relay = EventRelay(self)
        # Every executable route uses the authenticated private client runtime.
        # The flag controls startup intent, not a second public bridge engine.
        bridge_session = DesktopSession(cfg, self)
        if cfg.desktop_client and hasattr(self.finder, 'attach_client'):
            self.finder.attach_client(bridge_session)
        bridge_session.event.connect(relay.forwarded)
        bridge_session.heartbeat.connect(relay.heartbeat)
        bridge_session.started.connect(self._on_started)
        bridge_session.stopped.connect(self._on_stopped)
        self.relay = relay
        self._bridge = bridge_session
        self.relay.forwarded.connect(self.receive)
        self.relay.heartbeat.connect(self._heartbeat)
        self.engine = EngineSession(bridge_session, self)
        return self.engine

    # -------------------------------------------------------------- layout
    def _build_language_row(self) -> QWidget:
        """Build the settings selector with the existing language values and callback."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.btn_language = QComboBox()
        self.btn_language.setObjectName("Language")
        self.btn_language.setToolTip(tr('Interface language'))
        self.btn_language.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        current = i18n.normalize(i18n.language())
        for index, (code, name) in enumerate(i18n.LANGUAGES.items()):
            self.btn_language.addItem(name, code)
            if code == current:
                self.btn_language.setCurrentIndex(index)
        self.btn_language.currentIndexChanged.connect(self._language_chosen)
        row.addWidget(self.btn_language, 0)
        holder = QWidget()
        holder.setLayout(row)
        holder.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        return holder

    def _language_chosen(self, index: int) -> None:
        """Remember the language and apply it on the next start.

        Every label of the window is built from the catalogue at creation
        time, so the page is rebuilt rather than patched: a restart keeps
        the same chosen radio and chat, and the engine is untouched.
        """
        code = self.btn_language.itemData(index)
        if not code or code == i18n.language():
            return
        bridge.apply_language(code)
        path = (getattr(self.devices, "config_path", None)
                or self._bridge.cfg.config_path)
        if path:
            bridge.save_language(path, code)
        QApplication.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if i18n.is_rtl(code)
            else Qt.LayoutDirection.LeftToRight)
        self._relabel()

    def _relabel(self) -> None:
        """Rebuild the texts of the window in the current language.

        Every label was built from ``tr()`` when the widget was created, so
        the whole top level widget is thrown away and built again: the radio,
        the chat and the phone cannot be chosen again, because nothing that
        would start the engine runs here.
        """
        self._rebuilding = True
        selected_tab = self.tabs.currentIndex()
        current_dashboard = self.radio.dashboard
        active_role = current_dashboard.value['active']
        proof = copy.deepcopy(current_dashboard.applied)
        current_card = current_dashboard.nodes[active_role]
        radio_state = copy.deepcopy(current_card.state)
        draft_endpoint = current_card.endpoint.currentData()
        draft_peer, draft_channel = current_card.peer.currentData(), current_card.channel.currentData()
        radio_page = next((page for page in self.pages if isinstance(page, MeshtasticChatPage)), None)
        radio_draft = radio_page.compose.toPlainText() if radio_page else ''
        observed = copy.deepcopy(list(self._contact_peers()))
        if hasattr(self, '_dev_watch'):
            self._dev_watch.stop()
            self._dev_watch.deleteLater()
        try:
            # The window's own title is not part of the rebuilt layout.
            self.setWindowTitle(bridge.APP_NAME)
            central = self.centralWidget()
            if central is not None:
                central.deleteLater()
            self._build_ui()
            self.devices.on_phones(observed)
            if proof:
                self.radio.dashboard.apply_profile(active_role, proof, radio_state)
                card = self.radio.dashboard.nodes[active_role]
                if draft_endpoint:
                    card.add_devices([draft_endpoint])
                card.endpoint.setCurrentIndex(card.endpoint_index(draft_endpoint))
                card.peer.setCurrentIndex(card.peer.findData(draft_peer))
                card.channel.setCurrentIndex(card.channel.findData(draft_channel))
                self.radio.sync.public.update_choices(radio_state.get('channels', ()))
                self._check_start_enabled()
            self.tabs.setCurrentIndex(selected_tab)
            new_radio_page = next(page for page in self.pages if isinstance(page, MeshtasticChatPage))
            new_radio_page.compose.setPlainText(radio_draft)
        finally:
            self._rebuilding = False

    def _build_header(self) -> QWidget:
        """Build header for Main Window."""
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.core_dot = LiveDot(size=16)
        layout.addWidget(self.core_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        titles = QWidget()
        titles_layout = QVBoxLayout(titles)
        titles_layout.setContentsMargins(0, 0, 0, 0)
        titles_layout.setSpacing(3)
        self.core_label = QLabel(status_text('stopped'))
        self.core_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.core_label.setWordWrap(True)
        self.core_label.setSizePolicy(QSizePolicy.Policy.Ignored,
                                      QSizePolicy.Policy.Preferred)
        self.core_detail = QLabel("")
        self.core_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.core_detail.setObjectName("Muted")
        self.core_detail.setWordWrap(True)
        self.core_detail.setSizePolicy(QSizePolicy.Policy.Ignored,
                                       QSizePolicy.Policy.Preferred)
        brand = QLabel(bridge.APP_NAME)
        brand.setObjectName('Brand')
        titles_layout.addWidget(brand)
        self.bridge_identity = QLabel()
        self.bridge_identity.setTextFormat(Qt.TextFormat.PlainText)
        self.bridge_identity.setObjectName('Muted')
        info = QHBoxLayout()
        info.addWidget(self.core_label, 1)
        info.addWidget(self.bridge_identity)
        titles_layout.addLayout(info)
        self.core_detail.hide()
        titles_layout.addWidget(self.core_detail)
        layout.addWidget(titles, 1)
        self.version_label = QLabel(display_version(bridge.VERSION))
        self.version_label.setObjectName('Muted')
        self.version_label.setToolTip(tr('Version: {version}', version=display_version(bridge.VERSION)))
        layout.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        # Two buttons side by side, as in the console's menu: start and stop.
        # Both are grey until the setup is done — the same rule as on the
        # page, so a beginner sees that the bridge is not ready yet instead
        # of pressing a button that only complains.
        self.btn_start = QPushButton(tr('Start bridge'))
        self.btn_start.setObjectName("Primary")
        # The header starts the bridge on what the first tab has chosen; the
        # phone confirmed there is part of that choice (see
        # ``_start_from_devices``), so the engine binds it right away.
        self.btn_start.clicked.connect(self._start_from_devices)
        self.btn_stop = QPushButton(tr('Stop bridge'))
        self.btn_stop.setObjectName('Primary')
        self.btn_stop.clicked.connect(self.stop_bridge)
        self.btn_wipe = QPushButton(tr('Wipe'))
        self.btn_wipe.setObjectName('Danger')
        self.btn_wipe.setToolTip(tr('Clear application data and close. Ctrl+Shift+Backspace wipes immediately.'))
        self.btn_wipe.clicked.connect(lambda: self.wipe_application())
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for button in (self.btn_start, self.btn_stop, self.btn_wipe):
            button.setAccessibleName(button.text())
            button.setSizePolicy(QSizePolicy.Policy.Ignored,
                                 QSizePolicy.Policy.Fixed)
            row.addWidget(button, 1)
        column = QWidget()
        column_layout = QVBoxLayout(column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(6)
        column_layout.addWidget(bar)
        column_layout.addLayout(row)
        self._header = column
        return column

    def _scrollable(self, page: QWidget) -> QScrollArea:
        """Pages scroll instead of clipping when the window is small.

        The page is pinned to the visible width (no horizontal scrolling)
        and to the height it needs at that width, so a long page scrolls
        vertically and a page with no free space (the journal) still fills
        the tab.
        """
        class _Fit(QWidget):
            """The page, kept as wide as the scroll area and as tall as it
            needs at that width."""

            def __init__(self, inner: QWidget) -> None:
                """Initialize Fit state and its owned resources."""
                super().__init__()
                self._inner = inner
                layout = QVBoxLayout(self)
                layout.setContentsMargins(0, 8, 0, 8)
                layout.addWidget(inner)

            def sizeHint(self) -> QSize:  # noqa: N802
                """Return the preferred widget dimensions for layout negotiation."""
                width = self.width() or self._inner.minimumSizeHint().width()
                return QSize(width, self._page_height(width))

            def minimumSizeHint(self) -> QSize:  # noqa: N802
                """Return the smallest dimensions supported by this layout."""
                return QSize(0, self._page_height(self.width()))

            def _page_height(self, width: int) -> int:
                """Reserve the page's minimum content height and the vertical margins."""
                return max(self._inner.minimumSizeHint().height(),
                           self._inner.heightForWidth(width)) + 16

            def resizeEvent(self, event) -> None:  # noqa: N802
                """Recalculate child geometry after the available space changes."""
                self._fit(event.size().width())
                super().resizeEvent(event)

            def showEvent(self, event) -> None:  # noqa: N802
                """Refresh layout when the widget becomes visible."""
                self._fit(self.width())
                super().showEvent(event)

            def _fit(self, width: int) -> None:
                """Fit the current state for Fit."""
                width = max(1, width)
                self._inner.setFixedWidth(width)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(_Fit(page))
        footer = getattr(page, 'fixed_footer', None)
        if footer is not None:
            if page.isAncestorOf(footer):
                margins = page.layout().contentsMargins()
                footer.setContentsMargins(margins.left(), 0, margins.right(), 0)
            wrapper = QWidget()
            layout = QVBoxLayout(wrapper)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            layout.addWidget(area, 1)
            layout.addWidget(footer)
            return wrapper
        return area

    # ------------------------------------------------------------ controls
    def _approve_public_start(self, *, new_start=False):
        """Ask for the specific open channel without overriding a ready private route."""
        from PySide6.QtCore import QSignalBlocker
        self._confirming_public_start = True
        try:
            public = self.radio.sync.public
            card = self.radio.dashboard.nodes[self.radio.dashboard.value['active']]
            if public.approve_channel(card.state, new_start=new_start):
                return True
            with QSignalBlocker(public.enabled):
                public.enabled.set_requested(False)
            self._check_start_enabled()
            return False
        finally:
            self._confirming_public_start = False

    def start_bridge(self, transport: Optional[dict] = None,
                     chat: Optional[dict] = None,
                     phone: Optional[dict] = None) -> None:
        """Start the engine.

        With no arguments it uses the config file, as old builds did.  The
        two pages pass the radio, the chat and the confirmed phone they
        collected, which is what the console menu does before ``bridge.run``.
        With no radio at all the start button does nothing but say what is
        missing.
        """
        if getattr(self, '_reset_pending', False) or self._bridge.alive:
            return
        self._last_start_error = ''
        self._check_start_enabled()
        readiness = self.radio.route_readiness()
        if not self.radio.can_start() or readiness.missing:
            diagnostics.JOURNAL.note('WARN', 'bridge.start.blocked')
            self._update_notice('notify_bridge_errors')
            return
        if readiness.public and not self._approve_public_start(new_start=True):
            readiness = self.radio.route_readiness()
            if not readiness.private:
                return
        diagnostics.JOURNAL.note('INFO', 'bridge.start.request')
        cfg = self._bridge.cfg
        self.radio.sync.configure(cfg, readiness)
        # Every start binds a phone deliberately chosen in this window: the
        # path from ``_start_from_devices`` already asked the two
        # questions, so ``start_bridge`` never asks again (a second pair
        # of dialogs looked like the start did nothing).
        self._own_device_choice = True
        wanted = (transport or (self.radio.transport if self.radio is not None
                                else None)
                  or cfg.transport)
        if not wanted:
            self.core_label.setText(status_text('not_ready'))
            self.core_dot.set_state(WARN, alive=False)
            if self.radio is not None:
                self.radio.show_prompt(tr('Press "Wi-Fi", "Bluetooth" or "USB"'
                                          ' to find the radio.'))
            return
        transport = wanted
        self._own_device_choice = False
        if transport or chat or phone:
            # The choice is made here, by the owner: the engine may bind the
            # phone and start without asking again.
            self._own_device_choice = True
            cfg.ready = True
            if chat:
                cfg.chat_target = dict(chat)
                cfg.channel = int(chat.get("index", 0)) \
                    if chat.get("kind") == "channel" else cfg.channel
            if phone and phone.get("peer"):
                cfg.bitchat_peer = str(phone["peer"]).lower()
                cfg.bitchat_target = phone.get('target') or None
                cfg.bitchat_key = phone.get("signing_pub")
                cfg.bitchat_nickname = phone.get("nickname") or ""
                cfg.bitchat_fingerprint = phone.get("fingerprint") or ""
        if transport:
            bridge.save_transport(cfg.config_path, transport)
            cfg.transport = dict(transport)
        if self.radio is not None and self.radio.transport:
            cfg.transport = dict(self.radio.transport)
        self.radio.sync.configure(cfg, readiness)
        if not isinstance(self._bridge, DesktopSession):
            self.session = self._make_session(cfg)
            for page in self.pages:
                page.set_session(self.session)
        self._last_beat = time.monotonic()
        self._link_states = {"radio": False, "phone": False}
        if self.radio is not None:
            self.radio.show_start(tr('Starting the bridge…'))
        self._set_core_state("starting")
        self._bridge.start()

    def stop_bridge(self) -> None:
        """Stop bridge for Main Window."""
        diagnostics.JOURNAL.note('INFO', 'bridge.stop.request')
        self._set_core_state("stopping")
        self.core_label.setText(status_text('stopping'))
        self.core_dot.set_state(WARN, alive=True)
        self._bridge.request_stop()

    def closeEvent(self, event) -> None:  # noqa: N802
        """Apply the window shutdown policy and drain owned work."""
        if getattr(self, '_wipe_exit', False):
            if not getattr(self, '_wipe_complete', False):
                event.ignore()
            else:
                self._tray.hide()
                event.accept()
            return
        if getattr(self, '_reset_pending', False):
            self._mode_close_requested = True
            event.ignore()
            return
        if (not self._quitting and not QApplication.instance().isSavingSession()
                and AppPreferences.from_config(self._bridge.cfg.app_preferences).close_to_tray
                and self._tray.isVisible()):
            self.hide()
            event.ignore()
            return
        updates = getattr(self, 'app_updates', None)
        if updates is not None and updates.defer_close():
            event.ignore()
            return
        # A readable buffer must not outlive the window: the engine wipes it
        # in its own stop path, so wait for that path to finish.
        if not getattr(self, '_shutdown_started', False):
            self._shutdown_started = True
            self._save_choices()
            self.centralWidget().setEnabled(False)
        if not self._radio_chat.shutdown():
            event.ignore()
            QTimer.singleShot(50, self.close)
            return
        if self._bridge.alive or getattr(self._bridge, 'client_alive', False):
            if not self._bridge.shutdown(timeout=0):
                event.ignore()
                QTimer.singleShot(250, self.close)
                return
        # Searches run on their own threads; they must end before Qt takes
        # the widgets away, or a late result would be delivered to nothing.
        if not self.finder.shutdown():
            if getattr(self.finder, "busy", False):
                event.ignore()
                QTimer.singleShot(250, self.close)
                return
        self._tray.hide()
        event.accept()

    # --------------------------------------------------------------- state
    @property
    def core_state(self) -> str:
        """Return the current engine lifecycle state used by the header and pages."""
        return self._core_state

    def _set_core_state(self, name: str) -> None:
        """Update core state and synchronize dependent Main Window state."""
        self._core_state = name
        # Two buttons, as in the console: "Start bridge" lives only while the
        # bridge is stopped, "Stop bridge" only while it runs.
        if name == "running":
            self.core_label.setText(status_text('running'))
            self.core_label.setToolTip('')
            self.core_dot.set_state(OK, alive=True)
            self.core_detail.setVisible(False)
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
        elif name in ("starting", "stopping"):
            self.core_label.setText(status_text('connecting'))
            self.core_label.setToolTip('')
            self.core_dot.set_state(WARN, alive=True)
            self.core_detail.setVisible(False)
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
        else:
            self.core_label.setText(status_text('stopped'))
            self.core_dot.set_state(IDLE_GREY, alive=False)
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)
        # What is configured wins over the plain state: a stopped bridge
        # whose radio is gone must not offer "Start bridge".
        self._check_start_enabled()
        for page in self.pages:
            page.on_core_state(name)
        self._check_start_enabled()

    def _check_start_enabled(self) -> None:
        """"Start bridge" waits until the page's steps are done.

        The page knows what is set (radio, chat, phone, sync) and answers
        ``can_start``; the header only mirrors that answer.  The tab is the
        first one in the window, so nothing can be configured on the page
        while the tab is hidden; a page shown on its own is not controlled
        by this button at all.
        """
        if self.radio is None:
            return
        from bridge_readiness import stopped_title
        nickname = bridge.safe_text.plain(self._bridge.cfg.name, limit=40)
        self.bridge_identity.setText(self.bridge_identity.fontMetrics().elidedText(
            nickname, Qt.TextElideMode.ElideRight, 120))
        self.bridge_identity.setToolTip(f'<qt>{bridge.safe_text.html(nickname)}</qt>' if nickname else '')
        readiness = self.radio.route_readiness()
        missing = readiness.missing
        ready = self._core_state == 'stopped' and self.radio.can_start()
        self.btn_start.setEnabled(ready)
        if self._core_state == 'stopped':
            failure = getattr(self,'_last_start_error','')
            restoring = getattr(self._bridge, '_resume_pending', False)
            title = 'Restoring saved bridge' if restoring else ('Failed to start the bridge.' if failure else stopped_title(missing))
            self.core_label.setText(tr(title))
            details = [tr(failure)] if failure else []
            details.extend('• ' + tr(reason) for reason in missing)
            self.core_detail.setText('' if restoring else '\n'.join(details))
            tooltip = '<br>'.join(bridge.safe_text.html(line) for line in self.core_detail.text().splitlines())
            self.core_label.setToolTip(f'<qt>{tooltip}</qt>' if tooltip else '')
            self._update_core_detail_visibility()
            self.core_dot.set_state(WARN if restoring else ERROR if missing else OK, alive=restoring or ready)
            self.btn_stop.setEnabled(restoring)
        self.btn_start.setToolTip('\n'.join(tr(reason) for reason in missing))
        self.radio.set_run_hint(ready)
        self.radio.dashboard.show_routes(readiness.private, readiness.public,
            self.radio._chosen_phone(), self.radio.sync.public.source.currentText())
        from bridge_diagnostics import context
        public = self.radio.sync.public
        proof = getattr(self._bridge.cfg,'radio_expectation',{}) or {}
        diagnostic = context(private=self.radio.sync.private_switch.isChecked(),public=public.enabled.isChecked(),
            channel=public.channel.currentData(),channel_name=public.channel.currentText(),
            source=public.source.currentData() if public.enabled.isChecked() else (self.radio.phone or {}).get('peer'),
            recipient=self.radio.sync._node,radio=proof.get('radio_id'),missing=missing)
        signature = json.dumps(diagnostic,sort_keys=True)
        if signature != getattr(self,'_readiness_logged',None):
            self._readiness_logged = signature
            diagnostics.JOURNAL.note('INFO','bridge.readiness ' + signature)

    def _update_core_detail_visibility(self, _index=None):
        """Keep the full readiness explanation on the Bridge tab."""
        self.core_detail.setVisible(self._core_state == 'stopped'
                                    and self.tabs.currentIndex() == 0
                                    and bool(self.core_detail.text()))

    def _on_started(self) -> None:
        """Handle started events for Main Window."""
        if getattr(self, '_reset_pending', False):
            return
        self._last_beat = time.monotonic()
        self.radio._dashboard_state()
        self._set_core_state("running")
        self._refresh_pages()
        self._update_link_status()

    def _update_link_status(self) -> None:
        """Update link status for Main Window."""
        if self._core_state != "running":
            return
        linked = all(self._link_states.values())
        self.core_label.setText(status_text('running') if linked
                                else status_text('connecting'))
        self.core_dot.set_state(OK if linked else WARN, alive=True)

    def _on_stopped(self, reason: str) -> None:
        """Handle stopped events for Main Window."""
        if getattr(self, '_reset_pending', False):
            return
        self._last_start_error = str(reason)[:240] if reason else ''
        self._set_core_state("stopped")
        if reason:
            self.receive(ev.LogEvent(tr('The bridge stopped: {reason}',
                                         reason=reason,
                                     ),
                                     ev.Level.ERROR))

    def _refresh_pages(self) -> None:
        """Refresh pages for Main Window."""
        snapshot = self.session.snapshot()
        if snapshot is not None:
            for page in self.pages:
                page.on_state(snapshot)

    # ------------------------------------------------------------- events
    def _heartbeat(self, gap: float) -> None:
        """Record engine liveness without treating it as transport connectivity."""
        if getattr(self, '_reset_pending', False):
            return
        self._last_beat = time.monotonic()
        self._refresh_pages()
        self._update_link_status()
        self._check_start_enabled()
        if getattr(self._bridge, '_resume_pending', False):
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self.core_label.setText(tr('Restoring saved bridge'))
        for page in self.pages:
            if isinstance(page, OverviewPage):
                page.on_heartbeat(max(0.0, float(gap)))

    def _check_liveness(self) -> None:
        """Check liveness for Main Window."""
        if getattr(self, '_reset_pending', False):
            return
        diagnostics.gui_pulse()
        if self._core_state != "running":
            return
        if self._last_beat and \
                time.monotonic() - self._last_beat > STALL_SECONDS:
            self.core_dot.set_state(ERROR, alive=True)
            self.core_label.setText(status_text('no_response'))
            self.core_label.setToolTip(tr('The engine has been silent for more '
                                           'than five seconds — see the log.'))

    def receive(self, event: ev.Event) -> None:
        """Deliver each engine event to the independent pages and header state."""
        if getattr(self, '_reset_pending', False):
            return
        if isinstance(event, ev.ClientEnvelope):
            if event.generation != getattr(self._bridge, 'generation', -1) or getattr(self, '_reset_pending', False):
                return
            event = event.event
        if isinstance(event, ev.LogEvent):
            diagnostics.JOURNAL.note('WARNING' if event.level in (ev.Level.WARN, ev.Level.ERROR) else 'INFO',
                                     'engine.log.event')
            if event.level == ev.Level.ERROR:
                self._update_notice('notify_bridge_errors')
        elif isinstance(event, ev.LinkEvent):
            diagnostics.JOURNAL.note('INFO', 'link.' + ('radio' if event.name == 'radio' else 'phone') + ('.connected' if event.connected else '.disconnected'))
        if isinstance(event, ev.LinkEvent):
            previous = self._link_states.get(event.name, False)
            if event.name == 'radio':
                if previous and not event.connected:
                    self._update_notice('notify_radio_lost')
                elif event.connected and not previous and self._radio_was_connected:
                    self._update_notice('notify_radio_restored')
                self._radio_was_connected |= event.connected
            elif event.name == 'phone' and previous and not event.connected:
                self._update_notice('notify_client_errors')
        elif isinstance(event, ev.ChatStatusEvent) and event.status == 'failed':
            diagnostics.JOURNAL.note('WARNING', 'delivery.failed')
            self._update_notice('notify_send_errors')
        elif isinstance(event, ev.InternetEvent) and event.kind == 'state' and event.values.get('status') == 'error':
            diagnostics.JOURNAL.note('WARNING', 'link.client.failed')
            self._update_notice('notify_client_errors')
        if isinstance(event, ev.ClientStateEvent):
            self.devices.sync.set_available_phones(list(event.peers))
            self.devices.on_phones(list(event.neighbors))
        if isinstance(event, ev.VerificationEvent) and event.status in ('verified', 'favorite'):
            previous_contact = self._bridge.cfg.contact_book.get(event.peer)
            record = self._bridge.cfg.internet_contacts.get(event.peer) or self._bridge._records.get(event.peer)
            if record:
                added = previous_contact.get('added_at') if previous_contact is not None else time.time()
                self._bridge.cfg.contact_book[event.peer] = {**(previous_contact or {}), **record,
                    'peer': event.peer, 'added_at': added, 'identity_verified': True}
            try:
                path = self._bridge.cfg.config_path
                if path and event.status == 'verified':
                    cfg = bridge.load_config(path)
                    cfg['internet_contacts'] = copy.deepcopy(self._bridge.cfg.internet_contacts)
                    rows = self._own_choices.setdefault('known_phones', [])
                    record = next((row for row in rows if row.get('peer') == event.peer), None)
                    if record is not None:
                        record['identity_verified'] = True
                    cfg['gui_session'] = copy.deepcopy(self._own_choices)
                    cfg['contact_book'] = copy.deepcopy(self._bridge.cfg.contact_book)
                    bridge.save_config(path, cfg)
            except (OSError, ValueError, bridge.secure_config.ConfigError):
                self.settings.result.setText(tr('Unable to save verified contacts.'))
        if isinstance(event, ev.ChatMessageEvent) and not event.outgoing:
            prefs = AppPreferences.from_config(self._bridge.cfg.app_preferences)
            if (prefs.notifications and not self.isActiveWindow() and
                    (event.private or self._bridge.cfg.name.casefold() in bridge.open_text(event.sealed).casefold())
                    and event.message_id not in self._notification_ids):
                if len(self._notification_ids) >= 1000:
                    self._notification_ids.clear()
                self._notification_ids.add(event.message_id)
                # No sender, address or message preview in an OS notification.
                self._tray.showMessage(bridge.APP_NAME, tr('New private message') if event.private else tr('New mention'))
        for page in self.pages:
            page.on_event(event)
        if isinstance(event, ev.LinkEvent):
            self._link_states[event.name] = event.connected
            self._update_link_status()
