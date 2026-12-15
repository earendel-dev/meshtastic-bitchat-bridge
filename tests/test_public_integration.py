"""Run the actual Bitchat session with concurrent private and public handlers, without RF."""
import asyncio
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from meshtastic.protobuf import channel_pb2

import bridge
from bitchat_wire import decode_payload
from public_bridge import channel_rows, public_channel_consent, radio_text
from gui.core.desktop import DesktopSession
from gui.core.session import EngineConfig
from test_meshtastic_admin import InterfaceFixture
from qt_test_app import APP


class BitchatPublicIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Create actual signed Bitchat handlers and an inert SDK cache."""
        self.loop = asyncio.get_running_loop()
        self.phone = bridge.BitchatBLEHandler(self.loop, 'Participant')
        self.interface = InterfaceFixture()
        self.interface.metadata = SimpleNamespace(firmware_version='2.8.2')
        channel = channel_pb2.Channel(index=1, role=2)
        channel.settings.name = 'MeshChat'; channel.settings.psk = b'a' * 32
        self.interface.localNode.channels = [channel]
        self.cfg = EngineConfig(transport=dict(kind='serial', target='fixture'), desktop_client=True,
            private_peer=self.phone.my_id.hex(), bitchat_peer=self.phone.my_id.hex(),
            bitchat_key=self.phone.signing_pub, chat_target=dict(kind='dm', node=20),
            public_settings=dict(enabled=True, source='public', channel=1, direction='both', mode='automatic', interval=60))
        self.session = DesktopSession(self.cfg)
        self.session.loop = self.loop
        self.session.ble = bridge.BitchatBLEHandler(self.loop, 'Gateway', client_mode=True)
        self.session._emit = Mock()
        self.session._relay_requested = True
        self.patch = patch.object(bridge.MeshtasticHandler, '_open_interface', return_value=self.interface)
        self.patch.start()
        await self.session._begin_relay()

    async def asyncTearDown(self):
        """Stop only the test's relay and release every retained async task."""
        await self.session._end_relay(notify=False)
        self.patch.stop()
        await self.session._updater.stop()

    async def test_public_and_private_share_radio_without_private_leakage(self):
        """Both modes start on the actual session while signed public input uses only broadcast."""
        self.assertTrue(self.session.alive)
        self.assertTrue(self.session.mesh.private_mode_enabled)
        self.assertTrue(self.session.public_bridge.active)
        self.session.ble.peer_nicknames[self.phone.my_id.hex()] = 'anon7077'
        self.session.ble.public_message_callback = lambda identity, author, name, text: self.session.public_bridge.chat(
            identity, author, name, text, source='public')
        raw = self.phone.build_packet(bridge.TYPE_MESSAGE, '\u041f\u0440\u0438\u0432\u0435\u0442 \u0438\u0437 \u043e\u0431\u0449\u0435\u0433\u043e \u0447\u0430\u0442\u0430'.encode())
        self.session.ble._handle_packet(*self.session.ble._parse_packet(raw), raw=raw)
        await self.session.public_bridge.tick()
        self.assertEqual(len(self.interface.sent), 1)
        payload, arguments = self.interface.sent[0]
        self.assertEqual(payload.decode(), 'anon7077: \u041f\u0440\u0438\u0432\u0435\u0442 \u0438\u0437 \u043e\u0431\u0449\u0435\u0433\u043e \u0447\u0430\u0442\u0430')
        self.assertEqual((arguments['destinationId'], arguments['channelIndex']), (0xffffffff, 1))
        self.assertNotIn('[Bitchat]', payload.decode())
        self.assertFalse(self.session.ble.history_bitchat)
        self.assertFalse(self.session.public_bridge.radio(dict(id=88, **{'from': 20}, to=10,
            pkiEncrypted=True, decoded=dict(portnum=1, text='private'))))

    async def test_signed_phone_text_on_factory_primary_has_exact_visible_attribution(self):
        """Drive the signed BLE ingress and inspect the Primary 0 SDK payload."""
        channel = channel_pb2.Channel(index=0, role=1)
        channel.settings.psk = b'\x01'
        self.interface.localNode.channels.insert(0, channel)
        public = self.session.public_bridge
        self.session.ble.peer_nicknames[self.phone.my_id.hex()] = 'anon9453'
        self.session.ble.public_message_callback = lambda identity, author, name, text: public.chat(
            identity, author, name, text, source='public')
        state = await self.session._public_state()
        self.assertFalse(channel_rows(self.interface)[0]['shared_secret'])
        for show_tag in (False, True):
            for show_nickname in (False, True):
                with self.subTest(tag=show_tag, nickname=show_nickname):
                    options = dict(self.cfg.public_settings, channel=0, show_tag=show_tag, show_nickname=show_nickname)
                    options['channel_consent'] = public_channel_consent(options, state)
                    await public.configure(options)
                    body = '👍'
                    expected = ('[bitchat] ' if show_tag else '') + ('anon9453: ' if show_nickname else '') + body
                    packet = self.phone.build_packet(bridge.TYPE_MESSAGE, body.encode())
                    self.session.ble._handle_packet(*self.session.ble._parse_packet(packet), raw=packet)
                    self.assertEqual(public.review()[0]['preview'], expected)
                    public.last_radio = 0
                    await public.tick()
                    self.assertEqual(public.snapshot()['queued'], 0)
                    payload, arguments = self.interface.sent[-1]
                    self.assertEqual(payload.decode(), expected)
                    self.assertEqual((arguments['destinationId'], arguments['channelIndex']), (0xffffffff, 0))

    async def test_external_channel_message_arrives_as_readable_ble_text_once(self):
        public, ble = self.session.public_bridge, self.session.ble
        ble.connected['fixture'] = object()
        body = '\u041f\u0440\u0438\u0432\u0435\u0442 \U0001f44b'
        packet = dict(id=604, **{'from': 98}, to=0xffffffff, channel=1,
                      decoded=dict(portnum=1, text=body))
        try:
            with patch.object(ble, '_broadcast_packet', new_callable=AsyncMock, return_value=True) as send:
                self.assertTrue(public.radio(packet, 'Remote node'))
                self.assertFalse(public.radio(packet, 'Remote node'))
                await public.tick()
                send.assert_awaited_once()
                raw = send.await_args.args[0]
        finally:
            ble.connected.clear()
        _, kind, _, flags, payload = self.phone._parse_packet(raw)
        if flags & bridge.FLAG_IS_COMPRESSED:
            payload = decode_payload(payload, raw[0])
        self.assertEqual(kind, bridge.TYPE_MESSAGE)
        self.assertEqual(payload.decode(), f'Remote node: {body}')

    async def test_radio_callback_posts_bounded_work_and_releases_stale_slots(self):
        """Limit SDK work before it reaches asyncio and discard callbacks from an old epoch."""
        session = self.session
        mesh = session.mesh
        packet = dict(id=607, **{'from': 98}, to=0xffffffff, channel=1,
                      decoded=dict(portnum=1, text='Public fixture'))
        calls = []
        post = lambda *args: calls.append(args)
        with patch.object(self.loop, 'call_soon_threadsafe', side_effect=post):
            for _ in range(400):
                session._schedule_supervised_packet(packet, mesh, self.interface)
        self.assertEqual(len(calls), 256)
        session.public_bridge.stop()
        for callback, *args in calls:
            callback(*args)
        await session.public_bridge.configure(self.cfg.public_settings)
        session._radio_names[98] = 'Cached name'
        with patch.object(mesh, '_sender_name', side_effect=AssertionError('Unexpected synchronous SDK read')):
            session._schedule_supervised_packet(packet, mesh, self.interface)
            await asyncio.sleep(0)
        self.assertEqual(session.public_bridge.review()[0]['preview'], 'Cached name: Public fixture')

    async def test_presentation_switch_during_public_start_uses_the_latest_preferences(self):
        await self.session._end_relay(notify=False)
        self.interface._wantExit = False
        self.interface.isConnected.set()
        entered, release = asyncio.Event(), asyncio.Event()
        state = self.session.public_bridge.state

        async def suspended_state():
            entered.set()
            await release.wait()
            return await state()

        self.session.public_bridge.state = suspended_state
        self.cfg.public_settings.update(show_tag=False, show_nickname=True)
        self.session._relay_requested = True
        startup = asyncio.create_task(self.session._begin_relay())
        await asyncio.wait_for(entered.wait(), 2)
        await self.session.apply_presentation(dict(show_tag=True, show_nickname=False))
        release.set()
        await asyncio.wait_for(startup, 2)
        self.assertTrue(self.session.public_bridge.settings.show_tag)
        self.assertFalse(self.session.public_bridge.settings.show_nickname)
        self.assertTrue(self.session.mesh.presentation.show_tag)
        self.assertTrue(self.session.public_bridge.chat('new-text-id', 'author', 'Ignored nickname', 'body', source='public'))
        frame = self.session.public_bridge.queues[self.session.public_bridge.scope][-1]['text']
        self.assertEqual(radio_text(bridge.open_text(frame)), '[bitchat] body')

    async def test_waiting_presentation_requests_apply_only_the_latest_window_choice(self):
        """A locked route update cannot later restore an earlier click."""
        session = self.session
        applied = []
        set_live = session._set_live_presentation

        def record(flags):
            applied.append(dict(flags))
            set_live(flags)

        first = dict(show_tag=True, show_nickname=False)
        latest = dict(show_tag=False, show_nickname=True)
        with patch.object(session, '_set_live_presentation', side_effect=record):
            async with session._profile_lock:
                session.cfg.public_settings.update(first)
                waiting = asyncio.create_task(session.apply_presentation())
                await asyncio.sleep(0)
                self.assertFalse(waiting.done())
                session.cfg.public_settings.update(latest)
                following = asyncio.create_task(session.apply_presentation())
            await asyncio.gather(waiting, following)
        self.assertEqual(applied, [latest, latest])
        self.assertEqual((session.public_bridge.settings.show_tag, session.mesh.presentation.show_nickname),
                         (False, True))

    async def test_turning_private_off_preserves_public_cursor_and_interface(self):
        """A live policy toggle does not recreate the SDK connection or reset the public scope."""
        selected = self.session.mesh.interface
        public_scope = self.session.public_bridge.scope
        settings = copy.deepcopy(self.cfg); settings.private_enabled = False
        await self.session._apply_profile(settings)
        self.assertIs(self.session.mesh.interface, selected)
        self.assertEqual(self.interface.closed, 0)
        self.assertFalse(self.session.mesh.private_mode_enabled)
        self.assertTrue(self.session.public_bridge.active)
        self.assertEqual(self.session.public_bridge.scope, public_scope)

    async def test_public_only_start_needs_no_private_contact_or_recipient(self):
        """Public readiness has no dependency on a selected private route."""
        await self.session._end_relay(notify=False)
        self.interface._wantExit = False; self.interface.isConnected.set()
        self.cfg.private_enabled = False
        self.cfg.private_peer = ''; self.cfg.bitchat_peer = None; self.cfg.chat_target = None
        self.session._relay_requested = True
        await self.session._begin_relay()
        self.assertTrue(self.session.public_bridge.active)
        self.assertFalse(self.session.mesh.private_mode_enabled)


if __name__ == '__main__':
    unittest.main()
