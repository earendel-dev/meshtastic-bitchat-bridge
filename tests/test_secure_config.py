"""Regression checks for secure config."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bridge
import secure_config


@unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
class ProtectedConfigTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Protected Config Tests."""
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'config.json'

    def tearDown(self):
        """Release fixtures and restore process state after the test."""
        self.directory.cleanup()

    def test_current_user_round_trip_does_not_store_plaintext(self):
        """Regression coverage: current user round trip does not store plaintext."""
        values = {'nickname': 'private-name-123', 'key': b'x' * 32, 'chosen': [('a' * 16, b'a' * 32)]}
        secure_config.write(self.path, values)
        raw = self.path.read_bytes()
        self.assertTrue(raw.startswith(secure_config.MAGIC))
        self.assertNotIn(b'private-name-123', raw)
        result, protected = secure_config.read(self.path)
        self.assertTrue(protected)
        self.assertEqual(result['key'], b'x' * 32)
        self.assertEqual(result['chosen'][0][1], b'a' * 32)

    def test_tampering_is_rejected(self):
        """Regression coverage: tampering is rejected."""
        secure_config.write(self.path, {'secret': 'original'})
        data = bytearray(self.path.read_bytes())
        data[-1] ^= 1
        self.path.write_bytes(data)
        with self.assertRaises(secure_config.ConfigError):
            bridge.load_config(str(self.path))
        self.assertEqual(self.path.read_bytes(), data)

    def test_failed_atomic_replace_preserves_previous_config(self):
        """Regression coverage: failed atomic replace preserves previous config."""
        secure_config.write(self.path, {'version': 1})
        prior = self.path.read_bytes()
        with patch.object(secure_config.os, 'replace', side_effect=OSError('simulated disk failure')):
            with self.assertRaises(OSError):
                secure_config.write(self.path, {'version': 2})
        self.assertEqual(self.path.read_bytes(), prior)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_encryption_failure_cannot_replace_existing_file(self):
        """Regression coverage: encryption failure cannot replace existing file."""
        secure_config.write(self.path, {'version': 1})
        prior = self.path.read_bytes()
        with patch.object(secure_config, '_crypt', side_effect=secure_config.ConfigError('unavailable')):
            with self.assertRaises(secure_config.ConfigError):
                secure_config.write(self.path, {'version': 2})
        self.assertEqual(self.path.read_bytes(), prior)

    def test_plain_legacy_file_cannot_import_trusted_phones(self):
        """Regression coverage: plain legacy file cannot import trusted phones."""
        self.path.write_text('{"language":"en","gui_session":{"phone_confirmed":true}}', encoding='utf-8')
        cfg = bridge.load_config(str(self.path))
        self.assertEqual(cfg['language'], 'en')
        self.assertEqual(cfg['gui_session'], {})
        bridge.save_config(str(self.path), cfg)
        self.assertTrue(self.path.read_bytes().startswith(secure_config.MAGIC))

    def test_corrupt_config_is_not_silently_replaced_by_defaults(self):
        """Regression coverage: corrupt config is not silently replaced by defaults."""
        self.path.write_bytes(secure_config.MAGIC + b'invalid ciphertext')
        with self.assertRaises(secure_config.ConfigError):
            bridge.load_config(str(self.path))

