"""Continuous scanner acceptance: no scan-window delay or duplicate native role."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import bridge
from phone_discovery import PhoneDiscovery, AttachBackoff, radio_address


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        """Prepare isolated fixtures for Discovery Tests."""
        self.handler = bridge.BitchatBLEHandler(asyncio.get_event_loop(), 'test', client_mode=True)

    def advertisement(self, address='AA:BB:CC:DD:EE:FF', hint=True):
        """Return the current advertisement used by Discovery Tests."""
        return (SimpleNamespace(address=address, name='bitchat'),
                SimpleNamespace(service_uuids=[bridge.BITCHAT_SERVICE_UUID],
                                service_data={bridge.BITCHAT_SERVICE_UUID: b'p' * 8} if hint else {}, rssi=-30))

    async def test_connects_before_scan_ends_and_scans_while_phone_is_slow(self):
        """Regression coverage: connects before scan ends and scans while phone is slow."""
        callback, started, attaching = {}, asyncio.Event(), asyncio.Event()
        async def start():
            """Run the owned test connects before scan ends and scans while phone is slow operation within this lifecycle."""
            callback['fn'](*self.advertisement())
            started.set()
        stop = AsyncMock()
        def scanner(**kwargs):
            """Return the current scanner used by test connects before scan ends and scans while phone is slow."""
            callback['fn'] = kwargs['detection_callback']
            return SimpleNamespace(start=start, stop=stop)
        async def connect(device):
            """Return the current connect used by test connects before scan ends and scans while phone is slow."""
            attaching.set()
            await asyncio.Event().wait()
        self.handler.connect = connect
        discovery = PhoneDiscovery(self.handler, scanner)
        task = asyncio.create_task(discovery.run())
        try:
            await asyncio.wait_for(attaching.wait(), 1)
            stop.assert_not_awaited()
            callback['fn'](*self.advertisement('11:22:33:44:55:66'))
            self.assertEqual(len(discovery.snapshot()), 2)
            self.assertFalse(self.handler.peer_keys)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        stop.assert_awaited_once()
        self.assertTrue(discovery._stopped)

    async def test_failed_attachment_leaves_scanner_for_supervised_restart(self):
        stop = AsyncMock()

        def scanner(**kwargs):
            async def start():
                kwargs['detection_callback'](*self.advertisement())
            return SimpleNamespace(start=start, stop=stop)

        self.handler.connect = AsyncMock(side_effect=OSError('fixture failure'))
        discovery = PhoneDiscovery(self.handler, scanner)
        with self.assertRaisesRegex(OSError, 'fixture failure'):
            await asyncio.wait_for(discovery.run(), 2)
        stop.assert_awaited_once()
        self.assertTrue(discovery._stopped)

    async def test_does_not_attach_outbound_to_authenticated_inbound_mac(self):
        """Regression coverage: does not attach outbound to authenticated inbound mac."""
        self.handler.connected['incoming:BluetoothLE#BluetoothLE00:00:00:00:00:00-AA:BB:CC:DD:EE:FF'] = object()
        self.handler.connect = AsyncMock()
        discovery = PhoneDiscovery(self.handler, None)
        discovery.observed(*self.advertisement(hint=False))
        task = asyncio.create_task(discovery.attach())
        await asyncio.sleep(.02)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.handler.connect.assert_not_awaited()
        self.assertEqual(radio_address('incoming:phone'), None)

    def test_candidates_and_native_metadata_stay_bounded_under_beacon_flood(self):
        """Regression coverage: candidates and native metadata stay bounded under beacon flood."""
        clock = [1.0]
        discovery = PhoneDiscovery(self.handler, None, lambda: clock[0])
        for index in range(1000):
            discovery.observed(*self.advertisement(str(index)))
        self.assertEqual(len(discovery.candidates), 256)
        self.assertEqual(len(self.handler.endpoint_info), 256)
        self.assertEqual(len(self.handler.advertised_peers), 256)
        clock[0] = 60
        self.assertEqual(discovery.snapshot(), [])

    def test_retries_start_fast_then_back_off_and_expire_by_capacity(self):
        """Regression coverage: retries start fast then back off and expire by capacity."""
        policy = AttachBackoff(limit=2)
        self.assertEqual([policy.failed('a', 0) for _ in range(8)], [6, 12, 24, 48, 96, 192, 300, 300])
        self.assertFalse(policy.ready('a', 299))
        self.assertTrue(policy.ready('a', 300))
        policy.succeeded('a')
        self.assertEqual(policy.failed('a', 0), 6)
        policy.failed('b', 0)
        policy.failed('c', 0)
        self.assertEqual(len(policy.entries), 2)

    def test_cached_name_is_not_a_service_and_testnet_is_recognized(self):
        """Regression coverage: cached name is not a service and testnet is recognized."""
        device, adv = self.advertisement()
        adv.service_uuids, adv.service_data, adv.local_name = [], {}, 'bitchat old cached name'
        self.assertFalse(self.handler._is_bitchat(device, adv))
        adv.service_uuids = [bridge.BITCHAT_TEST_SERVICE_UUID]
        self.assertTrue(self.handler._is_bitchat(device, adv))
        adv.service_data = {bridge.BITCHAT_TEST_SERVICE_UUID: b'q' * 8}
        self.assertEqual(self.handler._advertised_peer(adv), (b'q' * 8).hex())
