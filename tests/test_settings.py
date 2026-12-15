"""Settings change real state, persist privately and survive profile lifecycle."""
import asyncio
from dataclasses import replace
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock
import itertools
import random
import i18n

import bridge
import secure_config
from app_preferences import AppPreferences
from client_identity import ClientIdentity
from gui.main import build_config
from gui.core.desktop import DesktopSession
from gui.core.events import ChatMessageEvent
from gui.core.session import EngineConfig
from gui.core.search import Finder
from gui.window import MainWindow
from qt_test_app import APP
from gui.instance import ProfileInstance
from PySide6.QtCore import QTimer
import public_history


class SettingsTests(unittest.TestCase):
    def test_language_rebuild_replaces_watcher_and_keeps_one_error_subscription(self):
        """Regression coverage: language rebuild replaces watcher and keeps one error subscription."""
        from unittest.mock import Mock
        window = MainWindow(EngineConfig(), autostart=False, finder=Finder())
        try:
            for _ in range(8):
                previous = window._dev_watch
                window._relabel()
                self.assertFalse(previous.isActive())
                self.assertTrue(window._dev_watch.isActive())
                active = [timer for timer in window.findChildren(QTimer)
                          if timer.parent() is window and timer.interval() == 200 and timer.isActive()]
                self.assertEqual(active, [window._dev_watch])
            window.radio.on_failed = Mock()
            window.finder.failed.emit('synthetic failure')
            window.radio.on_failed.assert_called_once_with('synthetic failure')
        finally:
            window.close()
    def test_verified_contact_search_uses_full_identity_and_survives_refresh(self):
        """Equal verified nicknames remain searchable without changing trusted identities."""
        cfg = EngineConfig(internet_contacts={'a' * 64: {'nickname': 'same'}, 'b' * 64: {'nickname': 'same'}})
        window = MainWindow(cfg, autostart=False, finder=Finder())
        try:
            window.settings.contact_filter.setText('b' * 32)
            self.assertTrue(window.settings.contacts.item(0).isHidden())
            self.assertFalse(window.settings.contacts.item(1).isHidden())
            window.settings._refresh_contacts()
            self.assertTrue(window.settings.contacts.item(0).isHidden())
            self.assertFalse(window.settings.contacts.item(1).isHidden())
            self.assertEqual(set(window._bridge.cfg.internet_contacts), {'a' * 64, 'b' * 64})
        finally:
            window.close()

    def test_all_preference_combinations_and_chaotic_settings_edits(self):
        """Regression coverage: all preference combinations and chaotic settings edits."""
        from i18n import tr
        old_language = i18n.language()
        self.addCleanup(i18n.set_language, old_language)
        with tempfile.TemporaryDirectory() as directory, patch('gui.window.set_login_start'), \
             patch('gui.window.QSystemTrayIcon.isSystemTrayAvailable', return_value=True):
            path = str(Path(directory) / 'profile.config')
            window = MainWindow(EngineConfig(config_path=path), autostart=False, finder=Finder())
            window._tray = MagicMock()
            window._tray.isVisible.return_value = False
            try:
                names = tuple(window.settings.checks)
                for flags in itertools.product((False, True), repeat=len(names)):
                    for key, checked in zip(names, flags):
                        window.settings.checks[key].setChecked(checked)
                    window.settings.apply_button.click()
                    self.assertNotEqual(window.settings.result.text(),
                                        tr('Unable to save application settings.'),
                                        'Settings write failed before round-trip verification')
                    saved = AppPreferences.from_config(bridge.load_config(path)['app_preferences']).values()
                    self.assertEqual(saved, dict(zip(names, flags)))
                rng = random.Random(80457592)
                for index in range(300):
                    action = rng.randrange(8)
                    if action == 0:
                        window.settings.checks[rng.choice(names)].toggle()
                    elif action == 1:
                        window.settings.tor_enabled.toggle()
                    elif action == 2:
                        window.settings.internet_enabled.toggle()
                    elif action == 3:
                        window.settings.proxy.setText(rng.choice(['127.0.0.1:9150', 'invalid', '127.0.0.1:9050']))
                    elif action == 4:
                        window.settings.relay_input.setText('wss://r' + str(rng.randrange(12)) + '.example')
                        window.settings.add_relay.click()
                    elif action == 5:
                        window.settings.apply_button.click()
                    elif action == 6:
                        i18n.set_language(rng.choice(['en', 'ru', 'zh', 'fa']))
                        window._relabel()
                    else:
                        window.settings.no_storage.setChecked(False)
                    APP.processEvents()
                    self.assertLessEqual(len(window.settings._custom_relays()), 8)
                    self.assertEqual(window.tabs.count(), 9)
                    self.assertFalse(window._bridge.alive)
                    if Path(path).exists():
                        self.assertTrue(Path(path).read_bytes().startswith(secure_config.MAGIC))
            finally:
                window._quitting = True
                window.close()
    def test_only_one_process_can_use_a_profile_and_lock_releases(self):
        """Regression coverage: only one process can use a profile and lock releases."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profile.config'
            first, second = ProfileInstance(path), ProfileInstance(path)
            try:
                self.assertTrue(first.acquire())
                self.assertFalse(second.acquire())
            finally:
                first.close()
            self.assertTrue(second.acquire())
            second.close()
    def test_restart_preserves_keys_but_plain_legacy_file_cannot_install_them(self):
        """Regression coverage: restart preserves keys but plain legacy file cannot install them."""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'profile.config')
            first = build_config(['--config', path])
            restarted = build_config(['--config', path])
            self.assertEqual(first.client_identity.peer, restarted.client_identity.peer)
            self.assertEqual(first.client_identity.protected_values(), restarted.client_identity.protected_values())
            self.assertNotIn(first.client_identity.signing_seed, Path(path).read_bytes())
            saved = bridge.load_config(path)
            self.assertNotIn('signing_seed', repr(first.client_identity))
            saved['client_identity']['noise_private'] = b'x'
            bridge.save_config(path, saved)
            with self.assertRaises(secure_config.ConfigError):
                build_config(['--config', path])

    def test_invalid_empty_identity_is_not_replaced_by_a_new_account(self):
        """Only the empty mapping used by legacy profiles requests initial identity creation."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profile.config'
            for value in (None, [], b'', '', False, 0):
                with self.subTest(value=value):
                    bridge.save_config(path, {'name': 'fixture', 'client_identity': value})
                    saved = path.read_bytes()
                    with self.assertRaises(secure_config.ConfigError):
                        build_config(['--config', str(path)])
                    self.assertEqual(path.read_bytes(), saved)

    def test_ui_applies_preferences_and_relays_without_starting_devices(self):
        """Regression coverage: ui applies preferences and relays without starting devices."""
        with tempfile.TemporaryDirectory() as directory, patch('gui.window.set_login_start') as login:
            path = str(Path(directory) / 'profile.config')
            cfg = EngineConfig(config_path=path)
            window = MainWindow(cfg, autostart=False, finder=Finder())
            try:
                window.settings.checks['start_at_login'].setChecked(True)
                window.settings.relay_input.setText('https://RELAY.EXAMPLE.ORG:443/')
                window.settings.add_relay.click()
                window.settings.apply_button.click()
                stored = bridge.load_config(path)
                self.assertTrue(stored['app_preferences']['start_at_login'])
                self.assertEqual(tuple(stored['internet_settings']['custom_relays']), ('wss://relay.example.org',))
                login.assert_called_with(True)
                self.assertFalse(window._bridge.alive)
                self.assertTrue(Path(path).read_bytes().startswith(secure_config.MAGIC))
                window.settings.proxy.setText('remote.example:9150')
                window.settings.apply_button.click()
                self.assertEqual(bridge.load_config(path)['internet_settings'], stored['internet_settings'])
            finally:
                window.close()

    def test_only_public_history_is_saved_encrypted_and_bounded(self):
        """Regression coverage: only public history is saved encrypted and bounded."""
        with tempfile.TemporaryDirectory() as directory:
            config = str(Path(directory) / 'profile.config')
            events = [ChatMessageEvent(str(index), 'peer', 'public-author', bridge.seal_text('public text'),
                        False, False, time.time()) for index in range(250)]
            events.append(ChatMessageEvent('private-id', 'private-peer', 'private-author',
                          bridge.seal_text('private secret'), True, False, time.time()))
            public_history.save(config, events, bridge.open_text)
            raw = public_history.history_path(config).read_bytes()
            for text in (b'public text', b'public-author', b'private secret', b'private-peer'):
                self.assertNotIn(text, raw)
            restored = public_history.load(config, ChatMessageEvent, bridge.seal_text)
            self.assertEqual(len(restored), 200)
            self.assertTrue(all(not event.private for event in restored))
            self.assertEqual(bridge.open_text(restored[0].sealed), 'public text')
            public_history.clear(config)
            self.assertFalse(public_history.history_path(config).exists())


class PowerPreferenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_settings_and_chat_cannot_enter_a_new_profile(self):
        """Regression coverage: stale settings and chat cannot enter a new profile."""
        session = DesktopSession(EngineConfig())
        session.generation = 1
        self.assertFalse(await session.apply_settings({'stay_awake': True}, {}, generation=0))
        self.assertFalse(session._preferences.stay_awake)
        with self.assertRaises(ValueError):
            await session._queue_chat(bridge.seal_text('old draft'), generation=0)
        self.assertFalse(session._outbox)
    async def test_awake_setting_releases_on_battery_and_when_disabled(self):
        """Regression coverage: awake setting releases on battery and when disabled."""
        session = DesktopSession(EngineConfig())
        session._relay_running = True
        assertion = MagicMock()
        with patch('gui.core.desktop.SystemAwake', return_value=assertion), \
             patch('gui.core.desktop.on_ac_power', return_value=True):
            await session.apply_preferences({'stay_awake': True})
            assertion.__enter__.assert_called_once()
        with patch('gui.core.desktop.on_ac_power', return_value=False):
            session._update_awake()
        assertion.__exit__.assert_called_once()
        self.assertIsNone(session._awake)
