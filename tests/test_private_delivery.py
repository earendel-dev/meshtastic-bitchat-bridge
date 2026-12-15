"""Lossy in-memory BLE transport with real Noise sessions and receipt processing."""
import asyncio
import copy
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bridge
from bitchat_noise import NoiseSessions, read_private_text
from gui.core import events as ev
from gui.core.desktop import DesktopSession
from gui.core.session import EngineConfig
from private_ingress import PrivateIngress
from qt_test_app import APP


class PrivateDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Private Delivery Tests."""
        self.loop = asyncio.get_running_loop()
        self.client = DesktopSession(EngineConfig(desktop_client=True))
        self.phone = DesktopSession(EngineConfig(desktop_client=True))
        for session in (self.client, self.phone):
            session.loop = self.loop
            session.ble = bridge.BitchatBLEHandler(self.loop, 'synthetic', client_mode=True)
            session.ble.connected['synthetic-link'] = object()
            session._noise = NoiseSessions(session.ble.noise_private)
            session._emit = Mock()
            ingress = session._private_ingress = PrivateIngress(session._receive_noise)
            session.ble.noise_callback = lambda peer, kind, payload, ingress=ingress: ingress.submit(peer, kind, payload, 0)
            session._client_tasks.append(asyncio.create_task(ingress.run()))
        self.peer = self.phone.ble.my_id.hex()
        self.local = self.client.ble.my_id.hex()
        self.client._records[self.peer] = dict(peer=self.peer, nickname='phone')
        self.phone._records[self.local] = dict(peer=self.local, nickname='bridge')
        first = self.client._noise.start(self.peer)
        second = self.phone._noise.handshake(self.local, first, self.client.ble.noise_public)
        third = self.client._noise.handshake(self.peer, second, self.phone.ble.noise_public)
        self.phone._noise.handshake(self.local, third, self.client.ble.noise_public)
        self.client._active_cfg = EngineConfig(bridge_kind='private', private_peer=self.peer,
                                               chat_target={'kind': 'dm', 'node': 123})
        self.client._relay_running = True
        self.client._radio_ready = True  # This fixture models a verified active route.
        self.writes = []
        self.acks = []
        self.drop_ack_count = 0
        self.fail_writes = 0
        self.early_receipt = False
        self.client.ble._broadcast_packet = self.write_to_phone
        self.phone.ble._broadcast_packet = self.write_to_client
        self.flushers = []
        self.retry_patch = patch('gui.core.desktop.PRIVATE_RETRY_SECONDS', .01)
        self.retry_patch.start()

    async def asyncTearDown(self):
        """Release fixtures and restore process state after the test."""
        await self.stop_flusher()
        for session in (self.client, self.phone):
            session.ble.connected.clear()
            await session._end_relay(notify=False)
            await session._stop_client_profile()
        self.retry_patch.stop()

    def receive(self, session, raw):
        """Receive the current state for Private Delivery Tests."""
        session.ble._handle_packet(*session.ble._parse_packet(raw), raw=raw, source_addr='synthetic-link')

    async def write_to_phone(self, raw, *, guard=None):
        """Write to phone for Private Delivery Tests."""
        if guard is not None and not guard():
            return False
        self.writes.append(raw)
        if self.fail_writes:
            self.fail_writes -= 1
            return False
        if raw[1] == 0x11:
            self.receive(self.phone, raw)
            if self.early_receipt:
                await self.until(lambda: not self.client._pending_private)
        return True

    async def write_to_client(self, raw):
        """Write to client for Private Delivery Tests."""
        self.acks.append(raw)
        if self.drop_ack_count:
            self.drop_ack_count -= 1
            return True
        self.receive(self.client, raw)
        return True

    async def until(self, condition):
        """Return the current until used by Private Delivery Tests."""
        async with asyncio.timeout(3):
            while not condition():
                await asyncio.sleep(.005)

    def start_flusher(self):
        """Start flusher for Private Delivery Tests."""
        self.flushers = [asyncio.create_task(self.client._flush_outbox(internet=internet))
                         for internet in (False, True)]

    async def stop_flusher(self):
        """Stop flusher for Private Delivery Tests."""
        for flusher in self.flushers:
            flusher.cancel()
        await asyncio.gather(*self.flushers, return_exceptions=True)
        self.flushers.clear()

    async def queue_relay(self):
        """Queue relay for Private Delivery Tests."""
        entry = dict(sealed=bridge.seal_text('synthetic radio text'), delivered=False)
        self.assertTrue(await self.client._queue_private_relay(entry))
        return entry

    async def test_transport_write_without_receipt_keeps_relay_pending(self):
        """Regression coverage: transport write without receipt keeps relay pending."""
        self.drop_ack_count = 100
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: len(self.acks) == 1)
        await self.stop_flusher()
        self.assertFalse(entry['delivered'])
        self.assertTrue(entry['queued_client'])
        self.assertEqual(len(self.client._pending_private), 1)

    async def test_disabling_route_while_ble_io_waits_revokes_the_private_send(self):
        entered, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def delayed_write(raw, *, guard=None):
            entered.set()
            await release.wait()
            sent = await self.write_to_phone(raw, guard=guard)
            finished.set()
            return sent

        self.client.ble._broadcast_packet = delayed_write
        entry = await self.queue_relay()
        self.start_flusher()
        await asyncio.wait_for(entered.wait(), 2)
        self.client._active_cfg.private_enabled = False
        release.set()
        await asyncio.wait_for(finished.wait(), 2)
        self.assertFalse(self.writes)
        self.assertFalse(entry['delivered'])

    async def test_lost_receipt_retries_with_new_nonce_but_displays_text_once(self):
        """Regression coverage: lost receipt retries with new nonce but displays text once."""
        self.drop_ack_count = 1
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: entry['delivered'])
        self.assertEqual(len(self.writes), 2)
        payloads = [self.client.ble._parse_packet(raw)[-1] for raw in self.writes]
        self.assertNotEqual(payloads[0][:4], payloads[1][:4])
        incoming = [event for event in self.phone.chat_snapshot() if event.private and not event.outgoing]
        self.assertEqual(len(incoming), 1)
        self.assertEqual(incoming[0].message_id, entry['client_message_id'])
        self.assertFalse(self.client._outbox or self.client._pending_private)
        self.assertNotIn('queued_client', entry)

    async def test_early_receipt_wins_over_write_completion(self):
        """Regression coverage: early receipt wins over write completion."""
        self.early_receipt = True
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: entry['delivered'])
        await self.stop_flusher()
        statuses = [call.args[1].status for call in self.client._emit.call_args_list
                    if isinstance(call.args[1], ev.ChatStatusEvent)]
        self.assertIn('delivered', statuses)
        self.assertNotIn('sent', statuses)

    async def test_temporary_transport_failure_does_not_discard_private_text(self):
        """Regression coverage: temporary transport failure does not discard private text."""
        self.fail_writes = 1
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: entry['delivered'])
        self.assertEqual(len(self.writes), 2)

    async def test_receipt_for_unknown_message_is_ignored(self):
        """Regression coverage: receipt for unknown message is ignored."""
        self.drop_ack_count = 100
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: len(self.acks) == 1)
        await self.stop_flusher()
        unknown = self.phone._noise.encrypt(self.local, b'\x03not-a-sent-message')
        self.receive(self.client, self.phone.ble.build_private_packet(0x11, unknown, self.local))
        await self.client._private_ingress._ready.join()
        self.assertFalse(entry['delivered'])
        self.assertEqual(len(self.client._pending_private), 1)

    async def test_pending_receipt_remains_valid_after_recent_sent_cache_eviction(self):
        """Regression coverage: pending receipt remains valid after recent sent cache eviction."""
        self.drop_ack_count = 100
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: len(self.acks) == 1)
        await self.stop_flusher()
        self.client._sent_private.clear()
        self.receive(self.client, self.acks[0])
        await self.client._private_ingress._ready.join()
        self.assertTrue(entry['delivered'])

    async def test_late_receipt_updates_frozen_route_only(self):
        """Regression coverage: late receipt updates frozen route only."""
        self.drop_ack_count = 100
        old = await self.queue_relay()
        self.client.mesh = bridge.MeshtasticHandler(self.loop, {'kind': 'tcp', 'target': '192.0.2.1'})
        self.client.mesh.history_lora.append(old)
        self.start_flusher()
        await self.until(lambda: len(self.acks) == 1)
        await self.stop_flusher()
        await self.client._end_relay(notify=False)
        self.client._active_cfg = copy.deepcopy(self.client._active_cfg)
        self.client._active_cfg.chat_target = {'kind': 'dm', 'node': 456}
        self.client._relay_running = True
        self.client._radio_ready = True  # This fixture models a verified active route.
        new = await self.queue_relay()
        self.receive(self.client, self.acks[0])
        await self.client._private_ingress._ready.join()
        self.assertTrue(old['delivered'])
        self.assertFalse(new['delivered'])
        self.assertEqual(len(self.client._outbox), 1)
        self.assertEqual(self.client._outbox[0]['id'], new['client_message_id'])

    async def test_expiry_is_reported_while_offline_without_claiming_delivery(self):
        """Regression coverage: expiry is reported while offline without claiming delivery."""
        entry = await self.queue_relay()
        self.client._outbox[0]['at'] = time.monotonic() - 601
        self.client.ble.connected.clear()
        self.start_flusher()
        await self.until(lambda: not self.client._outbox)
        self.assertFalse(entry['delivered'])
        self.assertNotIn('queued_client', entry)
        self.assertFalse(self.client._pending_private)
        self.assertFalse(self.writes)

    async def test_waiting_private_receipts_do_not_block_a_public_send(self):
        """Regression coverage: waiting private receipts do not block a public send."""
        for _ in range(100):
            identity = await self.client._queue_chat(bridge.seal_text('private waiting'), self.peer)
            self.client._pending_private[identity]['next_attempt'] = time.monotonic() + 100
        public_id = await self.client._queue_chat(bridge.seal_text('public administrative text'))
        self.start_flusher()
        await self.until(lambda: not any(entry['id'] == public_id for entry in self.client._outbox))
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.writes[0][1], bridge.TYPE_MESSAGE)
        self.assertEqual(len(self.client._pending_private), 100)

    async def test_queued_private_internet_send_and_receipt_keep_original_key(self):
        import nostr_sdk as ns

        old_key = ns.Keys.generate().public_key().to_hex()
        new_key = ns.Keys.generate().public_key().to_hex()
        self.client.cfg.internet_contacts[self.peer] = dict(npub=old_key)
        self.client.ble.connected.clear()
        submissions = []

        async def send(peer, packet, *, guard, on_submit):
            self.assertTrue(guard())
            key = self.client.cfg.internet_contacts[peer]['npub']
            on_submit(key)
            submissions.append((key, read_private_text(self.client.ble._parse_packet(packet)[-1])))

        self.client._internet = SimpleNamespace(can_send_private=lambda peer: True, send_private=send)
        try:
            old_id = await self.client._queue_chat(bridge.seal_text('first recipient key'), self.peer)
            self.start_flusher()
            await self.until(lambda: len(submissions) == 1)
            self.client.cfg.internet_contacts[self.peer] = dict(npub=new_key)
            await self.client._receive_internet_private(self.peer, b'\x03' + old_id.encode())
            self.assertIn(old_id, self.client._pending_private)
            new_id = await self.client._queue_chat(bridge.seal_text('new recipient key'), self.peer)
            await self.until(lambda: len(submissions) == 2)
            self.assertEqual(submissions, [(old_key, (old_id, 'first recipient key')),
                                           (new_key, (new_id, 'new recipient key'))])
            await self.client._receive_internet_private(self.peer, b'\x03' + new_id.encode())
            self.assertNotIn(new_id, self.client._pending_private)
        finally:
            await self.stop_flusher()
            self.client._internet = None

    async def test_pending_internet_write_does_not_hold_or_duplicate_ble_chat(self):
        import nostr_sdk as ns

        key = ns.Keys.generate().public_key().to_hex()
        self.client.cfg.internet_contacts[self.peer] = dict(npub=key)
        self.client.ble.connected.clear()
        started, release = asyncio.Event(), asyncio.Event()

        async def send(peer, packet, *, guard, on_submit):
            self.assertTrue(guard())
            on_submit(key)
            started.set()
            await release.wait()

        self.client._internet = SimpleNamespace(can_send_private=lambda peer: True, send_private=send)
        try:
            private_id = await self.client._queue_chat(bridge.seal_text('pending Internet text'), self.peer)
            self.start_flusher()
            await asyncio.wait_for(started.wait(), 3)
            self.client.ble.connected['synthetic-link'] = object()
            public_id = await self.client._queue_chat(bridge.seal_text('independent BLE text'))
            await self.until(lambda: all(entry['id'] != public_id for entry in self.client._outbox))
            self.assertIn(private_id, self.client._pending_private)
            self.assertEqual([packet[1] for packet in self.writes], [bridge.TYPE_MESSAGE])
            await self.client._receive_internet_private(self.peer, b'\x03' + private_id.encode())
            release.set()
            self.assertNotIn(private_id, self.client._pending_private)
        finally:
            await self.stop_flusher()
            self.client._internet = None

    async def test_interleaved_ble_selection_preserves_internet_order(self):
        import nostr_sdk as ns

        key = ns.Keys.generate().public_key().to_hex()
        self.client.cfg.internet_contacts[self.peer] = dict(npub=key)
        self.client._internet = SimpleNamespace(can_send_private=lambda peer: True)
        try:
            first = await self.client._queue_chat(bridge.seal_text('first Internet text'), self.peer)
            public = await self.client._queue_chat(bridge.seal_text('independent BLE text'))
            await self.client._queue_chat(bridge.seal_text('second Internet text'), self.peer)
            with patch.object(self.client._noise, 'ready', return_value=False):
                now = time.monotonic()
                self.assertEqual(self.client._next_outbox(now, internet=False)['id'], public)
                self.assertEqual(self.client._next_outbox(now, internet=True)['id'], first)
        finally:
            self.client._internet = None

    async def test_receipt_status_survives_snapshot_and_out_of_order_controls(self):
        """Regression coverage: receipt status survives snapshot and out of order controls."""
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: entry['delivered'])
        await self.stop_flusher()
        identity = entry['client_message_id']
        for control in (2, 3):  # A late delivery control must not regress read.
            encrypted = self.phone._noise.encrypt(self.local, bytes([control]) + identity.encode())
            self.receive(self.client, self.phone.ble.build_private_packet(0x11, encrypted, self.local))
            await self.client._private_ingress._ready.join()
        outgoing = [event for event in self.client.chat_snapshot() if event.outgoing]
        self.assertEqual(outgoing[-1].status, 'read')

    async def test_retry_after_expiry_keeps_application_id_and_one_visible_message(self):
        """Regression coverage: retry after expiry keeps application id and one visible message."""
        entry = await self.queue_relay()
        identity = entry['client_message_id']
        self.client._discard_outbox(self.client._outbox[0])
        self.assertTrue(await self.client._queue_private_relay(entry))
        self.assertEqual(entry['client_message_id'], identity)
        outgoing = [event for event in self.client.chat_snapshot() if event.outgoing]
        self.assertEqual(len(outgoing), 1)
        self.assertEqual(outgoing[0].status, 'pending')

    async def test_recent_seen_eviction_does_not_duplicate_a_retained_conversation(self):
        """Regression coverage: recent seen eviction does not duplicate a retained conversation."""
        self.drop_ack_count = 100
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: len(self.acks) == 1)
        await self.stop_flusher()
        self.phone._private_seen.clear()
        self.drop_ack_count = 0
        self.client._outbox[0]['next_attempt'] = 0
        self.start_flusher()
        await self.until(lambda: entry['delivered'])
        incoming = [event for event in self.phone.chat_snapshot() if not event.outgoing]
        self.assertEqual(len(incoming), 1)

    async def test_authenticated_receipt_from_a_different_peer_cannot_confirm_the_message(self):
        """Regression coverage: authenticated receipt from a different peer cannot confirm the message."""
        self.drop_ack_count = 100
        entry = await self.queue_relay()
        self.start_flusher()
        await self.until(lambda: len(self.acks) == 1)
        await self.stop_flusher()
        other_ble = bridge.BitchatBLEHandler(self.loop, 'other synthetic phone', client_mode=True)
        other = NoiseSessions(other_ble.noise_private)
        first = self.client._noise.start(other.local_peer)
        second = other.handshake(self.local, first, self.client.ble.noise_public)
        third = self.client._noise.handshake(other.local_peer, second, other_ble.noise_public)
        other.handshake(self.local, third, self.client.ble.noise_public)
        encrypted = other.encrypt(self.local, b'\x03' + entry['client_message_id'].encode())
        self.receive(self.client, other_ble.build_private_packet(0x11, encrypted, self.local))
        await self.client._private_ingress._ready.join()
        self.assertFalse(entry['delivered'])
        self.assertEqual(len(self.client._pending_private), 1)
        other.clear()
