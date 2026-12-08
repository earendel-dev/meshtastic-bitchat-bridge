"""Real Qt worker delivery, visible completion and bounded BLE discovery."""
import asyncio
import os
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
import bridge
from gui.core.search import DeviceSearch
from gui.core.session import EngineConfig
from gui.window import MainWindow

from qt_test_app import APP
from route_card_fixture import apply_radio_card


def until(predicate, seconds=3):
    """Return the current until used by test search completion."""
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        APP.processEvents()
        QTest.qWait(5)
    APP.processEvents()
    return predicate()


class SearchCompletionTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Search Completion Tests."""
        self.directory = tempfile.TemporaryDirectory()
        self.finder = DeviceSearch()
        self.window = MainWindow(EngineConfig(config_path=str(Path(self.directory.name) / 'MeshBridge.config')),
                                 autostart=False, finder=self.finder)
        self.page = self.window.radio
        self.window.show()
        self.window.tabs.setCurrentIndex(0)
        self.page.set_transport({'kind': 'tcp', 'target': '192.0.2.1'})

    def tearDown(self):
        """Release fixtures and restore process state after the test."""
        self.assertTrue(until(lambda: not self.finder.busy))
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()
        self.directory.cleanup()

    def test_worker_completion_runs_on_the_gui_thread(self):
        """Regression coverage: worker completion runs on the gui thread."""
        observed = []
        self.finder.run_queued(lambda: 42, lambda value: observed.append((value, threading.current_thread())))
        self.assertTrue(until(lambda: bool(observed)))
        self.assertEqual(observed, [(42, threading.main_thread())])

    def test_channel_result_populates_rows_stops_animation_and_keeps_choice(self):
        """Regression coverage: channel result populates rows stops animation and keeps choice."""
        entries = [{'label': 'Private channel', 'target': {'kind': 'channel', 'index': 1}}]
        nodes = [{'label': 'Radio B', 'target': {'kind': 'dm', 'node': 42}}]
        self.page.set_chat({'kind': 'dm', 'node': 42})
        with patch('gui.core.search.bridge.MeshtasticHandler') as handler, \
             patch('gui.core.search._read_chats', return_value=(entries, nodes)):
            handler.return_value._try_connect.return_value = True
            self.page._load_chats()
            self.assertTrue(self.page.line_chats.running)
            self.assertTrue(until(lambda: not self.finder.busy))
        self.assertFalse(self.page.line_chats.running)
        self.assertEqual(self.page.node_picker.count(), 1)
        self.assertEqual(self.page.chat, {'kind': 'dm', 'node': 42})
        self.assertFalse(self.page.node_picker.isVisible())  # The model owner lives in the hidden legacy container.
        self.assertTrue(self.page.dashboard.nodes['primary'].peer.isVisible())
        self.assertTrue(self.page.btn_chats.isEnabled())
        self.assertFalse(self.page._chats_busy)

    def test_channel_failure_stops_animation_and_reenables_retry(self):
        """Regression coverage: channel failure stops animation and reenables retry."""
        with patch('gui.core.search.bridge.MeshtasticHandler') as handler:
            handler.return_value._try_connect.return_value = False
            self.page._load_chats()
            self.assertTrue(until(lambda: not self.finder.busy))
        self.assertFalse(self.page.line_chats.running)
        self.assertTrue(self.page.line_chats.text)
        self.assertTrue(self.page.btn_chats.isEnabled())

    def test_phone_empty_result_stops_animation(self):
        """Regression coverage: phone empty result stops animation."""
        apply_radio_card(self.page, peer=42)
        self.assertTrue(self.page.phone_list.isEnabled())
        with patch('gui.core.search.bridge.scan_bitchat_peers', return_value=[]):
            self.page._scan_phones()
            self.assertTrue(self.page.line_phone.running)
            self.assertFalse(self.page.phone_list.isEnabled())
            self.assertTrue(until(lambda: not self.finder.busy))
        self.assertFalse(self.page.line_phone.running)
        self.assertTrue(self.page.phone_list.isEnabled())

    def test_phone_error_stops_animation(self):
        """Regression coverage: phone error stops animation."""
        apply_radio_card(self.page, peer=42)
        self.assertTrue(self.page.phone_list.isEnabled())
        with patch('gui.core.search.bridge.scan_bitchat_peers', side_effect=TimeoutError('probe deadline')):
            self.page._scan_phones()
            self.assertTrue(until(lambda: not self.finder.busy))
        self.assertFalse(self.page.line_phone.running)
        self.assertIn('probe deadline', self.page.line_phone.text)
        self.assertTrue(self.page.phone_list.isEnabled())

    def test_queued_results_are_delivered_on_the_gui_thread(self):
        """Regression coverage: queued results are delivered on the gui thread."""
        release = threading.Event()
        observed = []
        self.finder.run_queued(lambda: release.wait(1), lambda _: observed.append(threading.current_thread()))
        self.finder.run_queued(lambda: 1, lambda _: observed.append(threading.current_thread()), queued=True)
        release.set()
        self.assertTrue(until(lambda: len(observed) == 2))
        self.assertEqual(observed, [threading.main_thread()] * 2)

    def test_shutdown_retains_worker_until_result_cleanup_and_suppresses_ui_delivery(self):
        """Regression coverage: shutdown retains worker until result cleanup and suppresses ui delivery."""
        release = threading.Event()
        observed = []
        self.finder.run_queued(lambda: release.wait(1), observed.append)
        self.assertFalse(self.finder.shutdown())
        release.set()
        self.assertTrue(until(lambda: not self.finder._threads))
        self.assertFalse(observed)
        self.assertFalse(self.finder._callbacks)
        self.assertTrue(self.finder.shutdown())


class ProbeDeadlineTests(unittest.IsolatedAsyncioTestCase):
    async def test_probe_passes_fresh_device_to_backend_without_address_rescan(self):
        """Regression coverage: probe passes fresh device to backend without address rescan."""
        device = SimpleNamespace(address='test-only', details={'live': True})
        client = Mock(connect=AsyncMock(side_effect=OSError('test boundary')), disconnect=AsyncMock())
        with patch.object(bridge, 'BleakClient', return_value=client) as factory:
            await bridge._identify_phone(device.address, b'', device=device)
        self.assertIs(factory.call_args.args[0], device)
        client.disconnect.assert_awaited_once()

    async def test_client_creation_failure_does_not_leave_connecting_flag(self):
        """Regression coverage: client creation failure does not leave connecting flag."""
        handler = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'test')
        with patch.object(bridge, 'BleakClient', side_effect=OSError('adapter unavailable')):
            await handler.connect(Mock(address='test-only'))
        self.assertFalse(handler.connecting)
        self.assertFalse(handler.connected)

    async def test_stalled_connect_is_closed_with_a_bounded_result(self):
        """Regression coverage: stalled connect is closed with a bounded result."""
        async def stall():
            """Return the current stall used by test stalled connect is closed with a bounded result."""
            await asyncio.Event().wait()
        client = Mock(connect=AsyncMock(side_effect=stall), disconnect=AsyncMock())
        with patch.object(bridge, 'BleakClient', return_value=client), \
             patch.object(bridge, 'PHONE_PROBE_TIMEOUT', .02):
            result = await bridge._identify_phone('test-only', b'')
        self.assertIsNone(result['peer'])
        self.assertIn('TimeoutError', result['error'])
        client.disconnect.assert_awaited_once()

    async def test_cancelled_probe_closes_partial_connection(self):
        """Regression coverage: cancelled probe closes partial connection."""
        client = Mock(connect=AsyncMock(side_effect=asyncio.CancelledError), disconnect=AsyncMock())
        with patch.object(bridge, 'BleakClient', return_value=client):
            with self.assertRaises(asyncio.CancelledError):
                await bridge._identify_phone('test-only', b'')
        client.disconnect.assert_awaited_once()


class DiscoveryEndpointTests(unittest.TestCase):
    def test_failed_first_phone_does_not_hide_second_verified_phone(self):
        """Regression coverage: failed first phone does not hide second verified phone."""
        first = SimpleNamespace(address='first', name='first')
        second = SimpleNamespace(address='second', name='second')
        adv = SimpleNamespace(service_uuids=[bridge.BITCHAT_SERVICE_UUID], service_data={},
                              local_name=None, rssi=-30)
        class Scanner:
            def __init__(self, detection_callback, **_kwargs):
                """Initialize Scanner state and its owned resources."""
                self.callback = detection_callback
            async def start(self):
                """Run the owned Scanner operation within this lifecycle."""
                self.callback(first, adv)
                self.callback(second, adv)
            async def stop(self):
                """Stop owned Scanner work and release its resources."""
                pass
        async def probe(address, _announce, **_kwargs):
            """Complete the test failed first phone does not hide second verified phone worker step on its owning execution context."""
            if address == 'first':
                await asyncio.sleep(.03)
                return {'peer': None, 'error': 'TimeoutError', 'signature_ok': False}
            return {'peer': 'b' * 16, 'nickname': 'second', 'signature_ok': True}
        with patch.object(bridge, 'BleakScanner', Scanner), \
             patch.object(bridge, '_identify_phone', side_effect=probe) as identify, \
             patch.object(bridge, '_identify_peers', side_effect=lambda candidates: candidates), \
             patch.object(bridge, '_probe_announce_packet', return_value=b''):
            found = bridge.scan_bitchat_peers(seconds=.01)
        self.assertEqual(identify.call_count, 2)
        self.assertEqual([phone['target'] for phone in found], ['second'])

    def test_successful_first_phone_survives_later_probe_deadline(self):
        """Regression coverage: successful first phone survives later probe deadline."""
        first = SimpleNamespace(address='first', name='first')
        second = SimpleNamespace(address='second', name='second')
        adv = SimpleNamespace(service_uuids=[bridge.BITCHAT_SERVICE_UUID], service_data={},
                              local_name=None, rssi=-30)
        class Scanner:
            def __init__(self, detection_callback, **_kwargs):
                """Initialize Scanner state and its owned resources."""
                self.callback = detection_callback
            async def start(self):
                """Run the owned Scanner operation within this lifecycle."""
                self.callback(first, adv)
                self.callback(second, adv)
            async def stop(self):
                """Stop owned Scanner work and release its resources."""
                pass
        async def probe(address, _announce, **_kwargs):
            """Complete the test successful first phone survives later probe deadline worker step on its owning execution context."""
            if address == 'first':
                return {'peer': 'a' * 16, 'nickname': 'first', 'signature_ok': True}
            await asyncio.Event().wait()
        with patch.object(bridge, 'BleakScanner', Scanner), \
             patch.object(bridge, '_identify_phone', side_effect=probe), \
             patch.object(bridge, '_identify_peers', side_effect=lambda candidates: candidates), \
             patch.object(bridge, 'PHONE_SEARCH_TIMEOUT', .05), \
             patch.object(bridge, '_probe_announce_packet', return_value=b''):
            found = bridge.scan_bitchat_peers(seconds=.01)
        self.assertEqual([phone['target'] for phone in found], ['first'])

    def test_phone_discovery_carries_live_scan_object_into_probe(self):
        """Regression coverage: phone discovery carries live scan object into probe."""
        device = SimpleNamespace(address='test-only', name='test')
        advertisement = SimpleNamespace(service_uuids=[bridge.BITCHAT_SERVICE_UUID],
                                        service_data={}, local_name='test', rssi=-30)
        class Scanner:
            def __init__(self, detection_callback, **_kwargs):
                """Initialize Scanner state and its owned resources."""
                self.callback = detection_callback
            async def start(self):
                """Run the owned Scanner operation within this lifecycle."""
                self.callback(device, advertisement)
            async def stop(self):
                """Stop owned Scanner work and release its resources."""
                pass
        identity = {'peer': 'a' * 16, 'nickname': 'test', 'signature_ok': True}
        with patch.object(bridge, 'BleakScanner', Scanner), \
             patch.object(bridge, '_identify_phone', AsyncMock(return_value=identity)) as probe, \
             patch.object(bridge, '_identify_peers', return_value=[]), \
             patch.object(bridge, '_probe_announce_packet', return_value=b''):
            bridge.scan_bitchat_peers(seconds=.1)
        self.assertIs(probe.call_args.kwargs['device'], device)
