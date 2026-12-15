"""Client links stay independent of relay selection; native requests stay bounded."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import bridge
from windows_peripheral import WindowsPeripheral, IncomingLink, MAX_REQUESTS


class MultipleLinkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Multiple Link Tests."""
        self.ble = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'test', client_mode=True)
        self.ble._write_raw = AsyncMock()

    async def asyncTearDown(self):
        """Release fixtures and restore process state after the test."""
        await self.ble.stop()

    def test_windows_address_kind_comes_from_scan_metadata(self):
        """Regression coverage: windows address kind comes from scan metadata."""
        for kind, expected in [(0, 'public'), (1, 'random')]:
            device = SimpleNamespace(details=SimpleNamespace(adv=SimpleNamespace(bluetooth_address_type=kind)))
            with patch.object(bridge.sys, 'platform', 'win32'):
                self.assertEqual(bridge._windows_endpoint_options(device), {'winrt': {'address_type': expected, 'use_cached_services': False}})
        with patch.object(bridge.sys, 'platform', 'win32'):
            self.assertEqual(bridge._windows_endpoint_options(SimpleNamespace()), {'winrt': {'use_cached_services': False}})

    async def test_client_keeps_two_phones_even_with_a_bound_relay_author(self):
        """Regression coverage: client keeps two phones even with a bound relay author."""
        first, second = 'a' * 16, 'b' * 16
        self.ble.bind_peer(first)
        clients = {}
        def create(address, **_kwargs):
            """Return the current create used by test client keeps two phones even with a bound relay author."""
            client = SimpleNamespace(address=address, connect=AsyncMock(), disconnect=AsyncMock(), is_connected=True)
            clients[address] = client
            return client
        async def identity(client):
            """Return the current identity used by test client keeps two phones even with a bound relay author."""
            peer = first if client.address == 'one' else second
            self.ble.peer_ids[client.address] = peer
            self.ble.peer_keys[peer] = b'k' * 32
            return peer
        with patch.object(bridge, 'BleakClient', side_effect=create), \
             patch.object(self.ble, '_open_phone_service', side_effect=identity):
            await self.ble.connect(SimpleNamespace(address='one'))
            await self.ble.connect(SimpleNamespace(address='two'))
        self.assertEqual(set(self.ble.connected), {'one', 'two'})
        clients['one'].disconnect.assert_not_awaited()
        clients['two'].disconnect.assert_not_awaited()
        self.assertEqual(self.ble.bound_peer, first)

    async def test_scanner_keeps_discovering_after_the_first_connection(self):
        """Regression coverage: scanner keeps discovering after the first connection."""
        self.ble.connected['one'] = SimpleNamespace(disconnect=AsyncMock())
        self.ble.peer_ids['one'] = 'a' * 16
        device = SimpleNamespace(address='two', name='bitchat')
        adv = SimpleNamespace(service_uuids=[bridge.BITCHAT_SERVICE_UUID],
                              service_data={bridge.BITCHAT_SERVICE_UUID: b'b' * 8}, rssi=-30)
        reached = asyncio.Event()
        def scanner(**kwargs):
            """Return the current scanner used by test scanner keeps discovering after the first connection."""
            async def start():
                """Run the owned scanner operation within this lifecycle."""
                kwargs['detection_callback'](device, adv)
            return SimpleNamespace(start=start, stop=AsyncMock())
        async def connect(_device):
            """Return the current connect used by test scanner keeps discovering after the first connection."""
            reached.set()
            await asyncio.sleep(.01)
        with patch.object(bridge, 'BleakScanner', side_effect=scanner), \
             patch.object(self.ble, 'connect', side_effect=connect) as attempt:
            task = asyncio.create_task(self.ble.scanner())
            try:
                await asyncio.wait_for(reached.wait(), 1)
                attempt.assert_awaited_with(device)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_chat_relay_and_keepalive_writes_do_not_overlap(self):
        """Regression coverage: chat relay and keepalive writes do not overlap."""
        active, maximum = 0, 0
        async def write(*_args, **_kwargs):
            """Persist validated profile values unless this lifecycle has blocked writes."""
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            await asyncio.sleep(.01)
            active -= 1
        client = SimpleNamespace(address='link', write_gatt_char=AsyncMock(side_effect=write))
        self.ble._chars['link'] = object()
        # This instance's raw writer is mocked by setUp; exercise the real method.
        await asyncio.gather(*(bridge.BitchatBLEHandler._write_raw(self.ble, client, payload)
                               for payload in (b'chat', b'relay', b'keepalive')))
        self.assertEqual(maximum, 1)
        self.assertEqual(client.write_gatt_char.await_count, 3)


class IncomingLinkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Incoming Link Tests."""
        self.ble = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'test', client_mode=True)
        self.server = WindowsPeripheral(self.ble)

    async def asyncTearDown(self):
        """Release fixtures and restore process state after the test."""
        await self.server.stop()
        await self.ble.stop()

    @staticmethod
    def subscriber(identity='phone'):
        """Return the current subscriber used by Incoming Link Tests."""
        return SimpleNamespace(session=SimpleNamespace(device_id=SimpleNamespace(id=identity)), max_notification_size=20)

    async def test_notifications_respect_each_subscriber_payload_limit(self):
        """Regression coverage: notifications respect each subscriber payload limit."""
        self.server.characteristic = SimpleNamespace(notify_value_async=AsyncMock(return_value=SimpleNamespace(status=0)))
        link = IncomingLink(self.server, self.subscriber())
        value = bytes(range(250))
        with patch('windows_peripheral._buffer', side_effect=lambda raw: raw):
            await link.write_gatt_char(None, value)
        chunks = [call.args[0] for call in self.server.characteristic.notify_value_async.await_args_list]
        self.assertTrue(all(len(chunk) <= 20 for chunk in chunks))
        self.assertEqual(b''.join(chunks), value)

    async def test_subscription_is_not_an_authenticated_connection(self):
        """Regression coverage: subscription is not an authenticated connection."""
        self.ble._write_raw = AsyncMock()
        self.server.characteristic = object()
        await self.server._subscribers([self.subscriber('one'), self.subscriber('two')])
        self.assertEqual(len(self.server.links), 2)
        self.assertFalse(self.ble.connected)
        self.assertFalse(self.ble.peer_ids)

    async def test_signed_write_authenticates_and_relayed_announce_cannot_replace_endpoint(self):
        """Regression coverage: signed write authenticates and relayed announce cannot replace endpoint."""
        from winrt.windows.devices.bluetooth.genericattributeprofile import GattWriteOption
        subscriber = self.subscriber()
        self.server.characteristic = SimpleNamespace(subscribed_clients=[subscriber])
        self.ble._write_raw = AsyncMock()
        await self.server._subscribers([subscriber])
        phone = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'phone')
        async def write(raw):
            """Persist validated profile values unless this lifecycle has blocked writes."""
            request = SimpleNamespace(offset=0, value=raw, option=GattWriteOption.WRITE_WITH_RESPONSE, respond=Mock())
            args = SimpleNamespace(session=subscriber.session, get_request_async=AsyncMock(return_value=request))
            await self.server._write(args)
            request.respond.assert_called_once()
        await write(phone.build_announce())
        address = 'incoming:phone'
        self.assertEqual(self.ble.peer_ids[address], phone.my_id.hex())
        self.assertIn(address, self.ble.connected)
        other = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'same-name')
        await write(other.build_announce())
        self.assertEqual(self.ble.peer_ids[address], phone.my_id.hex())
        self.assertIn(other.my_id.hex(), self.ble.peer_keys)
        self.server.detach(address)
        self.assertNotIn(address, self.ble.connected)
        self.assertNotIn(address, self.ble.peer_ids)

    async def test_closed_or_full_server_completes_deferral_without_work(self):
        """Regression coverage: closed or full server completes deferral without work."""
        for closed, reserved in [(True, 0), (False, MAX_REQUESTS)]:
            self.server.closed, self.server._reserved = closed, reserved
            factory, deferral = AsyncMock(), SimpleNamespace(complete=Mock())
            self.server._post(factory, deferral)
            await asyncio.sleep(.01)
            factory.assert_not_awaited()
            deferral.complete.assert_called_once()
        self.server._reserved = 0

    async def test_native_budget_applies_before_a_stalled_event_loop_dispatches(self):
        """Bound scheduled callbacks and complete every dropped or cancelled deferral."""
        loop = Mock()
        handles = []

        def schedule(callback):
            handle = Mock()
            handles.append((handle, callback))
            return handle

        loop.call_soon_threadsafe.side_effect = schedule
        self.server.loop = loop
        factory = AsyncMock()
        requests = [Mock() for _ in range(MAX_REQUESTS * 3)]
        for request in requests:
            self.server._post(factory, request)
        self.assertEqual(loop.call_soon_threadsafe.call_count, MAX_REQUESTS)
        self.assertEqual(self.server._reserved, MAX_REQUESTS)
        self.assertEqual(len(self.server._queued_requests), MAX_REQUESTS)
        for request in requests[:MAX_REQUESTS]:
            request.complete.assert_not_called()
        for request in requests[MAX_REQUESTS:]:
            request.complete.assert_called_once()

        # One callback has entered the loop, but its coroutine has not run.
        _, first_callback = handles.pop(0)
        first_callback()
        await self.server.stop()
        for handle, callback in handles:
            handle.cancel.assert_called_once()
            callback()
        for request in requests:
            request.complete.assert_called_once()
        factory.assert_not_awaited()
        self.assertEqual(self.server._reserved, 0)
        self.assertFalse(self.server._queued_requests)

    async def test_closed_event_loop_does_not_retain_request_slots(self):
        """A native request is released even when the owner loop has already closed."""
        self.server.loop = Mock()
        self.server.loop.call_soon_threadsafe.side_effect = RuntimeError('closed loop')
        factory, deferral = AsyncMock(), Mock()
        self.server._post(factory, deferral)
        factory.assert_not_awaited()
        deferral.complete.assert_called_once()
        self.assertEqual(self.server._reserved, 0)
        self.assertFalse(self.server._queued_requests)

    async def test_failed_notification_does_not_report_success(self):
        """Regression coverage: failed notification does not report success."""
        self.server.characteristic = SimpleNamespace(notify_value_async=AsyncMock(return_value=SimpleNamespace(status=1)))
        link = IncomingLink(self.server, self.subscriber())
        with patch('windows_peripheral._buffer', side_effect=lambda raw: raw):
            with self.assertRaises(OSError):
                await link.write_gatt_char(None, b'test')
