"""Password protection, no-write boundaries and terminal erasure acceptance."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import bridge
import diagnostics
import privacy_cleanup
import secure_config
from gui.main import build_config
from gui.instance import ProfileInstance
from gui.widgets.passwords import UnlockDialog
from PySide6.QtCore import QLockFile, QTimer
from qt_test_app import APP

PASSWORD = 'test fixture password, not a real credential'
NEW_PASSWORD = 'another test fixture passphrase'


class ProtectedProfileTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Protected Profile Tests."""
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'MeshBridge.config'
        self.history = self.path.with_name('MeshBridge.history')
        self.queue = self.path.with_name('MeshBridge.public-seen')
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(secure_config.forget, self.path)
        self.addCleanup(secure_config.allow_writes, self.path)
        secure_config.write(self.path, {'marker': 'private-profile-marker', 'name': 'fixture'})
        secure_config.write(self.history, {'marker': 'private-history-marker'})

    def test_password_is_an_actual_second_layer_with_history_and_no_locked_overwrite(self):
        """Regression coverage: password is an actual second layer with history and no locked overwrite."""
        secure_config.change_password(self.path, PASSWORD)
        raw = self.path.read_bytes()
        self.assertTrue(raw.startswith(secure_config.PASSWORD_MAGIC))
        self.assertTrue(self.history.read_bytes().startswith(secure_config.DATA_MAGIC))
        dpapi_plain = secure_config._crypt(raw[len(secure_config.PASSWORD_MAGIC):], False)
        self.assertNotIn(b'private-profile-marker', dpapi_plain)
        self.assertNotIn(PASSWORD.encode(), dpapi_plain)
        context = secure_config._CONTEXTS[secure_config._canonical(self.path)]
        secure_config.forget(self.path)
        self.assertFalse(any(context.key))
        with self.assertRaises(secure_config.PasswordRequired):
            secure_config.read(self.path)
        with self.assertRaises(secure_config.PasswordRequired):
            secure_config.write(self.path, {'lost': True})
        with self.assertRaises(secure_config.PasswordError):
            secure_config.unlock(self.path, 'wrong password')
        self.assertEqual(self.path.read_bytes(), raw)
        secure_config.unlock(self.path, PASSWORD)
        self.assertEqual(secure_config.read(self.path)[0]['marker'], 'private-profile-marker')
        self.assertEqual(secure_config.read(self.history, profile=self.path)[0]['marker'], 'private-history-marker')

    def test_change_and_remove_require_current_password_and_preserve_data(self):
        """Regression coverage: change and remove require current password and preserve data."""
        secure_config.change_password(self.path, PASSWORD)
        original = self.path.read_bytes()
        with self.assertRaises(secure_config.PasswordError):
            secure_config.change_password(self.path, NEW_PASSWORD, current_password='wrong')
        self.assertEqual(original, self.path.read_bytes())
        secure_config.change_password(self.path, NEW_PASSWORD, current_password=PASSWORD)
        secure_config.forget(self.path)
        with self.assertRaises(secure_config.PasswordError):
            secure_config.unlock(self.path, PASSWORD)
        secure_config.unlock(self.path, NEW_PASSWORD)
        secure_config.change_password(self.path, None, current_password=NEW_PASSWORD)
        self.assertTrue(self.path.read_bytes().startswith(secure_config.MAGIC))
        self.assertTrue(self.history.read_bytes().startswith(secure_config.MAGIC))
        self.assertEqual(secure_config.read(self.history)[0]['marker'], 'private-history-marker')

    def test_authenticated_inner_cipher_rejects_modified_ciphertext(self):
        """Regression coverage: authenticated inner cipher rejects modified ciphertext."""
        secure_config.change_password(self.path, PASSWORD)
        raw = self.path.read_bytes()
        inner = bytearray(secure_config._crypt(raw[len(secure_config.PASSWORD_MAGIC):], False))
        inner[-1] ^= 1
        self.path.write_bytes(secure_config.PASSWORD_MAGIC + secure_config._crypt(bytes(inner), True))
        secure_config.forget(self.path)
        with self.assertRaises(secure_config.PasswordError):
            secure_config.unlock(self.path, PASSWORD)

    def test_public_queue_is_protected_across_password_changes(self):
        """Upgrade older queues with the same key and preserve contents on password removal."""
        payload = {'marker': 'fixture queue content'}
        secure_config.write(self.queue, payload, profile=self.path)
        legacy = self.queue.read_bytes()
        secure_config.change_password(self.path, PASSWORD)
        self.assertTrue(self.queue.read_bytes().startswith(secure_config.DATA_MAGIC))
        self.queue.write_bytes(legacy)
        secure_config.forget(self.path)
        secure_config.unlock(self.path, PASSWORD)
        self.assertTrue(self.queue.read_bytes().startswith(secure_config.DATA_MAGIC))
        secure_config.change_password(self.path, NEW_PASSWORD, current_password=PASSWORD)
        secure_config.forget(self.path)
        with self.assertRaises(secure_config.PasswordRequired):
            secure_config.read(self.queue, profile=self.path)
        secure_config.unlock(self.path, NEW_PASSWORD)
        self.assertEqual(secure_config.read(self.queue, profile=self.path), (payload, True))
        secure_config.change_password(self.path, None, current_password=NEW_PASSWORD)
        self.assertTrue(self.queue.read_bytes().startswith(secure_config.MAGIC))
        self.assertEqual(secure_config.read(self.queue, profile=self.path), (payload, True))

    def test_rekey_failure_preserves_the_profile_history_and_public_queue(self):
        """Roll back earlier replacements if writing the last companion fails."""
        secure_config.write(self.queue, {'marker': 'fixture queue content'}, profile=self.path)
        files = (self.path, self.history, self.queue)
        originals = [path.read_bytes() for path in files]
        atomic = secure_config._atomic_write

        def fail_queue(path, data):
            if path == self.queue:
                raise PermissionError('synthetic locked companion')
            return atomic(path, data)

        with patch.object(secure_config, '_atomic_write', side_effect=fail_queue):
            with self.assertRaises(PermissionError):
                secure_config.change_password(self.path, PASSWORD)
        self.assertEqual([path.read_bytes() for path in files], originals)
        self.assertEqual(set(Path(self.directory.name).iterdir()), set(files))

    def test_rekey_failure_rolls_back_both_files_without_plaintext_backup(self):
        """Regression coverage: rekey failure rolls back both files without plaintext backup."""
        originals = self.path.read_bytes(), self.history.read_bytes()
        atomic = secure_config._atomic_write
        def fail_config(path, data):
            """Return the current fail config used by test rekey failure rolls back both files without plaintext backup."""
            if path == self.path:
                raise PermissionError('synthetic locked file')
            return atomic(path, data)
        with patch.object(secure_config, '_atomic_write', side_effect=fail_config):
            with self.assertRaises(PermissionError):
                secure_config.change_password(self.path, PASSWORD)
        self.assertEqual((self.path.read_bytes(), self.history.read_bytes()), originals)
        self.assertEqual(set(Path(self.directory.name).iterdir()), {self.path, self.history})
        self.assertNotIn(secure_config._canonical(self.path), secure_config._CONTEXTS)

    def test_migration_does_not_downgrade_a_password_profile(self):
        """Keep all companions protected and readable after relocating the profile."""
        payload = {'marker': 'fixture queue content'}
        secure_config.write(self.queue, payload, profile=self.path)
        secure_config.change_password(self.path, PASSWORD)
        other = Path(self.directory.name) / 'new' / 'Relocated.config'
        history, queue = secure_config._profile_sidecars(other)
        self.addCleanup(secure_config.forget, other)
        secure_config.copy_protected_profile(self.path, other)
        self.assertEqual(self.path.read_bytes(), other.read_bytes())
        self.assertEqual(self.history.read_bytes(), history.read_bytes())
        self.assertEqual(self.queue.read_bytes(), queue.read_bytes())
        with self.assertRaises(secure_config.PasswordRequired):
            secure_config.read(queue, profile=other)
        with self.assertRaises(secure_config.PasswordRequired):
            secure_config.read(other)
        secure_config.unlock(other, PASSWORD)
        self.assertEqual(secure_config.read(history, profile=other)[0]['marker'], 'private-history-marker')
        self.assertEqual(secure_config.read(queue, profile=other), (payload, True))

    def test_migration_preserves_conflicting_destination_companions(self):
        """Refuse to attach an unrelated companion to a relocated profile."""
        other = self.path.parent / 'other.config'
        history, queue = secure_config._profile_sidecars(other)
        secure_config.write(queue, {'marker': 'unrelated fixture'})
        original = queue.read_bytes()
        with self.assertRaises(secure_config.ConfigError):
            secure_config.copy_protected_profile(self.path, other)
        self.assertEqual(queue.read_bytes(), original)
        self.assertFalse(other.exists() or history.exists())

    def test_migration_retry_preserves_the_known_companion_and_removes_partial_writes(self):
        """Keep completed companions from earlier attempts and roll back new copies on failure."""
        secure_config.write(self.queue, {'marker': 'fixture queue content'}, profile=self.path)
        other = self.path.parent / 'other.config'
        history, queue = secure_config._profile_sidecars(other)
        history.write_bytes(self.history.read_bytes())
        atomic = secure_config._atomic_write

        def fail_config(path, data, **kwargs):
            if path == other:
                raise PermissionError('synthetic locked profile')
            return atomic(path, data, **kwargs)

        with patch.object(secure_config, '_atomic_write', side_effect=fail_config):
            with self.assertRaises(PermissionError):
                secure_config.copy_protected_profile(self.path, other)
        self.assertEqual(history.read_bytes(), self.history.read_bytes())
        self.assertFalse(other.exists() or queue.exists())
        secure_config.copy_protected_profile(self.path, other)
        self.assertEqual(other.read_bytes(), self.path.read_bytes())
        self.assertEqual(queue.read_bytes(), self.queue.read_bytes())

    def test_wipe_blocks_late_writer_and_preserves_unrelated_files(self):
        """Regression coverage: wipe blocks late writer and preserves unrelated files."""
        secure_config.change_password(self.path, PASSWORD)
        unrelated = Path(self.directory.name) / 'personal-notes.txt'
        unrelated.write_text('keep', encoding='utf-8')
        release = threading.Event()
        def late_write():
            """Return the current late write used by test wipe blocks late writer and preserves unrelated files."""
            release.wait()
            try:
                secure_config.write(self.path, {'resurrected': True})
            except secure_config.ConfigError:
                return False
            return True
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(late_write)
            result = privacy_cleanup.erase(self.path, runtime=self.directory.name)
            release.set()
            self.assertFalse(future.result(2))
        self.assertFalse(result.failed)
        self.assertFalse(self.path.exists() or self.history.exists())
        self.assertEqual(unrelated.read_text('utf-8'), 'keep')

    def test_malformed_tor_owner_does_not_interrupt_profile_wipe(self):
        """Keep unverified runtime directories while removing verified profile data."""
        import tor_runtime
        owned = tor_runtime.create(self.path)
        malformed = tor_runtime.create(self.path)
        (malformed / tor_runtime.MARKER).write_text('[]', encoding='ascii')
        result = privacy_cleanup.erase(self.path, runtime=self.directory.name)
        self.assertFalse(result.failed)
        self.assertFalse(self.path.exists() or self.history.exists() or owned.exists())
        self.assertTrue(malformed.is_dir())

    def test_memory_only_start_does_not_read_saved_profile_or_write_files(self):
        """Regression coverage: memory only start does not read saved profile or write files."""
        secure_config.change_password(self.path, PASSWORD)
        secure_config.forget(self.path)
        original = self.path.read_bytes(), self.history.read_bytes()
        with patch.object(bridge, 'load_config') as read, patch.object(secure_config, 'write') as write:
            cfg = build_config(['--config', str(self.path), '--no-storage'])
        self.assertTrue(cfg.privacy_mode)
        self.assertIsNone(cfg.config_path)
        self.assertIsNotNone(cfg.client_identity)
        read.assert_not_called()
        write.assert_not_called()
        self.assertEqual((self.path.read_bytes(), self.history.read_bytes()), original)

    def test_unlock_dialog_requires_password_without_starting_any_client(self):
        """Regression coverage: unlock dialog requires password without starting any client."""
        secure_config.change_password(self.path, PASSWORD)
        secure_config.forget(self.path)
        dialog = UnlockDialog(str(self.path))
        with patch('gui.core.desktop.DesktopSession.start_client') as start:
            dialog.password.setText(PASSWORD)
            QTimer.singleShot(0, dialog.open_button.click)
            QTimer.singleShot(5000, dialog.reject)
            self.assertEqual(dialog.exec(), 1)
            start.assert_not_called()
        self.assertEqual(secure_config.read(self.path)[0]['name'], 'fixture')
        dialog.deleteLater()

    def test_memory_only_ipc_creates_no_profile_directory_or_lock(self):
        """Regression coverage: memory only ipc creates no profile directory or lock."""
        path = Path(self.directory.name) / 'must-not-exist' / 'profile.config'
        instance = ProfileInstance(path, memory_only=True)
        try:
            self.assertTrue(instance.acquire())
            self.assertFalse(path.parent.exists())
            self.assertIsNone(instance.lock)
        finally:
            instance.close()

    def test_memory_only_diagnostics_cannot_create_error_files(self):
        """Regression coverage: memory only diagnostics cannot create error files."""
        directory = Path(self.directory.name) / 'must-not-exist'
        with patch.object(diagnostics, '_crash_directory', directory), patch.object(diagnostics, '_disk_enabled', False):
            diagnostics.save_error()
        self.assertFalse(directory.exists())

    def test_cancelled_unlock_cannot_later_accept_or_retain_key(self):
        """Regression coverage: cancelled unlock cannot later accept or retain key."""
        from concurrent.futures import Future
        dialog = UnlockDialog(str(self.path))
        dialog.reject()
        completed = Future()
        completed.set_result(None)
        dialog._future = completed
        with patch.object(dialog, 'accept') as accept:
            dialog._poll()
            accept.assert_not_called()
        self.assertTrue(dialog._cancelled.is_set())
        dialog.deleteLater()

    def test_locked_wipe_deletes_without_password_and_blocks_unlock(self):
        """Regression coverage: locked wipe deletes without password and blocks unlock."""
        secure_config.change_password(self.path, PASSWORD)
        secure_config.forget(self.path)
        dialog = UnlockDialog(str(self.path))
        erase = privacy_cleanup.erase
        instance = ProfileInstance(self.path)
        self.assertTrue(instance.acquire())
        dialog.releaseProfileLock.connect(instance.release_storage_lock)
        lock_path = str(self.path) + '.lock'

        def erase_while_owned(path, **kwargs):
            contender = QLockFile(lock_path)
            self.assertFalse(contender.tryLock(0))
            result = erase(path, runtime=self.directory.name, **kwargs)
            self.assertFalse(contender.tryLock(0))
            self.assertTrue(Path(lock_path).is_file())
            return result

        with patch('gui.widgets.dialogs.confirm_once', return_value=True), \
             patch('desktop_integration.set_login_start') as login, \
             patch('privacy_cleanup.erase', side_effect=erase_while_owned):
            dialog._wipe()
        self.assertIsNone(instance.lock)
        self.assertFalse(Path(lock_path).exists())
        instance.close()
        self.assertFalse(self.path.exists() or self.history.exists())
        self.assertTrue(dialog._wiping)
        login.assert_called_once_with(False)
        with self.assertRaises(secure_config.PasswordError):
            secure_config.unlock(self.path, PASSWORD)
        dialog.deleteLater()
