"""Private wire interoperability, route isolation and whole-profile erasure."""
import asyncio
import copy
import hashlib
import os
from types import SimpleNamespace
import unittest
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from noise.connection import NoiseConnection, Keypair
import nacl.bindings

import bridge
from bitchat_noise import NoiseSessions, private_text, read_private_text
from bitchat_wire import encode_payload, decode_payload
from gui.core.desktop import DesktopSession
from gui.core.session import EngineConfig
from gui.pages.bridge_settings import BridgeSettingsPage
from gui.pages.chat import ChatPage
from gui.core.events import ClientStateEvent, ChatMessageEvent
from conversation_history import ConversationHistory
from gui.window import MainWindow
from gui.core.search import Finder
from PySide6.QtTest import QTest

from qt_test_app import APP


class NoiseWireTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Noise Wire Tests."""
        self.local = NoiseSessions(bytes(range(32)))
        remote_key = bytes(range(32, 64))
        public = nacl.bindings.crypto_scalarmult_base(remote_key)
        self.peer = hashlib.sha256(public).digest()[:8].hex()
        # The counterparty uses the library directly, not our session wrapper.
        self.remote = NoiseConnection.from_name(b'Noise_XX_25519_ChaChaPoly_SHA256')
        self.remote.set_as_responder()
        self.remote.set_keypair_from_private_bytes(Keypair.STATIC, remote_key)
        self.remote.set_prologue(b'')
        self.remote.start_handshake()
        self.remote.read_message(self.local.start(self.peer))
        third = self.local.handshake(self.peer, bytes(self.remote.write_message()), public)
        self.remote.read_message(third)

    def tearDown(self):
        """Release fixtures and restore process state after the test."""
        self.local.clear()

    def test_official_counter_layout_and_independent_aead(self):
        """Regression coverage: official counter layout and independent aead."""
        identity, plaintext = private_text('\u041f\u0440\u0438\u0432\u0435\u0442', 'fixed-id')
        wire = self.local.encrypt(self.peer, plaintext)
        self.assertEqual(wire[:4], b'\0' * 4)
        key = self.remote.noise_protocol.cipher_state_decrypt.k
        decoded = ChaCha20Poly1305(key).decrypt(b'\0' * 12, wire[4:], None)
        self.assertEqual(read_private_text(decoded), (identity, '\u041f\u0440\u0438\u0432\u0435\u0442'))
        key = self.remote.noise_protocol.cipher_state_encrypt.k
        response = b'\0\0\0\x07' + ChaCha20Poly1305(key).encrypt(b'\0' * 4 + (7).to_bytes(8, 'little'), b'answer', None)
        self.assertEqual(self.local.decrypt(self.peer, response), b'answer')
        with self.assertRaises(ValueError):
            self.local.decrypt(self.peer, response)

    def test_forged_nonce_does_not_advance_replay_window(self):
        """Regression coverage: forged nonce does not advance replay window."""
        with self.assertRaises(Exception):
            self.local.decrypt(self.peer, b'\xff\xff\xff\x00' + b'x' * 16)
        key = self.remote.noise_protocol.cipher_state_encrypt.k
        packet = b'\0' * 4 + ChaCha20Poly1305(key).encrypt(b'\0' * 12, b'valid', None)
        self.assertEqual(self.local.decrypt(self.peer, packet), b'valid')

    def test_bad_handshake_cannot_destroy_established_session(self):
        """Regression coverage: bad handshake cannot destroy established session."""
        with self.assertRaises(Exception):
            self.local.handshake(self.peer, b'x' * 96)
        self.assertTrue(self.local.ready(self.peer))

    def test_private_tlv_is_strict_and_byte_bounded(self):
        """Regression coverage: private tlv is strict and byte bounded."""
        _, value = private_text('\u044f' * 127)
        self.assertEqual(read_private_text(value)[1], '\u044f' * 127)
        with self.assertRaises(ValueError):
            private_text('\u044f' * 128)
        with self.assertRaises(ValueError):
            read_private_text(value + b'\0')

    def test_compression_limits_and_signature(self):
        """Regression coverage: compression limits and signature."""
        text = ('hello ' * 100).encode()
        packed, flag = encode_payload(text)
        self.assertEqual(flag, 4)
        self.assertEqual(decode_payload(packed), text)
        self.assertIsNone(decode_payload(b'\0\x01' + packed[2:]))
        self.assertIsNone(decode_payload(b'\0\0\0\0', version=2))
        loop = asyncio.new_event_loop()
        try:
            ble = bridge.BitchatBLEHandler(loop, 'test')
            packet = ble.build_packet(bridge.TYPE_MESSAGE, text)
            self.assertTrue(bridge.verify_packet_signature(packet, ble.signing_pub))
        finally:
            loop.close()


class DesktopRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Desktop Route Tests."""
        self.cfg = EngineConfig(desktop_client=True, transport={'kind': 'tcp', 'target': '192.0.2.1'},
                                chat_target={'kind': 'channel', 'index': 0})
        self.client = DesktopSession(self.cfg)
        self.client.loop = asyncio.get_running_loop()
        self.client.ble = bridge.BitchatBLEHandler(self.client.loop, 'test', client_mode=True)
        self.client._noise = NoiseSessions(self.client.ble.noise_private)
        self.client.ble._broadcast_packet = AsyncMock(return_value=True)
        self.started_radio = patch.object(bridge.MeshtasticHandler, 'start', return_value=None)
        self.started_radio.start()
        self.client._emit = Mock()

    async def asyncTearDown(self):
        """Release fixtures and restore process state after the test."""
        await self.client._end_relay(notify=False)
        await self.client._stop_client_profile()
        self.started_radio.stop()

    async def begin(self, kind='private', peer='a' * 16, node=123):
        """Begin the current state for Desktop Route Tests."""
        self.cfg.bridge_kind, self.cfg.private_peer = kind, peer
        self.cfg.chat_target = {'kind': 'dm', 'node': node} if kind == 'private' else {'kind': 'channel', 'index': 0}
        self.client._relay_requested = True
        await self.client._begin_relay()

    async def test_private_buffers_are_bound_to_each_participant(self):
        """Frozen buffers cannot cross independently selected private identities."""
        await self.begin('private', 'a' * 16, 123)
        first = dict(sealed=bridge.seal_text('first'), peer='a' * 16)
        self.client.ble.history_bitchat.append(first)
        await self.client._end_relay()
        await self.begin('private', 'b' * 16, 456)
        self.assertFalse(self.client.ble.history_bitchat)
        await self.client._end_relay()
        await self.begin('private', 'a' * 16, 123)
        self.assertEqual(list(self.client.ble.history_bitchat), [first])

    async def test_stale_radio_callback_cannot_cross_profiles(self):
        """Regression coverage: stale radio callback cannot cross profiles."""
        await self.begin()
        old_mesh = self.client.mesh
        stale = dict(sealed=bridge.seal_text('old route'), route_owner=old_mesh._route_token)
        await self.client._end_relay()
        await self.begin('private', 'a' * 16, 123)
        self.client.ble.private_delivery_callback = AsyncMock()
        await self.client.ble.deliver_history(stale)
        self.client.ble.private_delivery_callback.assert_not_awaited()

    async def test_wipe_destroys_identity_buffers_and_cached_names(self):
        """Regression coverage: wipe destroys identity buffers and cached names."""
        self.cfg.relay_blocklist = [dict(peer='a' * 16, signing_pub=b'k' * 32)]
        old_ble, old_noise = self.client.ble, self.client._noise
        self.client._records['a' * 16] = {'nickname': 'old-name'}
        self.client._relay_buffers[('old',)] = {'sealed': bridge.seal_text('old text')}
        self.client._outbox.append(dict(sealed=bridge.seal_text('queued')))
        bridge._ANNOUNCE_MEMORY['a' * 16] = (0, 'old-name')
        with patch.object(self.client, '_start_client_profile', new_callable=AsyncMock) as restart:
            await self.client.wipe()
            restart.assert_not_awaited()
        self.assertFalse(self.client._records or self.client._relay_buffers or self.client._outbox)
        self.assertFalse(bridge._ANNOUNCE_MEMORY)
        self.assertFalse(any(old_noise._private))
        self.assertEqual(old_ble.nickname, '')
        self.assertEqual(old_ble.my_id, b'')
        self.assertFalse(self.client.alive)
        self.assertIsNone(self.cfg.client_identity)
        self.assertEqual(self.cfg.relay_blocklist, [])

    async def test_wipe_is_terminal_and_never_generates_another_identity(self):
        """Regression coverage: wipe is terminal and never generates another identity."""
        self.client._nickname = 'MeshBridge0000'
        with patch('gui.core.desktop.ClientIdentity.generate') as generate:
            await self.client.wipe()
            self.client.start_client()
        generate.assert_not_called()
        self.assertEqual(self.client.cfg.name, '')
        self.assertTrue(self.client._closing)
        self.assertIsNone(self.client.cfg.client_identity)

    async def test_private_route_ignores_public_messages_and_wrong_dm_peer(self):
        """Regression coverage: private route ignores public messages and wrong dm peer."""
        await self.begin('private', 'a' * 16, 123)
        phone = bridge.BitchatBLEHandler(self.client.loop, 'public-speaker')
        raw = phone.build_packet(bridge.TYPE_MESSAGE, b'public text')
        self.client.ble._handle_packet(*self.client.ble._parse_packet(raw), raw=raw)
        self.assertFalse(self.client.ble.history_bitchat)
        self.client._noise.decrypt = Mock(return_value=private_text('private text', 'id')[1])
        self.client._send_private_control = AsyncMock()
        await self.client._receive_noise('b' * 16, 0x11, b'ciphertext', 0)
        self.assertFalse(self.client.ble.history_bitchat)
        await self.client._receive_noise('a' * 16, 0x11, b'ciphertext', 0)
        self.assertEqual(len(self.client.ble.history_bitchat), 1)
        entry = self.client.ble.history_bitchat[0]
        self.assertEqual(entry['destination'], 123)

    async def test_private_direction_and_timing_matrix(self):
        """Private radio replies target one selected phone under all nine direction/timing combinations."""
        expected = {'bitchat': (1, 0), 'meshtastic': (0, 1), 'both': (1, 1)}
        case = 0
        for direction, (phone_count, radio_count) in expected.items():
            for mode in ('automatic', 'manual', 'once'):
                case += 1
                with self.subTest(direction=direction, mode=mode):
                    await self.client._end_relay(notify=False)
                    peer = f'{case:016x}'
                    self.cfg.sync_direction, self.cfg.sync_mode = direction, mode
                    self.cfg.lora_send_interval = 0
                    tag, nickname = case % 2 == 1, case % 3 != 0
                    self.cfg.public_settings.update(show_tag=tag, show_nickname=nickname)
                    self.client._records[peer] = dict(peer=peer, nickname='Same name', verified=True)
                    await self.begin('private', peer, 123)
                    radio = Mock(metadata=SimpleNamespace(firmware_version='2.7.0'),
                        myInfo=SimpleNamespace(my_node_num=456),
                        nodesByNum={123: {'user': {'publicKey': b'k' * 32}}}, nodes={})
                    self.client.mesh.interface = radio
                    self.client.ble.connected['fixture-link'] = Mock()
                    self.client._send_private_control = AsyncMock()
                    self.client._noise.decrypt = Mock(return_value=private_text('phone text', f'phone-{case}')[1])
                    await self.client._receive_noise(peer, 0x11, b'fixture-ciphertext', 0)
                    self.client.mesh.on_receive(dict(id=case, fromId='!0000007b', to=456,
                        pkiEncrypted=True, decoded=dict(portnum='TEXT_MESSAGE_APP', text='radio text')), radio)
                    await asyncio.sleep(.01)
                    if mode != 'automatic':
                        self.assertEqual(len(self.client._outbox), 0)
                        radio.sendData.assert_not_called()
                        await self.client.ble.sync_new()
                    await self.client.mesh.flush_texts()
                    # A background flush may already own the drain on a slower CI runner.
                    async with asyncio.timeout(3):
                        while len(self.client._outbox) < phone_count or radio.sendData.call_count < radio_count:
                            await asyncio.sleep(.005)
                    self.assertEqual(len(self.client._outbox), phone_count)
                    self.assertEqual(radio.sendData.call_count, radio_count)
                    if phone_count:
                        entry = self.client._outbox[0]
                        self.assertEqual(entry['peer'], peer)
                        self.assertEqual(bridge.open_text(entry['sealed']),
                            ('[meshtastic] ' if tag else '') + ('!0000007b: ' if nickname else '') + 'radio text')
                    if radio_count:
                        self.assertEqual(radio.sendData.call_args.args[0].decode(),
                            ('[bitchat] ' if tag else '') + ('Same name: ' if nickname else '') + 'phone text')
                        self.assertEqual(radio.sendData.call_args.kwargs['destinationId'], 123)
                        self.assertIs(radio.sendData.call_args.kwargs['pkiEncrypted'], True)
                        self.assertIs(radio.sendData.call_args.kwargs['onResponseAckPermitted'], True)

    async def test_restarted_once_route_requires_a_new_explicit_batch(self):
        """Frozen automatic submissions cannot retain permission after a restart into one-shot mode."""
        peer = 'a' * 16
        await self.begin('private', peer, 123)
        history = dict(sealed=bridge.seal_text('waiting for radio'), peer=peer, queued_lora=True)
        self.client.ble.history_bitchat.append(history)
        self.client.mesh.pending_texts.append(dict(history=history, sealed=history['sealed'],
            channel=0, destination=123, queued_at=time.time()))
        inbound = dict(sealed=bridge.seal_text('waiting for phone'), route_owner=self.client.mesh._route_token)
        self.client.mesh.history_lora.append(inbound)
        await self.client._queue_private_relay(inbound)
        await self.client._end_relay(notify=False)
        self.cfg.sync_mode = 'once'
        await self.begin('private', peer, 123)
        self.assertEqual(len(self.client.mesh.pending_texts), 0)
        self.assertEqual(len(self.client._outbox), 0)
        self.assertFalse(history['queued_lora'])
        self.assertFalse(inbound.get('queued_client'))

    async def test_private_once_keeps_both_directions_formatted_at_admission(self):
        peer = 'a' * 16
        self.cfg.sync_mode = 'once'
        self.cfg.lora_send_interval = 0
        self.cfg.public_settings.update(show_tag=False, show_nickname=False)
        self.client._records[peer] = dict(peer=peer, nickname='Phone', verified=True)
        await self.begin('private', peer, 123)
        radio = Mock(metadata=SimpleNamespace(firmware_version='2.7.0'), myInfo=SimpleNamespace(my_node_num=456),
                     nodesByNum={123: {'user': {'publicKey': b'k' * 32}}}, nodes={})
        self.client.mesh.interface = radio
        self.client.ble.connected['fixture-link'] = Mock()
        self.client._send_private_control = AsyncMock()

        async def receive(message_id):
            self.client._noise.decrypt = Mock(return_value=private_text(f'phone-{message_id}', str(message_id))[1])
            await self.client._receive_noise(peer, 0x11, b'fixture', 0)
            self.client.mesh.on_receive(dict(id=message_id, fromId='!0000007b', to=456,
                pkiEncrypted=True, decoded=dict(portnum=1, text=f'radio-{message_id}')), radio)

        await receive(1)
        await self.client.apply_presentation(dict(show_tag=True, show_nickname=True))
        await receive(2)
        self.assertFalse(self.client._outbox)
        radio.sendData.assert_not_called()
        self.assertEqual(await self.client.ble.sync_new(), (2, 2))
        async with asyncio.timeout(3):
            while radio.sendData.call_count < 2:
                await self.client.mesh.flush_texts()
                await asyncio.sleep(.005)
        self.assertEqual([call.args[0].decode() for call in radio.sendData.call_args_list],
                         ['phone-1', '[bitchat] Phone: phone-2'])
        self.assertEqual([bridge.open_text(row['sealed']) for row in self.client._outbox],
                         ['radio-1', '[meshtastic] !0000007b: radio-2'])

    async def test_live_private_routes_keep_only_bounded_frozen_buffers(self):
        await self.begin()
        for node in range(200, 266):
            draft = copy.deepcopy(self.cfg)
            draft.chat_target = dict(kind='dm', node=node)
            await self.client._apply_profile(draft)
        self.assertEqual(len(self.client._relay_buffers), 64)
        self.assertNotIn(self.client._route_signature(self.cfg), self.client._relay_buffers)
        self.assertEqual(self.client.mesh._target_node_num(), 265)

    async def test_switch_admits_private_work_only_after_the_new_route_is_applied(self):
        peer = 'a' * 16
        await self.begin('private', peer, 123)
        session, ble, mesh = self.client, self.client.ble, self.client.mesh
        old = dict(route_owner=mesh._route_token, sealed=bridge.seal_text('old radio text'))
        entered, release = asyncio.Event(), asyncio.Event()
        draft = copy.deepcopy(self.cfg)
        draft.chat_target = dict(kind='dm', node=456)
        draft.public_settings['enabled'] = True

        async def configure(_settings):
            entered.set()
            await release.wait()

        payload = private_text('administrator text during change', 'private-switch')[1]
        session._noise.decrypt = Mock(return_value=payload)
        session._send_private_control = AsyncMock()
        with patch.object(session.public_bridge, 'configure', side_effect=configure):
            applying = asyncio.create_task(session._apply_profile(draft))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                self.assertEqual(mesh._target_node_num(), 123)
                self.assertFalse(mesh.private_mode_enabled)
                await session._receive_noise(peer, 0x11, b'fixture', session.generation)
                self.assertTrue(session._history.conversation(peer))
                self.assertFalse(ble.history_bitchat or mesh.pending_texts)
                self.assertFalse(await session._queue_private_relay(old))
            finally:
                release.set()
                await asyncio.wait_for(applying, 2)
        self.assertEqual(mesh._target_node_num(), 456)
        self.assertTrue(mesh.private_mode_enabled)
        self.assertFalse(await session._queue_private_relay(old))
        self.assertFalse(session._outbox)

    async def test_stop_revokes_a_pending_private_route_change(self):
        await self.begin('private', 'a' * 16, 123)
        session = self.client
        original = session._active_cfg
        draft = copy.deepcopy(self.cfg)
        draft.chat_target = dict(kind='dm', node=456)
        draft.public_settings['enabled'] = True
        entered, release = asyncio.Event(), asyncio.Event()

        async def configure(_settings):
            entered.set()
            await release.wait()

        with patch.object(session.public_bridge, 'configure', side_effect=configure):
            applying = asyncio.create_task(session._apply_profile(draft))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                session.request_stop()
            finally:
                release.set()
                await asyncio.wait_for(applying, 2)
        async with asyncio.timeout(2):
            while session.alive:
                await asyncio.sleep(.005)
        self.assertIs(session._active_cfg, original)
        self.assertFalse(session.supervisor.value['was_running'])

    async def test_private_policy_change_during_startup_waits_for_the_radio(self):
        session = self.client
        entered, release = asyncio.Event(), asyncio.Event()

        async def configure(_settings):
            entered.set()
            await release.wait()

        with patch.object(session.public_bridge, 'configure', side_effect=configure):
            startup = asyncio.create_task(self.begin())
            applying = None
            try:
                await asyncio.wait_for(entered.wait(), 2)
                draft = copy.deepcopy(self.cfg)
                draft.private_enabled = False
                applying = asyncio.create_task(session._apply_profile(draft))
                await asyncio.sleep(0)
                self.assertFalse(applying.done())
            finally:
                release.set()
                await asyncio.wait_for(startup, 2)
                if applying is not None:
                    await asyncio.wait_for(applying, 2)
        self.assertTrue(session._radio_ready)
        self.assertFalse(session.mesh.private_mode_enabled)

    async def test_radio_write_completion_does_not_remove_the_new_routes_first_message(self):
        await self.begin('private', 'a' * 16, 123)
        mesh = self.client.mesh
        mesh.interface = Mock()
        mesh.lora_send_interval = 0
        elapsed = time.time()
        before = dict(sealed=bridge.seal_text('already submitted'), queued_at=elapsed)
        after = dict(sealed=bridge.seal_text('unsubmitted next route'), queued_at=elapsed)
        mesh.pending_texts.append(before)
        entered, release = asyncio.Event(), threading.Event()

        def send(entry):
            if entry is not before:
                return False
            mesh.loop.call_soon_threadsafe(entered.set)
            return release.wait(2)

        with patch.object(mesh, '_send_entry', side_effect=send):
            flushing = asyncio.create_task(mesh.flush_texts())
            try:
                await asyncio.wait_for(entered.wait(), 2)
                mesh.pending_texts.clear()
                mesh.pending_texts.append(after)
            finally:
                release.set()
                await asyncio.wait_for(flushing, 2)
        self.assertTrue(before['submitted'])
        self.assertEqual(list(mesh.pending_texts), [after])

    async def test_radio_transport_change_preserves_live_contacts_and_exact_queue_ownership(self):
        peer = 'a' * 16
        await self.begin('private', peer, 123)
        session = self.client
        origin = copy.deepcopy(self.cfg)
        alternate = copy.deepcopy(self.cfg)
        alternate.transport['port'] = bridge.MESHTASTIC_TCP_PORT + 1
        contacts = self.cfg.internet_contacts
        contacts[peer] = dict(peer_favorite=False)
        old_mesh = session.mesh
        entry = dict(route_owner=old_mesh._route_token, sealed=bridge.seal_text('sealed before transport switch'))
        old_mesh.history_lora.append(entry)

        await session._apply_profile(alternate)
        self.assertIsNot(session.mesh, old_mesh)
        self.assertEqual(session.mesh.transport['port'], bridge.MESHTASTIC_TCP_PORT + 1)
        self.assertIs(self.cfg.internet_contacts, contacts)
        self.assertFalse(self.cfg.internet_contacts[peer]['peer_favorite'])
        self.assertFalse(session.mesh.history_lora)
        self.assertFalse(await session._queue_private_relay(entry))

        await session._apply_profile(origin)
        self.assertEqual(list(session.mesh.history_lora), [entry])
        self.assertEqual(entry['route_owner'], session.mesh._route_token)
        self.assertIs(self.cfg.internet_contacts, contacts)

    async def test_callback_from_previous_radio_or_public_mode_is_discarded(self):
        await self.begin()
        mesh = self.client.mesh
        old_interface = mesh.interface = Mock()
        epoch = self.client.public_bridge.epoch
        self.client.supervisor.receive = Mock(return_value=False)
        self.client.public_bridge.radio = Mock()
        packet = dict(fromId='!0000007b')
        mesh.interface = Mock()
        self.client._supervised_packet(packet, mesh, old_interface, epoch)
        self.client.supervisor.receive.assert_not_called()
        self.client.public_bridge.stop()
        self.client._supervised_packet(packet, mesh, mesh.interface, epoch)
        self.client.public_bridge.radio.assert_not_called()
        self.client._supervised_packet(packet, mesh, mesh.interface, self.client.public_bridge.epoch)
        self.client.public_bridge.radio.assert_called_once()

    async def test_both_chat_sends_remain_available_under_either_relay_profile(self):
        """Regression coverage: both chat sends remain available under either relay profile."""
        peer = 'a' * 16
        self.client._records[peer] = dict(peer=peer, nickname='same')
        for kind in ('private', 'public'):
            await self.begin(kind, peer, 123)
            await self.client._queue_chat(bridge.seal_text('public message'))
            await self.client._queue_chat(bridge.seal_text('private message'), peer)
            self.assertEqual([entry['peer'] for entry in list(self.client._outbox)[-2:]], [None, peer])
            await self.client._end_relay()

    async def test_private_meshtastic_requires_pki_and_pinned_key(self):
        """Regression coverage: private meshtastic requires pki and pinned key."""
        await self.begin('private', 'a' * 16, 123)
        mesh = self.client.mesh
        key = b'k' * 32
        radio = Mock(metadata=SimpleNamespace(firmware_version='2.7.0'),
                     nodesByNum={123: {'user': {'publicKey': key}}}, nodes={},
                     myInfo=SimpleNamespace(my_node_num=456))
        mesh.interface = radio
        entry = dict(sealed=bridge.seal_text('secret'), destination=123)
        self.assertTrue(mesh._send_entry(entry))
        self.assertTrue(radio.sendData.call_args.kwargs['pkiEncrypted'])
        radio.sendText.assert_not_called()
        self.assertFalse(mesh._send_entry(dict(entry, destination=None)))
        radio.nodesByNum[123]['user']['publicKey'] = b'z' * 32
        self.assertFalse(mesh._send_entry(entry))
        radio.nodesByNum[123]['user']['publicKey'] = key
        packet = dict(id=1, fromId='!0000007b', to=456, channel=0,
                      decoded=dict(portnum='TEXT_MESSAGE_APP', text='incoming reply'))
        mesh.on_receive(packet, radio)
        self.assertFalse(mesh.history_lora)
        mesh.on_receive(dict(packet, id=2, pkiEncrypted=True, to=789), radio)
        self.assertFalse(mesh.history_lora)
        mesh.on_receive(dict(packet, id=2, pkiEncrypted=True, publicKey=b'z' * 32), radio)
        mesh.on_receive(dict(packet, id=2, pkiEncrypted=True, publicKey=key, **{'from': 167}), radio)
        self.assertFalse(mesh.history_lora)
        mesh.on_receive(dict(packet, id=2, pkiEncrypted=True, publicKey=key, **{'from': 123}), radio)
        mesh.on_receive(dict(packet, id=3, pkiEncrypted=True), radio)
        self.assertEqual(len(mesh.history_lora), 2)
        await asyncio.sleep(.01)

    async def test_private_text_exceeding_radio_limit_stays_intact_and_unsent(self):
        """Regression coverage: private text exceeding radio limit stays intact and unsent."""
        await self.begin('private', 'a' * 16, 123)
        text = '\u044f' * 127
        self.client.ble._buffer_text(text, 'author', 'a' * 16, False)
        entry = self.client.ble.history_bitchat[-1]
        self.assertIn(text, bridge.open_text(entry['sealed']))
        self.assertTrue(entry.get('oversize'))
        self.assertFalse(self.client.mesh.pending_texts)

    async def test_public_profiles_and_broadcast_targets_are_rejected(self):
        """Legacy public options cannot allocate a radio or disable administrator chat."""
        for kind, target in [('public', dict(kind='dm', node=123)), ('private', dict(kind='all')),
                             ('private', dict(kind='channel', index=0)), ('private', dict(kind='dm', node=0xffffffff))]:
            with self.subTest(profile=kind, target=target):
                self.cfg.bridge_kind, self.cfg.private_peer, self.cfg.chat_target = kind, 'a' * 16, target
                self.client._relay_requested = True
                await self.client._begin_relay()
                self.assertIsNone(self.client.mesh)
                self.assertFalse(self.client._relay_running)
        self.assertTrue(await self.client._queue_chat(bridge.seal_text('administrator public chat')))

    async def test_successful_radio_forward_is_observable_once_in_public_chat(self):
        """Regression coverage: successful radio forward is observable once in public chat."""
        await self.begin()
        entry = dict(sealed=bridge.seal_text('radio message'), delivered=False)
        self.client.ble.relay_chat_callback = Mock()
        self.client.ble._mark_lora_delivered(entry, 'radio message')
        self.client.ble._mark_lora_delivered(entry, 'radio message')
        self.client.ble.relay_chat_callback.assert_called_once_with('radio message')

    async def test_private_receipt_before_write_completion_is_not_lost(self):
        """Regression coverage: private receipt before write completion is not lost."""
        from gui.core.events import ChatStatusEvent
        peer = 'a' * 16
        self.client._records[peer] = dict(peer=peer)
        self.client.ble.connected['link'] = object()
        identity = await self.client._queue_chat(bridge.seal_text('test'), peer)
        self.client._noise.ready = Mock(return_value=True)
        self.client._noise.encrypt = Mock(return_value=b'c' * 30)
        self.client._noise.decrypt = Mock(return_value=b'\x03' + identity.encode())
        async def write(_packet):
            """Persist validated profile values unless this lifecycle has blocked writes."""
            await self.client._receive_noise(peer, 0x11, b'ciphertext', 0)
            return True
        self.client.ble._broadcast_packet = AsyncMock(side_effect=write)
        task = asyncio.create_task(self.client._flush_outbox())
        try:
            async with asyncio.timeout(2):
                while self.client._outbox:
                    await asyncio.sleep(.01)
            statuses = [call.args[1] for call in self.client._emit.call_args_list
                        if isinstance(call.args[1], ChatStatusEvent)]
            self.assertTrue(any(event.status == 'delivered' for event in statuses))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.client.ble.connected.clear()

    async def test_administrator_chat_sends_do_not_enter_radio_with_public_bridge_running(self):
        """Regression coverage: administrator chat sends do not enter radio with public bridge running."""
        await self.begin()
        peer = 'a' * 16
        self.client._records[peer] = dict(peer=peer, nickname='phone')
        self.client.ble.connected['link'] = object()
        self.client.ble._on_bitchat_text = Mock()
        self.client._noise.ready = Mock(return_value=True)
        self.client._noise.encrypt = Mock(return_value=b'c' * 30)
        await self.client._queue_chat(bridge.seal_text('public admin message'))
        await self.client._queue_chat(bridge.seal_text('private admin message'), peer)
        task = asyncio.create_task(self.client._flush_outbox())
        try:
            async with asyncio.timeout(2):
                while self.client.ble._broadcast_packet.await_count < 2:
                    await asyncio.sleep(.01)
            self.assertEqual(self.client.ble._broadcast_packet.await_count, 2)
            self.assertEqual(len(self.client._outbox), 1)  # Private text awaits its receipt.
            self.client.ble._on_bitchat_text.assert_not_called()
            self.assertFalse(self.client.ble.history_bitchat)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.client.ble.connected.clear()

    async def test_blocked_private_phone_can_chat_but_neither_relay_direction_runs(self):
        """Regression coverage: blocked private phone can chat but neither relay direction runs."""
        peer = 'a' * 16
        await self.begin('private', peer, 123)
        self.client._records[peer] = dict(peer=peer, nickname='Owner', signing_pub=b'k' * 32)
        self.client._apply_blocklist([dict(peer=peer, signing_pub=b'k' * 32)])
        self.client._noise.decrypt = Mock(return_value=private_text('private admin discussion', 'test-id')[1])
        self.client._noise.encrypt = Mock(return_value=b'c' * 30)
        await self.client._receive_noise(peer, 0x11, b'ciphertext', 0)
        history = self.client.chat_snapshot()
        self.assertEqual(bridge.open_text(history[-1].sealed), 'private admin discussion')
        self.assertFalse(self.client.ble.history_bitchat)
        self.assertFalse(self.client.mesh.pending_texts)
        self.assertFalse(await self.client._queue_private_relay(dict(sealed=bridge.seal_text('radio reply'))))
        self.assertTrue(await self.client._queue_chat(bridge.seal_text('admin reply'), peer))

    async def test_blocking_discards_buffered_authors_across_frozen_routes(self):
        """Regression coverage: blocking discards buffered authors across frozen routes."""
        peer = 'a' * 16
        await self.begin()
        self.client.ble.history_bitchat.append(dict(peer=peer, sealed=bridge.seal_text('active')))
        self.client._relay_buffers[('other',)] = dict(bitchat=[dict(peer=peer, sealed=bridge.seal_text('frozen'))])
        self.client._apply_blocklist([dict(peer=peer, signing_pub=b'k' * 32)])
        self.assertFalse(self.client.ble.history_bitchat)
        self.assertFalse(self.client._relay_buffers[('other',)]['bitchat'])


class ProfileUITests(unittest.TestCase):
    def test_status_has_four_text_sections_and_never_displays_message_body(self):
        """Regression coverage: status has four text sections and never displays message body."""
        from gui.pages.bit import BitPage
        page = BitPage(None)
        page.on_event(ClientStateEvent('self', 'c' * 16, True, (dict(peer='a' * 16),),
                                      (dict(peer='a' * 16),), private_sessions=1, advertising=True))
        page.on_event(ChatMessageEvent('secret-id', 'a' * 16, 'same', bridge.seal_text('secret body'), True))
        self.assertEqual(set(page.sections), {'private', 'public', 'geo', 'bridge'})
        self.assertNotIn('secret body', '\n'.join(label.text() for label in page.sections.values()))
        self.assertIn('1', page.sections['private'].text())
        page.close()

    def test_desktop_starts_without_radio_and_wipe_closes_without_restart(self):
        """Regression coverage: desktop starts without radio and wipe closes without restart."""
        async def idle(*args):
            """Return the current idle used by test desktop starts without radio and wipe closes without restart."""
            await asyncio.Event().wait()
        def incoming(_handler):
            """Return the current incoming used by test desktop starts without radio and wipe closes without restart."""
            return SimpleNamespace(run=idle, stop=AsyncMock(), advertising=True)
        def until(predicate):
            """Return the current until used by test desktop starts without radio and wipe closes without restart."""
            deadline = time.monotonic() + 5
            while not predicate() and time.monotonic() < deadline:
                APP.processEvents()
                time.sleep(.005)
            self.assertTrue(predicate())
        with tempfile.TemporaryDirectory() as directory, \
             patch('gui.privacy_lifecycle.set_login_start'), \
             patch.object(bridge.BitchatBLEHandler, 'scanner', idle), \
             patch.object(bridge.BitchatBLEHandler, 'announce_loop', idle), \
             patch.object(bridge.BitchatBLEHandler, 'maintenance_loop', idle), \
             patch('windows_peripheral.WindowsPeripheral', side_effect=incoming) as peripheral, \
             patch.object(bridge, '_keep_dumps_off_memory', return_value=True):
            config = str(Path(directory) / 'MeshBridge.config')
            bridge.save_config(config, {'name': 'old-name'})
            window = MainWindow(EngineConfig(config_path=config, profile_path=config, desktop_client=True,
                                            enable_peripheral=True), autostart=False, finder=Finder())
            window._privacy_runtime = directory
            window.show()
            until(lambda: window._bridge._ready.is_set())
            window._bridge._records['a' * 16] = dict(peer='a' * 16, nickname='old-name')
            window.wipe_application(confirmed=True)
            until(lambda: getattr(window, '_wipe_complete', False))
            self.assertFalse(window.isVisible())
            self.assertFalse(window._bridge.client_alive)
            self.assertIsNone(window._bridge.cfg.client_identity)
            self.assertFalse(Path(config).exists())
            self.assertFalse(window._bridge._records)
            self.assertEqual(peripheral.call_count, 1)
            self.assertEqual(window._wipe_failures, 0)
            window.close()

    def test_private_readiness_requires_selected_endpoints(self):
        """A channel cannot make the private bridge ready."""
        from gui.core.search import Finder
        from route_card_fixture import apply_radio_card
        window = MainWindow(EngineConfig(), autostart=False, finder=Finder())
        try:
            page = window.radio
            page.set_transport(dict(kind='tcp', target='192.0.2.1'))
            page.on_chats([dict(label='Channel', target=dict(kind='channel', index=0))],
                          [dict(label='node', target=dict(kind='dm', node=42))])
            self.assertFalse(page.can_start())
            self.assertEqual(page.node_picker.count(), 1)
            page.set_phone(dict(peer='a' * 16, nickname='peer'))
            page.set_chat(dict(kind='dm', node=42))
            self.assertFalse(page.can_start())
            apply_radio_card(page, peer=42)
            phone = dict(peer='a' * 16, nickname='peer', signing_pub=b'a' * 32)
            page.on_phones([phone])
            page.set_engine_phone(phone)
            self.assertTrue(page.can_start())
            page.set_chat(dict(kind='channel', index=0))
            self.assertFalse(page.can_start())
        finally:
            window.close()

    def test_duplicate_nicknames_never_share_private_history(self):
        """Regression coverage: duplicate nicknames never share private history."""
        page = ChatPage(None, mode='private')
        first, second = 'a' * 16, 'b' * 16
        page.on_event(ClientStateEvent('self', 'c' * 16, True, (
            dict(peer=first, nickname='same-name'), dict(peer=second, nickname='same-name'))))
        page.on_event(ChatMessageEvent('1', first, 'same-name', bridge.seal_text('first secret'), True))
        page.on_event(ChatMessageEvent('2', second, 'same-name', bridge.seal_text('second secret'), True))
        page.recipient.setCurrentIndex(page.recipient.findData(first))
        self.assertIn('first secret', page.messages.toPlainText())
        self.assertNotIn('second secret', page.messages.toPlainText())
        page.recipient.setCurrentIndex(page.recipient.findData(second))
        self.assertIn('second secret', page.messages.toPlainText())
        self.assertNotIn('first secret', page.messages.toPlainText())
        page.close()

    def test_chat_history_limits_are_per_conversation(self):
        """Regression coverage: chat history limits are per conversation."""
        history = ConversationHistory(per_conversation=2)
        for peer in ('a' * 16, 'b' * 16):
            for number in range(3):
                history.append(ChatMessageEvent(str(number), peer, 'same', bridge.seal_text(str(number)), True))
        self.assertEqual([event.message_id for event in history.conversation('a' * 16)], ['1', '2'])
        self.assertEqual(len(history.conversation('b' * 16)), 2)
        self.assertFalse(history.conversation())

    def test_legacy_public_draft_never_enables_the_new_public_mode(self):
        """Only versioned, explicit mode choices can enable public forwarding."""
        page = BridgeSettingsPage(None)
        page.restore_settings(dict(bridge_kind='public', public=dict(sources='all')))
        self.assertFalse(hasattr(page, 'public_selector'))
        self.assertFalse(hasattr(page, '_public'))
        self.assertFalse(page.valid())
        page.select_peer(dict(peer='a' * 16))
        page.select_node(dict(kind='dm', node=42))
        cfg = EngineConfig(bridge_kind='public', forward_mode='all')
        page.configure(cfg)
        self.assertEqual((cfg.bridge_kind, cfg.private_peer, cfg.forward_sources),
                         ('private', 'a' * 16, ('a' * 16,)))
        self.assertEqual(cfg.chat_target, dict(kind='dm', node=42))
        self.assertFalse(page.settings()['public']['enabled'])
        self.assertTrue(page.settings()['private_enabled'])
        page.close()
