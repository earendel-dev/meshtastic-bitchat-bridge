"""Tor sources reuse the real bridge queues without widening geochat or BLE admission."""
import asyncio
import copy
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
import nostr_sdk as ns
import bridge
from bitchat_noise import private_text, read_private_text
from tor_bridge import contact_token, contact_rows
import test_public_integration as public_fixtures


class TorBridgeTests(public_fixtures.BitchatPublicIntegrationTests):
    async def asyncSetUp(self):
        """Attach a verified Tor contact to an inert SDK boundary and actual desktop handlers."""
        await super().asyncSetUp()
        self.peer = self.phone.my_id.hex()
        self.contact = dict(nickname='Tor peer', signing_pub=self.phone.signing_pub,
            npub=ns.Keys.generate().public_key().to_bech32())
        self.cfg.internet_contacts[self.peer] = self.contact
        self.token = contact_token(self.peer, self.contact)
        self.session._internet = SimpleNamespace(settings=SimpleNamespace(enabled=True,
            tor=True, embedded_tor=True), client=object(), can_send_private=lambda peer: True,
            send_private=AsyncMock())
        self.session._tor.snapshot = Mock(return_value=dict(status='ready'))
        self.session._last_internet_state = dict(connected=1, status='online')
        selected = copy.deepcopy(self.cfg)
        selected.private_source = self.token
        await self.session._apply_profile(selected)
        # These tests drive each queue handoff explicitly. Hosted runners may
        # otherwise drain the queue while envelope encryption yields to a thread.
        for task in self.session._relay_tasks:
            task.cancel()
        await asyncio.gather(*self.session._relay_tasks, return_exceptions=True)
        self.session._relay_tasks.clear()
        # enqueue_text also schedules an immediate flush independently of those
        # periodic tasks. Keep the real queue/SDK guard; drive submission below.
        self.session.mesh.flush_texts = AsyncMock()

    async def test_tor_private_ingress_and_duplicate_and_wrong_contact(self):
        """Only the exact selected Tor identity can enter the private PKI queue once."""
        self.session.public_bridge.stop()
        payload = private_text('..', 'tor-native-id')[1]
        await self.session._receive_internet_private(self.peer, payload)
        await self.session._receive_internet_private(self.peer, payload)
        self.assertEqual(len(self.session.ble.history_bitchat), 1)
        self.assertEqual(len(self.session.mesh.pending_texts), 1)
        entry = self.session.mesh.pending_texts[0]
        self.assertTrue(self.session.mesh._send_entry(entry))
        self.assertEqual(self.interface.sent[-1][1]['destinationId'], 20)
        self.assertTrue(self.interface.sent[-1][1]['pkiEncrypted'])
        self.assertFalse(self.session.ble.connected)

    async def test_radio_queue_rechecks_tor_permission_and_key(self):
        """Revocation freezes already queued RF work and never substitutes the BLE link."""
        await self.session._receive_internet_private(self.peer, private_text('.', 'one')[1])
        entry = self.session.mesh.pending_texts[0]
        self.session._internet.settings.tor = False
        self.session.ble.connected['fixture'] = object()
        self.assertFalse(self.session.mesh._send_entry(entry))
        self.assertFalse(self.interface.sent)
        self.session.ble.connected.clear()
        self.session._internet.settings.tor = True
        self.cfg.internet_contacts[self.peer] = dict(self.contact, npub=ns.Keys.generate().public_key().to_bech32())
        self.assertFalse(self.session.mesh._send_entry(entry))
        self.assertFalse(self.interface.sent)

    async def test_tor_contact_to_channel_and_channel_reply(self):
        """Use the selected contact as a channel source and return text privately over Tor."""
        options = dict(self.cfg.public_settings, source=self.token)
        await self.session.public_bridge.configure(options)
        await self.session._receive_internet_private(self.peer, private_text('....', 'channel-id')[1])
        await self.session.public_bridge.tick(private_pending=False)
        payload, options = self.interface.sent[-1]
        self.assertEqual(options['destinationId'], 0xffffffff)
        self.assertEqual(payload.decode(), 'Tor peer: ....')
        await self.session._public_send_chat(self.token, '[MB1:' + 'a' * 24 + ':1/1] Radio: ..', 'radio-operation')
        recipient, packet = self.session._internet.send_private.call_args.args
        self.assertEqual(recipient, self.peer)
        self.assertEqual(read_private_text(self.session.ble._parse_packet(packet)[-1]),
                         ('radio-operation', 'Radio: ..'))

    async def test_tor_tag_and_unicode_byte_budget_on_both_radio_destinations(self):
        await self.session.public_bridge.configure(dict(self.cfg.public_settings, source=self.token))
        await self.session.apply_presentation(dict(show_tag=True, show_nickname=True))
        text = '\u044f' * 111
        await self.session._receive_internet_private(self.peer, private_text(text, 'unicode-tor')[1])
        self.assertTrue(self.session.mesh._send_entry(self.session.mesh.pending_texts[0]))
        radio_body, radio_options = self.interface.sent[-1]
        self.assertEqual(radio_body.decode(), '[bitchat] ' + text)
        self.assertEqual(radio_options['destinationId'], 20)
        await self.session.public_bridge.tick()
        for _ in range(len(self.session.public_bridge.queues[self.session.public_bridge.scope])):
            self.session.public_bridge.last_radio = 0
            await self.session.public_bridge.tick()
        frames = [payload.decode() for payload, kwargs in self.interface.sent
                  if kwargs['destinationId'] == 0xffffffff]
        self.assertEqual(''.join(frames), '[bitchat] Tor peer: ' + text)

        nickname = '\U0001f30d' * 24
        self.assertTrue(self.session.public_bridge.radio(dict(id=504, **{'from': 20}, to=0xffffffff,
            channel=1, decoded=dict(portnum=1, text=text)), nickname))
        await self.session.public_bridge.tick(private_pending=True)
        _, packet = self.session._internet.send_private.await_args.args
        parsed = read_private_text(self.session.ble._parse_packet(packet)[-1])
        self.assertEqual(parsed[1], '[meshtastic] ' + text)

    async def test_default_ble_route_keeps_tor_admin_only(self):
        """Unselected Tor contact text remains administrator chat with no RF publication."""
        self.session._active_cfg.private_source = 'ble'
        await self.session._receive_internet_private(self.peer, private_text('.', 'admin-only')[1])
        self.assertFalse(self.session.ble.history_bitchat)
        self.assertFalse(self.session.mesh.pending_texts)

    async def test_ui_descriptor_and_signature_isolate_sources(self):
        """A source change changes route ownership and keeps the existing minimal roster."""
        from gui.pages.radio import RadioPage
        from gui.widgets.peer_roster import peer_label
        rows = self.session.bridge_contacts([])
        self.assertEqual(rows[0]['source'], self.token)
        self.assertIn('Tor', peer_label(rows[0]))
        page = RadioPage(None)
        try:
            page.on_phones(rows)
            page.set_phone(rows[0])
            cfg = copy.deepcopy(self.cfg)
            page.sync.configure(cfg)
            self.assertEqual(cfg.private_source, self.token)
            self.assertGreaterEqual(page.sync.public.source.findData(self.token), 0)
            ble_cfg = copy.deepcopy(cfg)
            ble_cfg.private_source = 'ble'
            self.assertNotEqual(self.session._route_signature(cfg), self.session._route_signature(ble_cfg))
        finally:
            page.close()
            page.deleteLater()

    async def test_unconfirmed_contacts_never_become_tor_sources(self):
        """A nickname or Nostr key alone cannot create a verified forwarding choice."""
        self.assertFalse(contact_rows({self.peer: dict(nickname='same', npub=self.contact['npub'])}))

    async def test_ambiguous_saved_keys_are_hidden_until_one_contact_is_selected(self):
        """Compare equivalent Nostr key encodings without removing saved BLE identities."""
        other = '02' * 8
        self.cfg.internet_contacts[other] = dict(self.contact,
            npub=ns.PublicKey.parse(self.contact['npub']).to_hex())
        self.assertEqual(self.session.bridge_contacts([]), ())
        self.assertEqual(len(self.cfg.internet_contacts), 2)
        del self.cfg.internet_contacts[other]
        self.assertEqual([row['peer'] for row in self.session.bridge_contacts([])], [self.peer])

    async def verify_link(self, remote):
        """Drive the signed contact challenge through the ordinary desktop entry point."""
        from client_identity import ClientIdentity
        from identity_verification import VerificationSessions, make_url

        self.cfg.client_identity = ClientIdentity.generate()
        self.session._noise = Mock(ready=Mock(return_value=True))
        self.session._send_private_control = AsyncMock(return_value=True)
        url = make_url(remote, 'Verified BLE', self.contact['npub'])
        self.assertEqual(await self.session.verify_contact(url), remote.peer)
        challenge = self.session._send_private_control.await_args.args[1]
        response = VerificationSessions().answer(self.cfg.client_identity.peer, challenge[1:], remote)
        self.session._noise.decrypt.return_value = response
        await self.session._receive_noise(remote.peer, 0x11, b'fixture', self.session.generation)

    async def test_conflicting_nostr_link_still_verifies_the_bluetooth_identity(self):
        """A signed link verifies the live Noise peer without replacing an association it shares."""
        from client_identity import ClientIdentity
        from gui.core import events as ev

        remote = ClientIdentity.generate()
        await self.verify_link(remote)
        self.assertIs(self.cfg.internet_contacts[self.peer], self.contact)
        self.assertNotIn(remote.peer, self.cfg.internet_contacts)
        self.assertEqual(self.session._records[remote.peer]['signing_pub'], bytes(remote.signing_key.verify_key))
        self.session._emit.assert_any_call(self.session.event, ev.VerificationEvent(remote.peer, 'verified'))

    async def test_signed_reverification_preserves_the_matching_contacts_revocation(self):
        """A verified Bluetooth identity keeps an explicit pause on its existing Internet route."""
        from client_identity import ClientIdentity

        self.contact.update(peer_favorite=False, noise_pub=self.phone.noise_public, added_at=123)
        self.assertFalse(self.session._tor_source_valid(self.token))
        remote = ClientIdentity(bytes(self.phone.signing_key), self.phone.noise_private)
        await self.verify_link(remote)
        verified = self.cfg.internet_contacts[self.peer]
        self.assertFalse(verified['peer_favorite'])
        self.assertEqual(verified['added_at'], 123)
        self.assertEqual(contact_token(self.peer, verified), self.token)
        self.assertFalse(self.session._tor_source_valid(self.token))

    async def test_official_favorite_controls_are_not_forwarded_and_revoke_queued_work(self):
        """Authenticated favorite notifications change permission, never publish control text."""
        await self.session._receive_internet_private(self.peer, private_text('..', 'before-revocation')[1])
        entry = self.session.mesh.pending_texts[0]
        for text, message_id in (('[UNFAVORITED]:', 'revoke'), ('[FAVORITED]:' + self.contact['npub'], 'restore')):
            await self.session._receive_internet_private(self.peer, private_text(text, message_id)[1])
            self.assertEqual(len(self.session.mesh.pending_texts), 1)
            self.assertEqual(len(self.session._history.conversation(self.peer)), 1)
            if message_id == 'revoke':
                self.assertFalse(self.session.mesh._send_entry(entry))
                self.assertFalse(self.session._tor_source_valid(self.token))
            else:
                self.assertTrue(self.session._tor_source_valid(self.token))
        # Replayed old controls cannot undo a later authenticated change.
        await self.session._receive_internet_private(self.peer, private_text('[UNFAVORITED]:', 'revoke')[1])
        self.assertTrue(self.session._tor_source_valid(self.token))
        await self.session._receive_favorite(self.peer,
            '[FAVORITED]:' + ns.Keys.generate().public_key().to_bech32(), 'different-key')
        self.assertFalse(self.session._tor_source_valid(self.token))
        self.assertEqual(self.contact['npub'], self.cfg.internet_contacts[self.peer]['npub'])

    async def test_tor_favorite_revocation_wins_at_the_same_time_after_restart(self):
        """Retain authenticated permission ordering across profile reloads and unrelated saves."""
        from gui.core.desktop import DesktopSession
        from gui.core.session import EngineConfig

        with TemporaryDirectory() as directory:
            path = str(Path(directory) / 'profile.config')
            self.cfg.config_path = path
            bridge.save_config(path, dict(internet_contacts=self.cfg.internet_contacts))
            favorite, revoke = '[FAVORITED]:' + self.contact['npub'], '[UNFAVORITED]:'
            sent_at = int(time.time()) - 10
            await self.session._receive_internet_private(self.peer, private_text(favorite, 'first')[1], sent_at=sent_at)
            old_settings = bridge.load_config(path)
            await self.session._receive_internet_private(self.peer, private_text(revoke, 'second')[1], sent_at=sent_at)
            old_settings['name'] = 'settings update'
            bridge.save_config(path, old_settings)
            saved = bridge.load_config(path)
            saved_contact = saved['internet_contacts'][self.peer]
            self.assertFalse(saved_contact['peer_favorite'])
            self.assertEqual(saved_contact['favorite_control_at'], sent_at * 1_000_000_000)
            self.assertNotEqual(saved_contact['favorite_control_id'], 'second')
            self.assertEqual(saved['name'], 'settings update')
            restored = DesktopSession(EngineConfig(config_path=path, internet_contacts=saved['internet_contacts']))
            restored.ble = self.session.ble
            restored._emit = Mock()
            for date in (sent_at - 1, sent_at):
                await restored._receive_internet_private(self.peer, private_text(favorite, f'old-{date}')[1], sent_at=date)
                self.assertFalse(restored.cfg.internet_contacts[self.peer]['peer_favorite'])
            await restored._receive_internet_private(self.peer, private_text(favorite, 'new-favorite')[1], sent_at=sent_at + 1)
            self.assertTrue(bridge.load_config(path)['internet_contacts'][self.peer]['peer_favorite'])

    async def test_legacy_revocation_ignores_stored_tor_notifications_and_keeps_live_ble(self):
        """An older profile with a disabled contact stays closed while old relay history arrives."""
        self.contact['peer_favorite'] = False
        baseline = self.session._favorite_session_at // 1_000_000_000
        unauthorized = ('[FAVORITED]:', '[FAVORITED] note:' + self.contact['npub'])
        for index, favorite in enumerate(unauthorized):
            await self.session._receive_internet_private(self.peer, private_text(favorite, f'invalid-{index}')[1], sent_at=baseline + 2)
            self.assertFalse(self.contact['peer_favorite'])
        favorite = '[FAVORITED]:' + self.contact['npub']
        await self.session._receive_internet_private(self.peer, private_text(favorite, 'old-favorite')[1], sent_at=baseline)
        self.assertFalse(self.contact['peer_favorite'])
        await self.session._receive_favorite(self.peer, favorite, 'live-ble')
        self.assertTrue(self.contact['peer_favorite'])

    async def test_revocation_save_failure_stays_closed_and_retries_without_a_receipt(self):
        """Expose a failed protected save without reopening the relay or acknowledging the change."""
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / 'profile.config')
            self.cfg.config_path = path
            bridge.save_config(path, dict(internet_contacts=self.cfg.internet_contacts))
            payload = private_text('[UNFAVORITED]:', 'save-revocation')[1]
            sent_at = int(time.time())
            with patch('gui.core.desktop.save_favorite_state', side_effect=OSError('test volume unavailable')):
                self.assertIsNone(await self.session._receive_internet_private(self.peer, payload, sent_at=sent_at))
                self.assertFalse(self.contact['peer_favorite'])
                self.assertFalse(self.session._tor_source_valid(self.token))
            self.assertIsInstance(await self.session._receive_internet_private(self.peer, payload, sent_at=sent_at), bytes)
            self.assertFalse(bridge.load_config(path)['internet_contacts'][self.peer]['peer_favorite'])

    async def test_old_control_does_not_attach_to_a_replaced_protected_contact_key(self):
        """Commit only against the association that was authenticated for this relay control."""
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / 'profile.config')
            self.cfg.config_path = path
            key = ns.Keys.generate().public_key().to_bech32()
            bridge.save_config(path, dict(internet_contacts={self.peer: dict(self.contact, npub=key)}))
            payload = private_text('[UNFAVORITED]:', 'retired-association')[1]
            self.assertIsNone(await self.session._receive_internet_private(self.peer, payload, sent_at=int(time.time())))
            self.assertFalse(self.contact['peer_favorite'])
            replaced = bridge.load_config(path)['internet_contacts'][self.peer]
            self.assertEqual(replaced['npub'], key)
            self.assertNotIn('favorite_control_at', replaced)

    async def test_verified_contact_announces_the_official_nostr_favorite_key_once(self):
        """Share the existing desktop account key after verification without another GUI or relay owner."""
        from client_identity import ClientIdentity
        from location_channels import keys_for
        from bitchat_noise import read_private_text
        self.cfg.client_identity = ClientIdentity.generate()
        self.session._noise = SimpleNamespace(ready=lambda peer: True)
        self.session._send_private_control = AsyncMock(return_value=True)
        await self.session._announce_internet_contact(self.peer)
        await self.session._announce_internet_contact(self.peer)
        self.session._send_private_control.assert_awaited_once()
        peer, packet = self.session._send_private_control.call_args.args
        self.assertEqual(peer, self.peer)
        self.assertEqual(read_private_text(packet)[1], '[FAVORITED]:' + keys_for(self.cfg.client_identity).public_key().to_bech32())

    async def test_tor_and_relay_readiness_remain_distinct(self):
        """Bootstrap alone is insufficient and disconnecting the relay freezes retained work."""
        await self.session._receive_internet_private(self.peer, private_text('.', 'disconnect')[1])
        entry = self.session.mesh.pending_texts[0]
        for state in (dict(status='connecting', connected=0), dict(status='disabled', connected=0)):
            self.session._internet_event('state', state)
            self.assertFalse(self.session._tor_source_valid(self.token))
            self.assertFalse(self.session.mesh._send_entry(entry))
        self.session._internet_event('state', dict(status='online', connected=1))
        self.assertTrue(self.session._tor_source_valid(self.token))

    async def test_authenticated_nostr_packet_enters_selected_radio_route(self):
        """Decrypt real signed gift wraps and validate packet identity before radio admission."""
        import base64
        import nostr_envelope
        from client_identity import ClientIdentity
        from internet_client import InternetClient
        remote_keys = ns.Keys.generate()
        self.contact['npub'] = remote_keys.public_key().to_bech32()
        self.token = contact_token(self.peer, self.contact)
        self.session._active_cfg.private_source = self.token
        self.session.mesh.private_source = self.token
        self.session.ble.relay_source = self.token
        receiver = InternetClient(ClientIdentity.generate(), 'fixture', lambda *args: None,
            self.session._receive_internet_private, self.cfg.internet_contacts)
        payload = private_text('..', 'cryptographic-message')[1]
        packet = self.phone.build_private_packet(0x11, payload, receiver.identity.peer)
        content = 'bitchat1:' + base64.urlsafe_b64encode(packet).decode().rstrip('=')
        event = nostr_envelope.wrap(content, remote_keys, receiver.keys.public_key())
        self.assertTrue(self.session._tor_source_valid(self.token))
        self.assertEqual(self.peer, self.phone._parse_packet(packet)[0].hex())
        await receiver._private_message(event)
        await receiver._private_message(event)
        self.assertEqual(len(self.session.mesh.pending_texts), 1)
        self.assertTrue(self.session.mesh._send_entry(self.session.mesh.pending_texts[0]))
        self.assertEqual(self.interface.sent[-1][1]['destinationId'], 20)
        forged = nostr_envelope.wrap(content, ns.Keys.generate(), receiver.keys.public_key())
        retained = len(self.session.ble.history_bitchat)
        await receiver._private_message(forged)
        self.assertEqual(len(self.session.ble.history_bitchat), retained)

    async def test_official_android_gift_wrap_enters_the_selected_pki_route(self):
        """Replay a fixture produced by unchanged official Kotlin crypto and packet codecs."""
        from client_identity import ClientIdentity
        from internet_client import InternetClient
        fixture = json.loads((Path(__file__).parent / 'fixtures/android_nostr_v2_2_0.json').read_text())
        peer = fixture['sender_peer']
        contact = dict(self.contact, npub=ns.PublicKey.parse(fixture['sender_public']).to_bech32())
        self.cfg.internet_contacts[peer] = contact
        self.session._active_cfg.private_peer = peer
        self.session._active_cfg.private_source = contact_token(peer, contact)
        self.session.ble.bitchat_sources = {peer}
        self.session.ble.bound_peer = None
        receiver = InternetClient(ClientIdentity.generate(), 'fixture', lambda *_: None,
            self.session._receive_internet_private, self.cfg.internet_contacts)
        receiver.keys = ns.Keys.parse(fixture['recipient_secret'])
        receiver.identity = SimpleNamespace(peer=fixture['recipient_peer'])
        with patch('nostr_envelope.time.time', return_value=fixture['timestamp']):
            await receiver._private_message(ns.Event.from_json(json.dumps(fixture['event'])))
        self.assertEqual(len(self.session.mesh.pending_texts), 1)
        entry = self.session.mesh.pending_texts[0]
        self.assertTrue(self.session.mesh._send_entry(entry))
        self.assertEqual(self.interface.sent[-1][1]['destinationId'], 20)
        self.assertTrue(self.interface.sent[-1][1]['pkiEncrypted'])

    async def test_bluetooth_and_tor_are_distinct_choices_without_automatic_fallback(self):
        """Equal peer names/keys preserve the selected transport when the roster changes."""
        from gui.pages.radio import RadioPage
        nearby = dict(peer=self.peer, nickname='Tor peer', signing_pub=self.phone.signing_pub,
            verified=True, target='fixture-address')
        rows = self.session.bridge_contacts([nearby], {self.peer})
        self.assertEqual(len(rows), 2)
        page = RadioPage(None)
        try:
            page.on_phones(rows)
            page.set_phone(rows[1])
            page.on_phones(rows)
            self.assertEqual(page.phone['source'], self.token)
            self.session._internet.settings.tor = False
            rows = self.session.bridge_contacts([nearby], {self.peer})
            page.on_phones(rows)
            self.assertEqual(page.phone['source'], self.token)
        finally:
            page.close()
            page.deleteLater()
