"""Default nickname generation, protected persistence and startup migration."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bridge
from client_nickname import random_nickname, resolve_nickname
from gui.main import build_config


class ClientNicknameTests(unittest.TestCase):
    def test_four_decimal_digits_include_leading_zeroes(self):
        """Regression coverage: four decimal digits include leading zeroes."""
        with patch('client_nickname.secrets.randbelow', return_value=7):
            self.assertEqual(random_nickname(), 'bridge0007')

    def test_wipe_changes_name_even_when_random_source_repeats(self):
        """Regression coverage: wipe changes name even when random source repeats."""
        with patch('client_nickname.secrets.randbelow', return_value=0):
            self.assertEqual(random_nickname('bridge0000'), 'bridge0001')
            self.assertEqual(random_nickname('MeshBridge9999'), 'bridge0000')

    def test_first_start_persists_name_restart_reuses_it_new_install_gets_own(self):
        """Regression coverage: first start persists name restart reuses it new install gets own."""
        with tempfile.TemporaryDirectory() as directory:
            first = str(Path(directory) / 'first.config')
            second = str(Path(directory) / 'second.config')
            with patch('client_nickname.secrets.randbelow', side_effect=[12, 34]) as random:
                one = build_config(['--config', first])
                restarted = build_config(['--config', first])
                other = build_config(['--config', second])
            self.assertEqual(one.name, 'bridge0012')
            self.assertEqual(restarted.name, one.name)
            self.assertEqual(other.name, 'bridge0034')
            self.assertEqual(random.call_count, 2)
            self.assertEqual(bridge.load_config(first)['name'], one.name)
            self.assertNotIn(one.name.encode(), Path(first).read_bytes())

    def test_old_default_migrates_but_custom_name_is_preserved(self):
        """Regression coverage: old default migrates but custom name is preserved."""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'MeshBridge.config')
            bridge.save_config(path, {'name': 'MeshBridge'})
            with patch('client_nickname.secrets.randbelow', return_value=5555):
                self.assertEqual(build_config(['--config', path]).name, 'bridge5555')
            saved = bridge.load_config(path)
            saved['name'] = 'North bridge'
            bridge.save_config(path, saved)
            custom = build_config(['--config', path])
            self.assertEqual(custom.name, 'North bridge')
            self.assertEqual(build_config(['--config', path]).name, 'North bridge')

    def test_legacy_generated_nickname_keeps_number_and_protected_identity(self):
        """Migrate the generated label once without replacing account data."""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'MeshBridge.config')
            original = build_config(['--config', path])
            config = bridge.load_config(path)
            config['name'] = 'MeshBridge1234'
            bridge.save_config(path, config)
            with patch('client_nickname.secrets.randbelow') as random:
                first = build_config(['--config', path])
                second = build_config(['--config', path])
            self.assertEqual(first.name, 'bridge1234')
            self.assertEqual(second.name, first.name)
            random.assert_not_called()
            saved = bridge.load_config(path)
            self.assertEqual(saved['name'], first.name)
            self.assertEqual(first.client_identity.peer, original.client_identity.peer)
            self.assertEqual(second.client_identity.peer, original.client_identity.peer)
            self.assertEqual(resolve_nickname('bridge0012'), 'bridge0012')
            self.assertEqual(resolve_nickname('MeshBridge custom'), 'MeshBridge custom')
