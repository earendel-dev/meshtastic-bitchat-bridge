"""Data-path regressions for interval/one-time behavior and a two-site bridge."""
import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

import bridge
from sync_policy import SyncPolicy


class SyncPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Sync Pipeline Tests."""
        loop = asyncio.get_running_loop()
        self.phone = bridge.BitchatBLEHandler(loop, 'phone')
        self.ble = bridge.BitchatBLEHandler(loop, 'bridge')
        self.ble.bind_peer(self.phone.my_id.hex(), signing_pub=self.phone.signing_pub)
        self.mesh = bridge.MeshtasticHandler(loop, {'kind': 'tcp', 'target': '192.0.2.1'}, lora_send_interval=0)
        self.radio = Mock(nodes={})
        self.mesh.interface = self.radio
        self.mesh.set_ble_handler(self.ble)
        self.ble.set_meshtastic_handler(self.mesh)
        self.ble.connected['fake-link'] = Mock()
        self.ble._broadcast_packet = AsyncMock(return_value=True)

    def radio_message(self, text='radio message', sender='!12345678', packet_id=1):
        """Return the current radio message used by Sync Pipeline Tests."""
        self.mesh.on_receive({'id': packet_id, 'fromId': sender, 'to': bridge.BROADCAST_NUM,
                              'channel': 0, 'decoded': {'portnum': 'TEXT_MESSAGE_APP', 'text': text}},
                             interface=self.radio)

    def phone_message(self, text='phone message'):
        """Return the current phone message used by Sync Pipeline Tests."""
        raw = self.phone.build_packet(bridge.TYPE_MESSAGE, text.encode())
        self.ble._handle_packet(*self.ble._parse_packet(raw), raw=raw)
        return raw

    async def test_one_time_never_sends_implicitly_or_twice(self):
        """Regression coverage: one time never sends implicitly or twice."""
        self.ble.configure_sync(SyncPolicy('both', 'once'))
        self.phone_message()
        self.radio_message()
        await asyncio.sleep(.01)
        self.assertEqual(await self.ble.flush_undelivered(), 0)
        self.radio.sendText.assert_not_called()
        self.ble._broadcast_packet.assert_not_awaited()
        self.assertEqual(await self.ble.sync_new(), (1, 1))
        self.assertEqual(await self.ble.sync_new(), (0, 0))
        await self.mesh.flush_texts()
        self.radio.sendText.assert_called_once()

    async def test_direction_mode_and_source_matrix(self):
        """Exercise both real handlers with every timing, direction and author-selection policy."""
        other = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'other-phone')
        self.ble.peer_keys[other.my_id.hex()] = other.signing_pub
        allowed = {'bitchat': (1, 0), 'meshtastic': (0, 1), 'both': (1, 1)}
        case = 0
        for direction, (phone_count, radio_count) in allowed.items():
            for mode in ('automatic', 'manual', 'once'):
                for sources in ('bound', 'custom', 'all'):
                    case += 1
                    with self.subTest(direction=direction, mode=mode, sources=sources):
                        self.mesh.pending_texts.clear()
                        self.mesh.history_lora.clear()
                        self.ble.history_bitchat.clear()
                        self.radio.reset_mock()
                        self.ble._broadcast_packet.reset_mock()
                        self.ble.configure_sync(SyncPolicy(direction, mode))
                        self.ble.set_forward_mode_gui(sources, {other.my_id.hex()} if sources == 'custom' else set())
                        self.phone_message(f'bound-{case}')
                        raw = other.build_packet(bridge.TYPE_MESSAGE, f'other-{case}'.encode())
                        self.ble._handle_packet(*self.ble._parse_packet(raw), raw=raw)
                        self.radio_message(f'radio-{case}', packet_id=case)
                        await asyncio.sleep(.01)
                        if mode != 'automatic':
                            self.radio.sendText.assert_not_called()
                            self.ble._broadcast_packet.assert_not_awaited()
                            await self.ble.sync_new()
                        await self.mesh.flush_texts()
                        await asyncio.sleep(.01)
                        self.assertEqual(self.ble._broadcast_packet.await_count, phone_count)
                        self.assertEqual(self.radio.sendText.call_count, radio_count * (2 if sources == 'all' else 1))
                        sent = ' '.join(call.args[0] for call in self.radio.sendText.call_args_list)
                        if radio_count:
                            self.assertEqual(f'bound-{case}' in sent, sources != 'custom')
                            self.assertEqual(f'other-{case}' in sent, sources != 'bound')
                        self.assertEqual(await self.ble.sync_new(), (0, 0))

    async def test_policy_change_during_radio_pacing_rechecks_source(self):
        """Revoking an author during airtime pacing must prevent the pending physical send."""
        self.ble.configure_sync(SyncPolicy('meshtastic', 'automatic'))
        self.mesh.lora_send_interval = 1
        self.mesh._last_send_at = bridge.time.time()
        self.phone_message('revoke during pacing')
        await asyncio.sleep(.02)
        self.assertTrue(self.mesh._flush_lock.locked())
        self.ble.set_forward_mode_gui('custom', set())
        await asyncio.sleep(1.05)
        self.radio.sendText.assert_not_called()

    async def test_switch_to_once_revokes_pending_automatic_handoff(self):
        """A not-yet-submitted automatic packet waits for a new explicit one-shot request."""
        self.ble.configure_sync(SyncPolicy('meshtastic', 'automatic'))
        self.mesh.lora_send_interval = .15
        self.mesh._last_send_at = bridge.time.time()
        self.phone_message('wait for explicit button')
        await asyncio.sleep(.02)
        self.ble.configure_sync(SyncPolicy('meshtastic', 'once'))
        await asyncio.sleep(.2)
        self.radio.sendText.assert_not_called()
        self.assertFalse(self.ble.history_bitchat[0]['queued_lora'])
        self.assertEqual(await self.ble.sync_new(), (0, 1))
        await self.mesh.flush_texts()
        self.radio.sendText.assert_called_once()

    async def test_switch_to_automatic_releases_retained_new_phone_message(self):
        """Returning to automatic mode drains unsent history without requiring another arrival."""
        self.ble.configure_sync(SyncPolicy('meshtastic', 'once'))
        self.phone_message('retained before mode change')
        await asyncio.sleep(.01)
        self.radio.sendText.assert_not_called()
        self.ble.configure_sync(SyncPolicy('meshtastic', 'automatic'))
        await asyncio.sleep(.05)
        await self.mesh.flush_texts()
        self.radio.sendText.assert_called_once()

    async def test_direction_revocation_stops_the_rest_of_a_phone_batch(self):
        """A direction change during a batch prevents submission of the remaining radio history."""
        self.ble.configure_sync(SyncPolicy('bitchat', 'once'))
        self.radio_message('first', packet_id=1)
        self.radio_message('second', packet_id=2)

        async def revoke(packet):
            """Apply a new direction after exactly one transport submission."""
            self.ble.configure_sync(SyncPolicy('meshtastic', 'once'))
            return True

        self.ble._broadcast_packet.side_effect = revoke
        self.assertEqual(await self.ble.sync_new(), (1, 0))
        self.ble._broadcast_packet.assert_awaited_once()
        self.assertFalse(self.mesh.history_lora[1].get('delivered'))

    async def test_one_shot_excludes_arrivals_after_the_button_snapshot(self):
        """Both forwarding legs use the same button-time boundary despite awaited phone writes."""
        self.ble.configure_sync(SyncPolicy('both', 'once'))
        self.phone_message('before button')
        self.radio_message('outgoing phone batch')

        async def receive_during_send(packet):
            """Model a new phone arrival while the original radio-to-phone batch is in flight."""
            self.phone_message('after button')
            return True

        self.ble._broadcast_packet.side_effect = receive_during_send
        self.assertEqual(await self.ble.sync_new(), (1, 1))
        await self.mesh.flush_texts()
        self.radio.sendText.assert_called_once()
        self.assertIn('before button', self.radio.sendText.call_args.args[0])
        self.assertEqual(await self.ble.sync_new(), (0, 1))

    async def test_interval_buffers_both_directions_until_due(self):
        """Regression coverage: interval buffers both directions until due."""
        self.ble.configure_sync(SyncPolicy('both', 'manual', 90))
        self.phone_message()
        self.radio_message()
        await asyncio.sleep(.01)
        self.assertFalse(self.mesh.pending_texts)
        self.ble._broadcast_packet.assert_not_awaited()
        self.ble._sync_due = 0
        task = asyncio.create_task(self.ble.sync_policy_loop())
        try:
            async def submitted():
                """Return the current submitted used by test interval buffers both directions until due."""
                while not self.ble.history_bitchat[0].get('sent_lora'):
                    await asyncio.sleep(.01)
            await asyncio.wait_for(submitted(), 3)
            self.radio.sendText.assert_called_once()
            self.assertTrue(self.ble.history_bitchat[0]['sent_lora'])
            self.ble._broadcast_packet.assert_awaited_once()
            self.assertGreater(self.ble._sync_due, 0)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_bitchat_only_does_not_forward_phone_messages(self):
        """Regression coverage: bitchat only does not forward phone messages."""
        self.ble.configure_sync(SyncPolicy('bitchat', 'automatic'))
        self.phone_message()
        self.radio_message()
        await asyncio.sleep(.02)
        self.assertFalse(self.mesh.pending_texts)
        self.ble._broadcast_packet.assert_awaited_once()

    async def test_meshtastic_only_does_not_send_radio_messages_to_phone(self):
        """Regression coverage: meshtastic only does not send radio messages to phone."""
        self.ble.configure_sync(SyncPolicy('meshtastic', 'automatic'))
        self.radio_message()
        self.phone_message()
        await self.mesh.flush_texts()
        self.ble._broadcast_packet.assert_not_awaited()
        self.radio.sendText.assert_called_once()

    async def test_remote_bridge_prefix_is_delivered_and_not_reflected(self):
        """Regression coverage: remote bridge prefix is delivered and not reflected."""
        self.ble.configure_sync(SyncPolicy('both', 'automatic'))
        self.radio_message('remote user: hello from group A')
        await asyncio.sleep(.02)
        self.ble._broadcast_packet.assert_awaited_once()
        body = bridge.open_text(self.mesh.history_lora[0]['sealed'])
        self.assertIn('hello from group A', body)
        before = len(self.ble.history_bitchat)
        self.phone_message(body)
        self.assertEqual(len(self.ble.history_bitchat), before)
        self.assertFalse(self.mesh.pending_texts)

    async def test_two_sites_exchange_text_through_both_real_bridge_handlers(self):
        """Regression coverage: two sites exchange text through both real bridge handlers."""
        loop = asyncio.get_running_loop()
        remote_phone = bridge.BitchatBLEHandler(loop, 'group-B-phone')
        remote_ble = bridge.BitchatBLEHandler(loop, 'group-B-bridge')
        remote_mesh = bridge.MeshtasticHandler(loop, {'kind': 'tcp', 'target': '192.0.2.2'}, lora_send_interval=0)
        remote_radio = Mock(nodes={})
        remote_mesh.interface = remote_radio
        remote_mesh.set_ble_handler(remote_ble)
        remote_ble.set_meshtastic_handler(remote_mesh)
        remote_ble.bind_peer(remote_phone.my_id.hex(), signing_pub=remote_phone.signing_pub)
        remote_ble.connected['remote-fake-link'] = Mock()
        remote_ble.configure_sync(SyncPolicy('both', 'automatic'))
        self.ble.configure_sync(SyncPolicy('both', 'automatic'))
        arrivals = [asyncio.Event(), asyncio.Event()]
        frames = [[], []]

        async def receive_at_site(index, packet):
            """Receive at site for test two sites exchange text through both real bridge handlers."""
            frames[index].append(packet)
            arrivals[index].set()
            return True

        async def at_a(packet):
            """Return the current at a used by test two sites exchange text through both real bridge handlers."""
            return await receive_at_site(0, packet)
        async def at_b(packet):
            """Return the current at b used by test two sites exchange text through both real bridge handlers."""
            return await receive_at_site(1, packet)
        self.ble._broadcast_packet = AsyncMock(side_effect=at_a)
        remote_ble._broadcast_packet = AsyncMock(side_effect=at_b)

        def radio_hop(destination, interface, sender, text):
            """Return the current radio hop used by test two sites exchange text through both real bridge handlers."""
            destination.on_receive({'id': 123, 'fromId': sender, 'to': bridge.BROADCAST_NUM,
                                    'channel': 0, 'decoded': {'portnum': 'TEXT_MESSAGE_APP', 'text': text}},
                                    interface=interface)

        self.radio.sendText.side_effect = lambda text, **_kw: radio_hop(remote_mesh, remote_radio, '!aaaaaaaa', text)
        remote_radio.sendText.side_effect = lambda text, **_kw: radio_hop(self.mesh, self.radio, '!bbbbbbbb', text)
        self.phone_message('hello from group A')
        await asyncio.wait_for(arrivals[1].wait(), 3)
        body_b = remote_ble._parse_packet(frames[1][0])[-1].rstrip(b'\0').decode('utf-8')
        self.assertIn('hello from group A', body_b)
        raw = remote_phone.build_packet(bridge.TYPE_MESSAGE, b'hello from group B')
        remote_ble._handle_packet(*remote_ble._parse_packet(raw), raw=raw)
        await asyncio.wait_for(arrivals[0].wait(), 3)
        body_a = self.ble._parse_packet(frames[0][0])[-1].rstrip(b'\0').decode('utf-8')
        self.assertIn('hello from group B', body_a)
        # Bitchat repeats the injected text locally; it must not create another radio hop.
        echo = remote_phone.build_packet(bridge.TYPE_MESSAGE, body_b.encode('utf-8'))
        remote_ble._handle_packet(*remote_ble._parse_packet(echo), raw=echo)
        await asyncio.sleep(.02)
        self.radio.sendText.assert_called_once()
        remote_radio.sendText.assert_called_once()

    async def test_same_radio_packet_id_from_different_authors_is_not_a_duplicate(self):
        """Regression coverage: same radio packet id from different authors is not a duplicate."""
        self.ble.configure_sync(SyncPolicy('both', 'once'))
        self.radio_message(sender='!11111111')
        self.radio_message(sender='!22222222')
        self.radio_message(sender='!11111111')
        self.assertEqual(len(self.mesh.history_lora), 2)

    async def test_same_timestamp_with_different_payload_is_not_a_duplicate(self):
        """Regression coverage: same timestamp with different payload is not a duplicate."""
        self.ble.configure_sync(SyncPolicy('both', 'once'))
        with patch.object(bridge.time, 'time', return_value=1000):
            first = self.phone_message('first')
            self.phone_message('second')
        self.ble._handle_packet(*self.ble._parse_packet(first), raw=first)
        self.assertEqual(len(self.ble.history_bitchat), 2)

    async def test_invalid_packet_does_not_poison_the_duplicate_cache(self):
        """Regression coverage: invalid packet does not poison the duplicate cache."""
        raw = self.phone.build_packet(bridge.TYPE_MESSAGE, b'valid message')
        forged = bytearray(raw)
        forged[-1] ^= 1
        self.ble._handle_packet(*self.ble._parse_packet(forged), raw=bytes(forged))
        self.ble._handle_packet(*self.ble._parse_packet(raw), raw=raw)
        self.assertEqual(len(self.ble.history_bitchat), 1)

    async def test_selected_sources_does_not_implicitly_include_bound_phone(self):
        """Regression coverage: selected sources does not implicitly include bound phone."""
        self.ble.set_forward_mode_gui('custom', {'a' * 16})
        self.assertFalse(self.ble.may_forward(self.phone.my_id.hex()))
        self.assertTrue(self.ble.may_forward('a' * 16))
        self.phone_message()
        self.assertFalse(self.ble.history_bitchat)

    async def test_buffers_are_bounded_and_text_is_encrypted(self):
        """Regression coverage: buffers are bounded and text is encrypted."""
        self.assertEqual(self.mesh.history_lora.maxlen, 1000)
        self.assertEqual(self.ble.history_bitchat.maxlen, 1000)
        self.phone_message('private test body')
        entry = self.ble.history_bitchat[0]
        self.assertNotIn(b'private test body', entry['sealed'])
        self.assertNotIn('private test body', repr(entry))
        self.assertIn('private test body', bridge.open_text(entry['sealed']))

    async def test_live_snapshot_keeps_verified_sources_available_for_selection(self):
        """Regression coverage: live snapshot keeps verified sources available for selection."""
        from gui.core.session import BridgeSession, EngineConfig
        from gui.pages.session_bridge import EngineSession
        core = BridgeSession(EngineConfig())
        core.ble, core.mesh = self.ble, self.mesh
        core.scheduler = bridge.SyncScheduler()
        snapshot = EngineSession(core).snapshot()
        self.assertIn(self.phone.my_id.hex(), [peer.peer_id for peer in snapshot.peers])

    async def test_pending_radio_entry_rechecks_source_policy(self):
        """Regression coverage: pending radio entry rechecks source policy."""
        self.ble.configure_sync(SyncPolicy('both', 'automatic'))
        self.phone_message()
        self.ble.set_forward_mode_gui('custom', set())
        await self.mesh.flush_texts()
        self.radio.sendText.assert_not_called()
        self.assertFalse(self.ble.history_bitchat[0]['queued_lora'])

    async def test_overlapping_batch_requests_do_not_duplicate_submission(self):
        """Regression coverage: overlapping batch requests do not duplicate submission."""
        self.ble.configure_sync(SyncPolicy('both', 'once'))
        self.phone_message()
        self.radio_message()
        results = await asyncio.gather(self.ble.sync_new(), self.ble.sync_new())
        self.assertEqual(tuple(sum(r[i] for r in results) for i in (0, 1)), (1, 1))


class PolicyValidationTests(unittest.TestCase):
    def test_rejects_unknown_or_unreasonable_settings(self):
        """Regression coverage: rejects unknown or unreasonable settings."""
        for args in (('invalid', 'automatic'), ('both', 'schedule'), ('both', 'manual', 0)):
            with self.assertRaises(ValueError):
                SyncPolicy(*args)
