"""Terminal Wipe and memory-only transitions owned by the GUI lifecycle."""
import contextlib
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QVBoxLayout, QWidget
import diagnostics
import bridge
import privacy_cleanup
import secure_config
from app_preferences import AppPreferences
from desktop_integration import set_login_start
from i18n import tr
from .core.desktop import DesktopSession
from .core.session import EngineConfig
from .widgets.dialogs import confirm_once
from .widgets.passwords import PasswordChangeDialog


class PrivacyLifecycle:
    def _password_action(self, action):
        """Dispatch the requested protection action through its password dialog."""
        cfg = self._bridge.cfg
        if (getattr(self, '_reset_pending', False) or cfg.privacy_mode or not cfg.config_path
                or getattr(self, '_password_future', None) is not None):
            return
        if action == 'lock':
            self.app_updates.bypass_close_check()
            self._quitting = True
            self.hide()
            self.close()
            return
        protected = secure_config.password_protected(cfg.config_path)
        if action == 'remove' and not protected:
            return
        self._save_choices()
        dialog = PasswordChangeDialog(protected, remove=action == 'remove', parent=self)
        try:
            if not dialog.exec():
                return
            self._password_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='profile-rekey')
            self._password_future = self._password_executor.submit(
                secure_config.change_password, cfg.config_path,
                None if action == 'remove' else dialog.new.text(),
                current_password=dialog.current.text() if protected else None)
            for button in self.settings.password_buttons:
                button.setEnabled(False)
            self.settings.password_status.setText('···')
            QTimer.singleShot(50, self._password_ready)
        finally:
            dialog.clear()
            dialog.deleteLater()

    def _password_ready(self):
        """Complete a password operation while guarding against terminal Wipe."""
        future = self._password_future
        if not future.done():
            QTimer.singleShot(50, self._password_ready)
            return
        self._password_future = None
        self._password_executor.shutdown(wait=False)
        if getattr(self, '_reset_pending', False) or self._bridge.cfg.privacy_mode:
            return
        self.settings.refresh_security()
        self.settings.result.setText(tr('Unable to change password. Check the current password and file access.')
                                     if future.exception() else tr('Password protection updated.'))

    def wipe_application(self, confirmed=False):
        """Wipe application for Privacy Lifecycle."""
        if getattr(self, '_wipe_exit', False):
            return
        if not confirmed and not confirm_once(self, tr('Wipe'), tr(
                'Stop all connections, delete saved application data and close the application?')):
            return
        self.app_updates.bypass_close_check()
        self._reset_pending = self._wipe_exit = self._quitting = True
        for window in QApplication.topLevelWidgets():
            if isinstance(window, QDialog):
                window.reject()
        self._wipe_future = None
        diagnostics.set_disk_enabled(False)
        self._erase_profile = self._bridge.cfg.profile_path or self._bridge.cfg.config_path
        secure_config.block_writes(self._erase_profile)
        self._bridge._closing = self._bridge._discard_events = True
        self._bridge._relay_requested = False
        for timer in (self._save_timer, self._idle_timer, self._dev_watch):
            timer.stop()
        self.finder.shutdown()
        for timer in self.centralWidget().findChildren(QTimer):
            timer.stop()
        self.chat.clear_profile()
        self.public_chat.clear_profile()
        if hasattr(self, 'contacts_page'):
            self.contacts_page.clear_profile()
        QApplication.clipboard().clear()
        self._own_choices.clear()
        self._last_saved_choices.clear()
        old = self.takeCentralWidget()
        blank = QWidget()
        layout = QVBoxLayout(blank)
        self._privacy_status = QLabel(tr('Clearing application data…'))
        self._privacy_status.setWordWrap(True)
        layout.addWidget(self._privacy_status)
        self.setCentralWidget(blank)
        if old:
            old.hide()
            old.deleteLater()
        self._finish_terminal_wipe()

    def _finish_terminal_wipe(self):
        """Clear UI references after owned work stops, then close the application."""
        if not self._radio_chat.shutdown():
            QTimer.singleShot(50, self._finish_terminal_wipe)
            return
        runtime = self._bridge
        if isinstance(runtime, DesktopSession) and runtime.client_alive:
            if self._wipe_future is None and runtime.loop and runtime.loop.is_running() and runtime._ready.is_set():
                self._wipe_future = runtime.call(runtime.wipe)
            if self._wipe_future is not None and not self._wipe_future.done():
                QTimer.singleShot(50, self._finish_terminal_wipe)
                return
            runtime.shutdown(timeout=0)
            if runtime.client_alive:
                QTimer.singleShot(50, self._finish_terminal_wipe)
                return
        elif not runtime.shutdown(timeout=0):
            QTimer.singleShot(50, self._finish_terminal_wipe)
            return
        if self.finder.shutdown() is False:
            QTimer.singleShot(50, self._finish_terminal_wipe)
            return
        with contextlib.suppress(OSError):
            set_login_start(False)
        result = privacy_cleanup.erase(self._erase_profile, runtime=getattr(self, '_privacy_runtime', None),
                                       preserve_profile_lock=True)
        self.releaseProfileLock.emit()
        self._wipe_failures = len(result.failed)
        cfg = runtime.cfg
        cfg.client_identity = None
        cfg.name = ''
        cfg.saved_choices.clear()
        cfg.internet_contacts.clear()
        cfg.relay_blocklist.clear()
        cfg.__dict__.update(EngineConfig(name='', privacy_mode=True).__dict__)
        runtime.ble = runtime.mesh = runtime.scheduler = None
        bridge._ANNOUNCE_MEMORY.clear()
        bridge._PROBE_IDENTITY.clear()
        bridge.wipe_sensitive_memory()
        self.pages.clear()
        self.radio = self.devices = self.chat = self.public_chat = self.settings = None
        diagnostics.clear_memory()
        self._wipe_complete = True
        if result.failed:
            self._privacy_status.setText(tr('Some application files could not be deleted. Connections are stopped.'))
            QTimer.singleShot(3000, self.close)
        else:
            self.close()

    def _apply_storage_mode(self, requested):
        """Apply storage mode for Privacy Lifecycle."""
        cfg = self._bridge.cfg
        if bool(requested) == cfg.privacy_mode:
            return False
        if not requested:
            self.settings.result.setText(tr('Close this session and choose a saved profile at the next start.'))
            self.settings.no_storage.setChecked(True)
            return True
        accepted = confirm_once(self, tr('No saved data'), tr(
            'Stop the bridge, delete the saved profile and start a fresh memory-only client?'))
        if getattr(self, '_wipe_exit', False):
            return True
        if not accepted:
            self.settings.no_storage.setChecked(False)
            return True
        self._reset_pending = True
        self._save_timer.stop()
        self.finder.shutdown()
        diagnostics.set_disk_enabled(False)
        cfg.profile_path = cfg.profile_path or cfg.config_path
        secure_config.block_writes(cfg.profile_path)
        with contextlib.suppress(OSError):
            set_login_start(False)
        cfg.config_path = None
        cfg.privacy_mode = True
        self.app_updates.enter_memory_only()
        self._own_choices.clear()
        self._last_saved_choices.clear()
        if isinstance(self._bridge, DesktopSession) and self._bridge.loop and self._bridge.loop.is_running():
            self._mode_future = self._bridge.call(self._bridge.enter_memory_only)
            self.centralWidget().setEnabled(False)
            QTimer.singleShot(50, self._memory_mode_ready)
        else:
            cfg.app_preferences = AppPreferences.from_config(cfg.app_preferences).memory_only().values()
            self._mode_future = None
            self._memory_mode_ready()
        return True

    def _memory_mode_ready(self):
        """Finish saved-data cleanup and rebuild the fresh memory-only session."""
        if getattr(self, '_wipe_exit', False):
            return
        if not self._radio_chat.shutdown():
            QTimer.singleShot(50, self._memory_mode_ready)
            return
        future = self._mode_future
        if future is not None and not future.done():
            QTimer.singleShot(50, self._memory_mode_ready)
            return
        if self.finder.shutdown() is False:
            QTimer.singleShot(50, self._memory_mode_ready)
            return
        result = privacy_cleanup.erase(self._bridge.cfg.profile_path, runtime=getattr(self, '_privacy_runtime', None),
                                       preserve_profile_lock=True)
        self.releaseProfileLock.emit()
        self._reset_pending = False
        if hasattr(self.finder, 'resume'):
            self.finder.resume()
        self._core_state = 'stopped'
        self._link_states = {'radio': False, 'phone': False}
        self._relabel()
        self._update_tray()
        self.centralWidget().setEnabled(True)
        state = getattr(self._bridge, '_last_client_state', None)
        if state:
            self.receive(state)
            self.devices.on_phones(list(state.neighbors or state.peers))
        failed = bool(result.failed or future is not None and future.exception())
        self.settings.result.setText(tr('Memory-only mode is active; some previous files could not be deleted.')
                                    if failed else tr('Memory-only mode is active.'))
        if getattr(self, '_mode_close_requested', False):
            self.app_updates.bypass_close_check()
            self._quitting = True
            self.close()
