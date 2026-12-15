"""Regression checks for connection health."""
import asyncio
import threading
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

import bridge
from connection_health import SystemAwake


class LinkRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Link Recovery Tests."""
        self.loop = asyncio.get_running_loop()
        self.ble = bridge.BitchatBLEHandler(self.loop, 'test', target_address='chosen-address', target_peer='a' * 16)
        self.ble.bind_peer('a' * 16, signing_pub=b'a' * 32)
        self.mesh = bridge.MeshtasticHandler(self.loop, {'kind': 'tcp', 'target': '192.0.2.1'})
        self.client = Mock(address='chosen-address', is_connected=True)
        self.client.disconnect = AsyncMock()
        self.client.write_gatt_char = AsyncMock()
        self.ble.connected[self.client.address] = self.client
        self.ble._chars[self.client.address] = 'fake-characteristic'

    async def test_stalled_gatt_write_times_out_without_duplicate_fallback(self):
        """Regression coverage: stalled gatt write times out without duplicate fallback."""
        async def stalled(*_args, **_kwargs):
            """Return the current stalled used by test stalled gatt write times out without duplicate fallback."""
            await asyncio.Event().wait()
        self.client.write_gatt_char.side_effect = stalled
        with patch.object(bridge, 'GATT_TIMEOUT', .01):
            with self.assertRaises(asyncio.TimeoutError):
                await self.ble._write_raw(self.client, b'packet')
        self.assertEqual(self.client.write_gatt_char.await_count, 1)

    async def test_watchdog_releases_failed_link_but_retains_identity_and_buffer(self):
        """Regression coverage: watchdog releases failed link but retains identity and buffer."""
        self.ble.history_bitchat.append({'sealed': bridge.seal_text('pending private body')})
        self.ble._last_seen[self.client.address] = time.monotonic()
        self.ble._last_keepalive[self.client.address] = 0
        with patch.object(self.ble, '_write', new=AsyncMock(side_effect=OSError('link failed'))):
            await self.ble._watchdog()
        self.assertFalse(self.ble.connected)
        self.assertEqual(self.ble.bound_peer, 'a' * 16)
        self.assertEqual(self.ble.peer_keys['a' * 16], b'a' * 32)
        self.assertEqual(bridge.open_text(self.ble.history_bitchat[0]['sealed']), 'pending private body')

    async def test_clock_adjustment_does_not_disconnect_a_healthy_phone(self):
        """Regression coverage: clock adjustment does not disconnect a healthy phone."""
        now = time.monotonic()
        self.ble._last_seen[self.client.address] = now
        self.ble._last_keepalive[self.client.address] = now
        with patch.object(bridge.time, 'time', return_value=10**12):
            await self.ble._watchdog()
        self.assertIn(self.client.address, self.ble.connected)
        self.client.disconnect.assert_not_awaited()

    async def test_acknowledged_writes_keep_a_quiet_phone_link_alive(self):
        """Regression coverage: acknowledged writes keep a quiet phone link alive."""
        now = time.monotonic()
        self.ble._last_seen[self.client.address] = now - bridge.LINK_TIMEOUT - 10
        self.ble._last_successful_write[self.client.address] = now
        self.ble._last_keepalive[self.client.address] = now
        await self.ble._watchdog()
        self.assertIn(self.client.address, self.ble.connected)
        self.client.disconnect.assert_not_awaited()

    async def test_delayed_disconnect_callback_cannot_remove_a_new_client(self):
        """Regression coverage: delayed disconnect callback cannot remove a new client."""
        previous = Mock(address=self.client.address)
        self.ble._active_clients[self.client.address] = self.client
        self.ble.peer_ids[self.client.address] = 'a' * 16
        self.ble._disconnected(previous)
        self.assertIs(self.ble.connected[self.client.address], self.client)
        self.assertIn(self.client.address, self.ble.peer_ids)
        self.ble._disconnected(self.client)
        self.assertNotIn(self.client.address, self.ble.peer_ids)

    async def test_expired_watchdog_operation_cannot_close_a_new_client(self):
        """Regression coverage: expired watchdog operation cannot close a new client."""
        previous = Mock(address=self.client.address)
        self.ble._active_clients[self.client.address] = self.client
        await self.ble._drop_link(self.client.address, force=True, expected=previous)
        self.assertIs(self.ble.connected[self.client.address], self.client)
        self.client.disconnect.assert_not_awaited()

    async def test_stop_cancels_owned_connection_tasks(self):
        """Regression coverage: stop cancels owned connection tasks."""
        self.ble.connected.clear()
        async def connecting(*_args, **_kwargs):
            """Return the current connecting used by test stop cancels owned connection tasks."""
            await asyncio.Event().wait()
        with patch.object(self.ble, 'connect', side_effect=connecting):
            self.ble._start_connection(Mock(address='chosen-address'))
            await asyncio.sleep(0)
            await asyncio.wait_for(self.ble.stop(), 1)
        self.assertFalse(self.ble._connection_tasks)

    async def test_failed_post_handshake_flush_does_not_leave_ghost_connection(self):
        """Regression coverage: failed post handshake flush does not leave ghost connection."""
        self.ble.connected.clear()
        self.client.connect = AsyncMock()
        self.client.start_notify = AsyncMock()
        with patch.object(bridge, 'BleakClient', return_value=self.client), \
             patch.object(self.ble, '_open_phone_service', new=AsyncMock(return_value='a' * 16)), \
             patch.object(self.ble, '_wait_for_peer', new=AsyncMock(return_value='a' * 16)), \
             patch.object(self.ble, 'flush_undelivered', new=AsyncMock(side_effect=OSError('write failed'))):
            await self.ble.connect(Mock(address=self.client.address))
        self.assertFalse(self.ble.connected)
        self.assertFalse(self.ble.connecting)
        self.assertEqual(self.ble.bound_peer, 'a' * 16)

    async def test_selected_address_is_retained_as_a_routing_hint(self):
        """Regression coverage: selected address is retained as a routing hint."""
        self.assertIn('chosen-address', self.ble._known_addresses)

    async def test_radio_control_heartbeat_does_not_send_chat_text(self):
        """Regression coverage: radio control heartbeat does not send chat text."""
        interface = Mock()
        interface.isConnected = threading.Event()
        interface.isConnected.set()
        self.mesh.interface = interface
        await self.mesh._check_health()
        interface.sendHeartbeat.assert_called_once()
        interface.sendText.assert_not_called()

    async def test_radio_health_starts_immediately_and_keeps_a_quiet_link_active(self):
        """Regression coverage: radio health starts immediately and keeps a quiet link active."""
        async def finish_after_first_interval(seconds):
            """Return the current finish after first interval used by test radio health starts immediately and keeps a quiet link active."""
            self.assertEqual(seconds, 30)
            self.mesh._stopping = True
        with patch.object(self.mesh, '_check_health', new_callable=AsyncMock) as check, \
             patch.object(bridge.asyncio, 'sleep', side_effect=finish_after_first_interval):
            await self.mesh.health_loop()
        check.assert_awaited_once()

    async def test_disconnected_radio_is_closed_and_reconnect_is_scheduled(self):
        """Regression coverage: disconnected radio is closed and reconnect is scheduled."""
        interface = Mock()
        interface.isConnected = threading.Event()
        self.mesh.interface = interface
        with patch.object(self.mesh, '_schedule_reconnect') as reconnect, patch.object(bridge, 'truncate_logs'):
            await self.mesh._check_health()
        self.assertIsNone(self.mesh.interface)
        interface.close.assert_called_once()
        reconnect.assert_called_once()

    async def test_radio_connection_finishing_after_stop_is_closed(self):
        """Regression coverage: radio connection finishing after stop is closed."""
        interface = Mock()
        def opened():
            """Return the current opened used by test radio connection finishing after stop is closed."""
            self.mesh._stopping = True
            return interface
        with patch.object(self.mesh, '_open_interface', side_effect=opened):
            self.assertFalse(self.mesh._try_connect())
        interface.close.assert_called_once()
        self.assertIsNone(self.mesh.interface)

    async def test_reconnect_backoff_is_bounded(self):
        """Regression coverage: reconnect backoff is bounded."""
        with patch.object(self.mesh, '_try_connect', side_effect=[False, False, True]) as connect, \
             patch.object(bridge.asyncio, 'sleep', new_callable=AsyncMock) as sleep:
            await self.mesh._reconnect_loop()
        self.assertEqual(connect.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [1, 2, 4])


class PowerAssertionTests(unittest.TestCase):
    def test_awake_requirement_is_released_even_after_failure(self):
        """Regression coverage: awake requirement is released even after failure."""
        function = Mock(return_value=1)
        with patch('connection_health.ctypes.WinDLL', return_value=Mock(SetThreadExecutionState=function)):
            with self.assertRaises(ValueError):
                with SystemAwake():
                    raise ValueError('test failure')
        self.assertEqual([call.args[0] for call in function.call_args_list], [0x80000001, 0x80000000])
