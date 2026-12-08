"""Tor sources reuse the real bridge queues without widening geochat or BLE admission."""
import asyncio
import copy
import base64
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
import nostr_sdk as ns
import bridge
from bitchat_noise import private_text, read_private_text
from tor_bridge import contact_token, contact_rows
from test_public_integration import BitchatPublicIntegrationTests


class TorBridgeTests(BitchatPublicIntegrationTests):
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
        await self.session._public_send_chat(self.token, 'Radio: ..', 'radio-operation')
        self.assertEqual(self.session._internet.send_private.call_args.args[0], self.peer)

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
        self.session._receive_favorite(self.peer, '[FAVORITED]:' + ns.Keys.generate().public_key().to_bech32())
        self.assertFalse(self.session._tor_source_valid(self.token))
        self.assertEqual(self.contact['npub'], self.cfg.internet_contacts[self.peer]['npub'])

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
