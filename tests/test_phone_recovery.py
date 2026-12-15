"""Exercise connection ordering and reset persistence without radio traffic."""
import asyncio
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
import bridge
from gui.core.search import Finder
from gui.core.session import EngineConfig
from gui.window import MainWindow
from gui.pages.overview import OverviewPage
from gui.core import events as ev
from i18n import tr

APP = QApplication.instance() or QApplication([])


class PhoneConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Phone Connection Tests."""
        self.ble = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'test')
        self.client = SimpleNamespace(address='test-link', is_connected=True,
                                      start_notify=AsyncMock(), stop_notify=AsyncMock())

    async def test_second_service_is_used_when_first_never_proves_identity(self):
        """Regression coverage: second service is used when first never proves identity."""
        chars = [SimpleNamespace(handle=10), SimpleNamespace(handle=20)]
        async def identity(*_args, **_kwargs):
            """Return the current identity used by test second service is used when first never proves identity."""
            return 'a' * 16 if self.ble._chars['test-link'].handle == 10 else None
        with patch.object(bridge, '_bitchat_characteristics', return_value=chars), \
             patch.object(self.ble, '_wait_for_peer', side_effect=identity):
            peer = await self.ble._open_phone_service(self.client)
        self.assertEqual(peer, 'a' * 16)
        self.assertEqual(self.ble._chars['test-link'].handle, 10)
        self.client.stop_notify.assert_awaited_once_with(chars[1])
        self.assertEqual(self.client.start_notify.await_count, 2)

    async def test_cancelled_handshake_releases_subscription(self):
        """Regression coverage: cancelled handshake releases subscription."""
        char = SimpleNamespace(handle=1)
        with patch.object(bridge, '_bitchat_characteristics', return_value=[char]), \
             patch.object(self.ble, '_wait_for_peer', side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.ble._open_phone_service(self.client)
        self.client.stop_notify.assert_awaited_once_with(char)

    async def test_known_address_waits_for_the_complete_connection(self):
        """Regression coverage: known address waits for the complete connection."""
        entered, release = asyncio.Event(), asyncio.Event()
        async def connect(device):
            """Return the current connect used by test known address waits for the complete connection."""
            entered.set()
            await release.wait()
            self.ble.connected[device.address] = self.client
        with patch.object(self.ble, 'connect', side_effect=connect):
            task = asyncio.create_task(self.ble._try_address('test-link'))
            await entered.wait()
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            release.set()
            self.assertTrue(await task)

    async def test_scanner_keeps_fresh_device_and_never_runs_a_probe(self):
        """Regression coverage: scanner keeps fresh device and never runs a probe."""
        device = SimpleNamespace(address='fresh-address', details={'fresh': True})
        adv = SimpleNamespace(service_uuids=[bridge.BITCHAT_SERVICE_UUID],
                              service_data={}, rssi=-40)
        async def connect(found):
            """Return the current connect used by test scanner keeps fresh device and never runs a probe."""
            self.assertIs(found, device)
            self.ble._stopping = True
        with patch.object(bridge.BleakScanner, 'discover', AsyncMock(return_value={'fresh': (device, adv)})), \
             patch.object(self.ble, 'connect', side_effect=connect), \
             patch.object(self.ble, '_resolve_bound_address', AsyncMock()) as probe, \
             patch.object(bridge.asyncio, 'sleep', AsyncMock()):
            await self.ble.scanner()
        probe.assert_not_awaited()


class ResetAndStatusTests(unittest.TestCase):
    def test_wipe_deletes_legacy_profile_and_a_new_launch_starts_empty(self):
        """Regression coverage: wipe deletes legacy profile and a new launch starts empty."""
        with tempfile.TemporaryDirectory() as directory, patch('gui.privacy_lifecycle.set_login_start'):
            path = str(Path(directory) / 'MeshBridge.config')
            bridge.save_config(path, {'bitchat_target': 'old-address',
                                      'transport': {'kind': 'tcp', 'target': 'old-radio'},
                                      'gui_session': {'known_phones': [{'peer': 'old-peer'}]}})
            window = MainWindow(EngineConfig(config_path=path, profile_path=path), autostart=False, finder=Finder())
            window._privacy_runtime = directory
            window.show()
            bridge._ANNOUNCE_MEMORY['old-peer'] = (0, 'old phone')
            window.wipe_application(confirmed=True)
            self.assertTrue(window._wipe_complete)
            self.assertFalse(window.isVisible())
            self.assertFalse(Path(path).exists())
            self.assertFalse(bridge._ANNOUNCE_MEMORY)
            self.assertFalse(bridge.load_config(path).get('gui_session'))
            window.close()

    def test_wipe_waits_for_engine_shutdown_before_deleting_files(self):
        """Regression coverage: wipe waits for engine shutdown before deleting files."""
        window = MainWindow(EngineConfig(), autostart=False, finder=Finder())
        window._reset_pending = True
        window._wipe_future = None
        with patch.object(window._bridge, 'shutdown', return_value=False), \
             patch('gui.privacy_lifecycle.QTimer.singleShot') as later, \
             patch('gui.privacy_lifecycle.privacy_cleanup.erase') as erase:
            window._finish_terminal_wipe()
        erase.assert_not_called()
        later.assert_called_once()
        window._reset_pending = False
        window.close()

    def test_live_engine_without_phone_is_not_shown_as_working(self):
        """Regression coverage: live engine without phone is not shown as working."""
        page = OverviewPage(None)
        page.on_core_state('running')
        page._set_link(ev.LinkEvent('radio', True))
        page._tick()
        self.assertEqual(page.alive_label.text(), tr('Connecting devices…'))
        page._set_link(ev.LinkEvent('phone', True))
        page._tick()
        self.assertEqual(page.alive_label.text(), tr('The bridge is running'))
        page._set_link(ev.LinkEvent('phone', False))
        page._tick()
        self.assertEqual(page.alive_label.text(), tr('Connecting devices…'))
        page.close()
