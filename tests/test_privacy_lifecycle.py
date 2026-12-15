"""Adversarial GUI lifecycle: Wipe is terminal, including pending native work."""
import asyncio
from pathlib import Path
import tempfile
import time
from unittest.mock import AsyncMock, Mock, patch
import unittest

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog
from qt_test_app import APP
import bridge
import diagnostics
import secure_config
from gui.core.search import Finder
from gui.core.session import EngineConfig
from gui.core.desktop import DesktopSession
from gui.core.events import ChatMessageEvent, HistoryExpiredEvent
from gui.window import MainWindow


class HeldFinder(Finder):
    def __init__(self):
        """Initialize Held Finder state and its owned resources."""
        super().__init__()
        self.released = False

    def shutdown(self):
        """Stop owned Held Finder work and release its resources."""
        return self.released


class PrivacyLifecycleTests(unittest.TestCase):
    def make_window(self, directory, finder=None, privacy=False):
        """Return the current make window used by Privacy Lifecycle Tests."""
        path = str(Path(directory) / 'MeshBridge.config')
        cfg = EngineConfig(config_path=None if privacy else path, profile_path=path, privacy_mode=privacy)
        window = MainWindow(cfg, autostart=False, finder=finder or Finder())
        window._privacy_runtime = directory
        return window, path

    def test_worker_wipe_zeroes_key_without_forcing_global_collection(self):
        from concurrent.futures import ThreadPoolExecutor
        key = bytearray(b'x' * 32)
        with patch.object(bridge, '_BUFFER_KEY', key), ThreadPoolExecutor(max_workers=1) as worker:
            with patch('gc.collect') as collect:
                worker.submit(bridge.wipe_sensitive_memory).result(timeout=2)
                collect.assert_not_called()
            self.assertIsNone(bridge._BUFFER_KEY)
            self.assertEqual(key, bytes(32))

    def test_close_polls_the_worker_without_blocking_qt(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _path = self.make_window(directory, privacy=True)
            runtime = window._bridge
            runtime._relay_running = True
            window.show()
            with patch.object(runtime, 'shutdown', return_value=False) as shutdown:
                self.assertFalse(window.close())
                shutdown.assert_called_once_with(timeout=0)
                self.assertFalse(window.centralWidget().isEnabled())
            runtime._relay_running = False
            self.assertTrue(window.close())

    def test_wipe_waits_for_search_drain_and_never_recreates_files_or_buffer_key(self):
        """Regression coverage: wipe waits for search drain and never recreates files or buffer key."""
        with tempfile.TemporaryDirectory() as directory, patch('gui.privacy_lifecycle.set_login_start') as login:
            finder = HeldFinder()
            window, path = self.make_window(directory, finder)
            secure_config.write(path, {'name': 'private nickname'})
            secret = bridge.seal_text('private text')
            window.show()
            window.wipe_application(confirmed=True)
            self.assertFalse(getattr(window, '_wipe_complete', False))
            self.assertTrue(Path(path).exists())
            self.assertFalse(diagnostics._disk_enabled)
            finder.released = True
            window._finish_terminal_wipe()
            self.assertTrue(window._wipe_complete)
            self.assertFalse(window.isVisible())
            self.assertFalse(Path(path).exists())
            self.assertEqual(bridge.open_text(secret), '')
            with self.assertRaises(secure_config.ConfigError):
                bridge.save_config(path, {'late': True})
            window._save_choices()
            self.assertFalse(Path(path).exists())
            login.assert_called_once_with(False)
            window.close()

    def test_memory_mode_removes_profile_and_disables_all_persistent_controls(self):
        """Regression coverage: memory mode removes profile and disables all persistent controls."""
        with tempfile.TemporaryDirectory() as directory, \
             patch('gui.privacy_lifecycle.confirm_once', return_value=True), \
             patch('gui.privacy_lifecycle.set_login_start', side_effect=OSError('registry unavailable')):
            window, path = self.make_window(directory)
            secure_config.write(path, {'name': 'old nickname'})
            try:
                window.settings.no_storage.setChecked(True)
                window.settings.apply_button.click()
                self.assertTrue(window._bridge.cfg.privacy_mode)
                self.assertIsNone(window._bridge.cfg.config_path)
                self.assertFalse(Path(path).exists())
                for key in ('notifications', 'close_to_tray', 'start_at_login', 'save_public_history'):
                    check = window.settings.checks[key]
                    self.assertFalse(check.isEnabled() or check.isChecked())
                journal = next(page for page in window.pages if page.__class__.__name__ == 'JournalPage')
                self.assertFalse(journal.export_button.isEnabled())
                for _ in range(5):
                    window._remember_devices()
                    window._save_choices()
                    window.settings.apply_button.click()
                    APP.processEvents()
                self.assertFalse(Path(path).exists())
                self.assertFalse(diagnostics._disk_enabled)
            finally:
                window.close()
                secure_config.allow_writes(path)

    def test_emergency_wipe_rejects_modal_password_dialog_and_closes(self):
        """Regression coverage: emergency wipe rejects modal password dialog and closes."""
        with tempfile.TemporaryDirectory() as directory, patch('gui.privacy_lifecycle.set_login_start'):
            window, path = self.make_window(directory)
            secure_config.write(path, {'name': 'fixture'})
            window.show()
            modal = QDialog(window)
            QTimer.singleShot(20, lambda: window.wipe_application(confirmed=True))
            self.assertEqual(modal.exec(), 0)
            self.assertTrue(window._wipe_complete)
            self.assertFalse(window.isVisible())
            self.assertFalse(Path(path).exists())
            window.close()

    def test_cleanup_failure_is_reported_without_reenabling_radio_or_diagnostics(self):
        """Regression coverage: cleanup failure is reported without reenabling radio or diagnostics."""
        from privacy_cleanup import CleanupResult
        with tempfile.TemporaryDirectory() as directory, \
             patch('gui.privacy_lifecycle.set_login_start'), \
             patch('gui.privacy_lifecycle.privacy_cleanup.erase', return_value=CleanupResult(failed=[Path('fixture')])):
            window, _path = self.make_window(directory)
            window.show()
            window.wipe_application(confirmed=True)
            self.assertTrue(window._wipe_complete)
            self.assertEqual(window._wipe_failures, 1)
            self.assertFalse(diagnostics._disk_enabled)
            self.assertIsNone(window._bridge.cfg.client_identity)
            self.assertIsNone(window._bridge.ble)
            window.close()

    def test_emergency_wipe_overrides_storage_mode_confirmation(self):
        """Regression coverage: emergency wipe overrides storage mode confirmation."""
        with tempfile.TemporaryDirectory() as directory, patch('gui.privacy_lifecycle.set_login_start'):
            window, path = self.make_window(directory)
            secure_config.write(path, {'name': 'fixture'})
            def interrupted_confirmation(*_args):
                """Return the current interrupted confirmation used by test emergency wipe overrides storage mode confirmation."""
                window.wipe_application(confirmed=True)
                return False
            with patch('gui.privacy_lifecycle.confirm_once', side_effect=interrupted_confirmation):
                self.assertTrue(window._apply_storage_mode(True))
            self.assertTrue(window._wipe_complete)
            self.assertFalse(Path(path).exists())
            self.assertIsNone(window._bridge.cfg.client_identity)
            self.assertIsNone(window.settings)

    def test_close_during_memory_transition_waits_for_data_cleanup(self):
        """Regression coverage: close during memory transition waits for data cleanup."""
        with tempfile.TemporaryDirectory() as directory, \
             patch('gui.privacy_lifecycle.confirm_once', return_value=True), \
             patch('gui.privacy_lifecycle.set_login_start'):
            finder = HeldFinder()
            window, path = self.make_window(directory, finder)
            secure_config.write(path, {'name': 'fixture'})
            window.show()
            window._apply_storage_mode(True)
            window.close()
            self.assertTrue(window.isVisible())
            self.assertTrue(Path(path).exists())
            finder.released = True
            window._memory_mode_ready()
            self.assertFalse(window.isVisible())
            self.assertFalse(Path(path).exists())
            secure_config.allow_writes(path)


class MemoryRetentionTests(unittest.IsolatedAsyncioTestCase):
    async def test_expiry_removes_old_chats_and_relay_payloads_from_runtime_and_view(self):
        """Regression coverage: expiry removes old chats and relay payloads from runtime and view."""
        from gui.pages.chat import ChatPage
        session = DesktopSession(EngineConfig(privacy_mode=True, app_preferences={'save_public_history': True}))
        session._emit = Mock()
        session.ble = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'test', client_mode=True)
        stale = ChatMessageEvent('old', 'p', 'old name', bridge.seal_text('old secret'), True, False, time.time() - 901)
        fresh = ChatMessageEvent('new', 'p', 'new name', bridge.seal_text('new message'), True, False, time.time())
        session._history.extend([stale, fresh])
        session.ble.history_bitchat.extend([dict(ts=time.time() - 901, sealed=stale.sealed), dict(ts=time.time(), sealed=fresh.sealed)])
        session._expire_memory_history()
        self.assertEqual([event.message_id for event in session.chat_snapshot()], ['new'])
        self.assertEqual(len(session.ble.history_bitchat), 1)
        self.assertFalse(session._preferences.save_public_history)
        page = ChatPage(None, mode='private')
        page._messages.extend([stale, fresh])
        page.on_event(HistoryExpiredEvent(time.time() - 900))
        self.assertEqual([event.message_id for event in page._messages], ['new'])
        page.close()
        await session._stop_client_profile()
