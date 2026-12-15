"""Entry-point safeguards that widget-only tests cannot exercise."""
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bridge
import secure_config


class EntryPointTests(unittest.TestCase):
    def test_logging_can_start_and_truncate_without_device_access(self):
        """Regression coverage: logging can start and truncate without device access."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bridge.log'
            old = list(bridge._LOG_HANDLERS)
            try:
                bridge.setup_logging(False, str(path))
                bridge.log.warning('synthetic diagnostic')
                bridge.truncate_logs()
                self.assertEqual(path.read_text(encoding='utf-8'), '')
            finally:
                for handler in list(bridge._LOG_HANDLERS):
                    logging.getLogger().removeHandler(handler)
                    bridge.log.removeHandler(handler)
                    handler.close()
                bridge._LOG_HANDLERS[:] = old

    def test_default_protected_file_imports_legacy_settings_without_trust(self):
        """Regression coverage: default protected file imports legacy settings without trust."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'MeshBridge.config'
            path.with_name('config.json').write_text('{"language":"ru","sync_mode":"once"}', encoding='utf-8')
            cfg = bridge.load_config(str(path))
            self.assertEqual(cfg['sync_mode'], 'once')
            bridge.save_config(str(path), cfg)
            self.assertTrue(path.read_bytes().startswith(secure_config.MAGIC))

    def test_gui_rejects_unreadable_protected_config_before_hardware_start(self):
        """Regression coverage: gui rejects unreadable protected config before hardware start."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'MeshBridge.config'
            path.write_bytes(secure_config.MAGIC + b'broken')
            from gui.main import build_config
            with patch.object(bridge, 'BleakClient') as client:
                with self.assertRaises(secure_config.ConfigError):
                    build_config(['--config', str(path)])
            client.assert_not_called()
