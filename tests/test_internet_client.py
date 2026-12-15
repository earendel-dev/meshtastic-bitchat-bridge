"""Real SDK, a loopback relay and SOCKS server; never contact public relays."""
import asyncio
import base64
import json
import time
import unittest
from unittest.mock import patch

import nostr_sdk as ns
from websockets.asyncio.server import serve
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
import nacl.bindings

from client_identity import ClientIdentity
from internet_client import InternetClient
from internet_settings import InternetSettings, normalize_relay, parse_proxy
from location_channels import build_message, center, keys_for
import nostr_envelope


class InternetPolicyTests(unittest.TestCase):
    def test_proxy_and_relay_validation(self):
        """Regression coverage: proxy and relay validation."""
        self.assertEqual(normalize_relay('https://EXAMPLE.ORG:443/'), 'wss://example.org')
        self.assertEqual(parse_proxy('127.0.0.1:9150'), '127.0.0.1:9150')
        for value in ('wss://u:p@example.org', 'wss://example.org/#secret', 'ws://example.org', 'ftp://example.org'):
            with self.assertRaises(ValueError):
                normalize_relay(value)
        with self.assertRaises(ValueError):
            parse_proxy('external.example:9150')
        with self.assertRaises(ValueError):
            InternetSettings.from_config({'custom_relays': ['abc.onion']})
        self.assertEqual(normalize_relay('abc.onion', True), 'wss://abc.onion')
        with self.assertRaises(ValueError):
            InternetSettings.from_config({'custom_relays': ['r' + str(n) + '.example' for n in range(9)]})

    def test_geo_scope_has_separate_keys_and_real_signed_pow(self):
        """Regression coverage: geo scope has separate keys and real signed pow."""
        identity = ClientIdentity.generate()
        self.assertNotEqual(keys_for(identity).public_key().to_hex(), keys_for(identity, '9q8yy').public_key().to_hex())
        self.assertNotEqual(keys_for(identity, '9q8yy').public_key().to_hex(), keys_for(identity, '9q8yz').public_key().to_hex())
        event = build_message(identity, '9q8yy', 'test', '<script>literal text</script>')
        self.assertTrue(event.verify())
        self.assertTrue(event.id().to_hex().startswith('00'))
        self.assertEqual(event.kind().as_u16(), 20000)
        latitude, longitude = center('9q8yy')
        self.assertAlmostEqual(latitude, 37.77, delta=.05)
        self.assertAlmostEqual(longitude, -122.42, delta=.05)

    def test_private_envelope_authenticates_sender_and_wrong_recipient_fails(self):
        """Regression coverage: private envelope authenticates sender and wrong recipient fails."""
        alice, bob, stranger = ns.Keys.generate(), ns.Keys.generate(), ns.Keys.generate()
        event = nostr_envelope.wrap('secret', alice, bob.public_key())
        sender, content, _ = nostr_envelope.unwrap(event, bob)
        self.assertEqual((sender, content), (alice.public_key().to_hex(), 'secret'))
        with self.assertRaises(ValueError):
            nostr_envelope.unwrap(event, stranger)
        altered = json.loads(event.as_json())
        altered['content'] += 'A'
        with self.assertRaises(Exception):
            nostr_envelope.unwrap(ns.Event.from_json(json.dumps(altered)), bob)

    def test_decrypts_both_shared_point_parities_from_independent_known_ecdh_point(self):
        # secret A=1, B=2 -> shared point is 2*G. Its full compressed point
        # comes independently from OpenSSL's public-key derivation.
        """Regression coverage: decrypts both shared point parities from independent known ecdh point."""
        alice = ns.Keys.parse('0' * 63 + '1')
        bob = ns.Keys.parse('0' * 63 + '2')
        point = ec.derive_private_key(2, ec.SECP256K1()).public_key().public_bytes(Encoding.X962, PublicFormat.CompressedPoint)
        for parity in (2, 3):
            key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b'', info=b'nip44-v2').derive(bytes([parity]) + point[1:])
            nonce = bytes(range(24))
            encrypted = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(b'reference', b'', nonce, key)
            value = 'v2:' + base64.urlsafe_b64encode(nonce + encrypted).decode().rstrip('=')
            self.assertEqual(nostr_envelope.decrypt(value, bob.secret_key(), alice.public_key()), 'reference')


class LoopbackRelayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Loopback Relay Tests."""
        self.messages = []
        self.clients = []
        self.subscribed = asyncio.Event()
        self.published = []
        self.subscriptions = {}
        async def relay(connection):
            """Return the current relay used by async Set Up."""
            self.clients.append(connection)
            try:
                async for raw in connection:
                    message = json.loads(raw)
                    if message[0] == 'REQ':
                        self.subscriptions[connection, message[1]] = message[2:]
                        self.subscribed.set()
                        await connection.send(json.dumps(['EOSE', message[1]]))
                    elif message[0] == 'EVENT':
                        self.published.append(message[1])
                        await connection.send(json.dumps(['OK', message[1]['id'], True, '']))
                        for (target, subscription), filters in list(self.subscriptions.items()):
                            event = message[1]
                            def matches(filter_):
                                """Return the current matches used by relay."""
                                if event['kind'] not in filter_.get('kinds', [event['kind']]):
                                    return False
                                return all(any(row == [key[1:], value] for row in event['tags'] for value in values)
                                           for key, values in filter_.items() if key.startswith('#'))
                            if any(matches(filter_) for filter_ in filters):
                                await target.send(json.dumps(['EVENT', subscription, event]))
            except Exception:
                pass
        self.server = await serve(relay, '127.0.0.1', 0)
        self.url = 'ws://127.0.0.1:' + str(self.server.sockets[0].getsockname()[1])
        self.builtins = patch('internet_client.BUILTIN_RELAYS', (self.url,))
        self.nearest = patch('internet_client.nearest_relays', return_value=[self.url])
        self.builtins.start()
        self.nearest.start()
        self.client = InternetClient(ClientIdentity.generate(), 'test', lambda kind, values: self.messages.append((kind, values)))

    async def asyncTearDown(self):
        """Release fixtures and restore process state after the test."""
        await self.client.close()
        self.server.close()
        await self.server.wait_closed()
        self.builtins.stop()
        self.nearest.stop()

    async def test_real_sdk_join_publish_receive_leave_and_disable(self):
        """Regression coverage: real sdk join publish receive leave and disable."""
        await self.client.configure({'enabled': True})
        await asyncio.wait_for(self.subscribed.wait(), 5)
        await self.client.join('9q8yy')
        await asyncio.wait_for(self.client.send('local integration check'), 10)
        self.assertEqual(len(self.published), 1)
        self.assertEqual(self.published[0]['kind'], 20000)
        self.assertTrue(any(kind == 'message' and row['text'] == 'local integration check' for kind, row in self.messages))
        # Publication and its relay echo share an ID and must count once.
        self.assertEqual(self.client._geo['sent'], 1)
        self.assertEqual(self.client._geo['received'], 0)
        stats = [row for kind, row in self.messages if kind == 'stats']
        self.assertFalse(any('text' in row or 'author' in row for row in stats))
        await self.client.leave()
        self.assertIsNone(self.client.cell)
        await self.client.configure({'enabled': False})
        self.assertIsNone(self.client.client)

    async def test_stale_location_draft_cannot_publish_to_a_new_cell(self):
        """Keep a queued UI draft on its original audience across a cell switch."""
        await self.client.configure({'enabled': True})
        await asyncio.wait_for(self.subscribed.wait(), 5)
        await self.client.join('9q8yy')
        async with self.client._lock:
            change = asyncio.create_task(self.client.join('9q8yz'))
            await asyncio.sleep(0)
            send = asyncio.create_task(self.client.send('Old cell draft', expected_cell='9q8yy'))
            await asyncio.sleep(0)
        await change
        with self.assertRaisesRegex(ValueError, 'location channel changed'):
            await send
        self.assertEqual(self.published, [])
        await self.client.send('New cell draft', expected_cell='9q8yz')
        self.assertEqual([row['content'] for row in self.published], ['New cell draft'])
        self.assertIn(['g', '9q8yz'], self.published[0]['tags'])


    async def test_switch_and_leave_ignore_geo_relays_missing_from_the_client(self):
        """Changing cells succeeds when a previously requested relay never registered."""
        from unittest.mock import AsyncMock
        from types import SimpleNamespace
        client = self.client
        client.settings = InternetSettings.from_config({'enabled': True})
        client.cell = '9q8yy'
        present = 'wss://old.example'
        absent = 'wss://missing.example'
        next_url = 'wss://next.example'
        client.client = SimpleNamespace(subscribe=AsyncMock(),
                                        relays=AsyncMock(return_value={ns.RelayUrl.parse(present): None}),
                                        remove_relay=AsyncMock(), add_relay=AsyncMock(),
                                        unsubscribe=AsyncMock(), shutdown=AsyncMock())
        with patch('internet_client.nearest_relays', side_effect=lambda cell:
                   [present, absent] if cell == '9q8yy' else [next_url]):
            await client.join('dr5ru')
            self.assertEqual(client.cell, 'dr5ru')
            self.assertEqual([str(call.args[0]) for call in client.client.remove_relay.await_args_list],
                             [str(ns.RelayUrl.parse(present))])
            await client.leave()
            self.assertIsNone(client.cell)
            client.client.remove_relay.assert_awaited_once()

    async def test_geo_counters_deduplicate_remote_events_and_ignore_other_cells(self):
        """Only valid current-cell events contribute to received session statistics."""
        self.client.cell = '9q8yy'
        remote = ClientIdentity.generate()
        event = build_message(remote, '9q8yy', 'remote', 'fixture text')
        self.client._message(event)
        self.client._message(event)
        self.client._message(build_message(remote, '9q8yz', 'remote', 'other cell'))
        self.assertEqual(self.client._geo['received'], 1)
        self.assertEqual(self.client._geo['sent'], 0)
        self.assertIsNotNone(self.client._geo['last_activity'])

    async def test_geo_send_failure_is_counted_without_retaining_exception_or_text(self):
        """Failure statistics remain bounded and independent of private relay content."""
        from unittest.mock import AsyncMock, Mock
        self.client.cell = '9q8yy'
        self.client.client = Mock(send_event=AsyncMock(side_effect=OSError('sensitive fixture error')), shutdown=AsyncMock())
        with self.assertRaises(OSError):
            await self.client.send('sensitive fixture text')
        self.assertEqual(self.client._geo['failed'], 1)
        self.assertEqual(self.client._geo['last_error'], 'send_failed')
        self.assertNotIn('sensitive', json.dumps(self.client._geo))

    async def test_private_envelopes_deliver_and_ack_through_real_local_relay(self):
        """Regression coverage: private envelopes deliver and ack through real local relay."""
        import bridge
        from bitchat_noise import private_text, read_private_text
        bob_identity = ClientIdentity.generate()
        alice_peer, bob_peer = self.client.identity.peer, bob_identity.peer
        self.client.contacts[bob_peer] = {'npub': keys_for(bob_identity).public_key().to_bech32()}
        alice_ble = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'alice', identity=self.client.identity)
        bob_ble = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'bob', identity=bob_identity)
        received, receipt = asyncio.Event(), asyncio.Event()
        bob = None
        async def receive_bob(peer, payload, *, sent_at):
            """Receive bob for test private envelopes deliver and ack through real local relay."""
            self.assertEqual(peer, alice_peer)
            self.assertEqual(read_private_text(payload), ('message-1', 'private local check'))
            self.assertAlmostEqual(sent_at, time.time(), delta=5)
            received.set()
            return bob_ble.build_private_packet(0x11, b'\x03message-1', alice_peer)
        async def receive_alice(peer, payload, *, sent_at):
            """Receive alice for test private envelopes deliver and ack through real local relay."""
            self.assertEqual((peer, payload), (bob_peer, b'\x03message-1'))
            receipt.set()
        self.client.private_receive = receive_alice
        bob = InternetClient(bob_identity, 'bob', lambda *_: None, receive_bob,
                             {alice_peer: {'npub': self.client.keys.public_key().to_bech32()}})
        try:
            await self.client.configure({'enabled': True})
            await bob.configure({'enabled': True})
            deadline = time.monotonic() + 5
            while len(self.subscriptions) < 2 and time.monotonic() < deadline:
                await asyncio.sleep(.02)
            _, payload = private_text('private local check', 'message-1')
            await self.client.send_private(bob_peer, alice_ble.build_private_packet(0x11, payload, bob_peer))
            await asyncio.wait_for(received.wait(), 5)
            await asyncio.wait_for(receipt.wait(), 5)
            self.assertEqual({event['kind'] for event in self.published}, {1059})
            self.assertNotIn('private local check', json.dumps(self.published))
        finally:
            await bob.close()

    async def test_slow_private_receipt_leaves_geochat_notifications_live(self):
        from unittest.mock import patch

        entered, release = asyncio.Event(), asyncio.Event()

        async def held_private(_event):
            entered.set()
            await release.wait()

        with patch.object(self.client, '_private_message', side_effect=held_private):
            await self.client.configure({'enabled': True})
            await self.client.join('9q8yy')
            async with asyncio.timeout(5):
                while len(self.subscriptions) < 2:
                    await asyncio.sleep(.01)
                links = {subscription: socket for socket, subscription in self.subscriptions}
                delivery = nostr_envelope.wrap('private fixture', ns.Keys.generate(), self.client.keys.public_key())
                await links['private-inbox'].send(json.dumps(['EVENT', 'private-inbox', json.loads(delivery.as_json())]))
                await entered.wait()
                public = build_message(ClientIdentity.generate(), '9q8yy', 'fixture', 'unrelated public text')
                await links['geo-channel'].send(json.dumps(['EVENT', 'geo-channel', json.loads(public.as_json())]))
                while not any(kind == 'message' and row['text'] == 'unrelated public text'
                              for kind, row in self.messages):
                    await asyncio.sleep(.01)
                release.set()

    async def test_slow_receipt_keeps_other_private_messages_ordered_and_closes_with_client(self):
        """Keep signed inbound delivery ordered while acknowledgements wait on the relay."""
        import bridge
        from bitchat_noise import private_text, read_private_text

        started, second_receipt, cancelled = asyncio.Event(), asyncio.Event(), asyncio.Event()
        left, right = ClientIdentity.generate(), ClientIdentity.generate()
        local = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'local', identity=self.client.identity)
        received = []

        async def receive(peer, payload, *, sent_at):
            message_id, _ = read_private_text(payload)
            received.append((peer, message_id))
            return local.build_private_packet(0x11, b'\x03' + message_id.encode(), peer)

        async def send_receipt(peer, packet, *, guard):
            self.assertTrue(guard())
            if peer == left.peer:
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()
            else:
                second_receipt.set()

        def notification(identity, message_id):
            keys = keys_for(identity)
            self.client.contacts[identity.peer] = {'npub': keys.public_key().to_bech32()}
            remote = bridge.BitchatBLEHandler(asyncio.get_running_loop(), 'remote', identity=identity)
            packet = remote.build_private_packet(0x11, private_text('.', message_id)[1], local.my_id.hex())
            content = 'bitchat1:' + base64.urlsafe_b64encode(packet).decode().rstrip('=')
            return json.loads(nostr_envelope.wrap(content, keys, self.client.keys.public_key()).as_json())

        self.client.private_receive = receive
        with patch.object(self.client, 'send_private', side_effect=send_receipt):
            await self.client.configure({'enabled': True})
            async with asyncio.timeout(5):
                await self.subscribed.wait()
                link = next(socket for socket, name in self.subscriptions if name == 'private-inbox')
                await link.send(json.dumps(['EVENT', 'private-inbox', notification(left, 'first')]))
                await started.wait()
                await link.send(json.dumps(['EVENT', 'private-inbox', notification(right, 'second')]))
                await second_receipt.wait()
                self.assertEqual(received, [(left.peer, 'first'), (right.peer, 'second')])
                await self.client.close()
                self.assertTrue(cancelled.is_set())
                self.assertFalse(self.client._receipt_tasks)

    async def test_queued_receipt_rechecks_contact_key_and_profile_before_submission(self):
        """A contact change or profile revocation stops an already queued receipt."""
        from unittest.mock import AsyncMock, Mock

        sender = ns.Keys.generate().public_key()
        peer = '1122334455667788'
        transport = Mock(send_event=AsyncMock(), shutdown=AsyncMock())
        self.client.client = transport
        self.client.settings = InternetSettings(enabled=True)
        for revoke in ('contact', 'profile'):
            with self.subTest(revoke=revoke):
                allowed = True
                self.client._private_receipt_allowed = lambda: allowed
                self.client.contacts[peer] = {'npub': sender.to_bech32()}
                self.client._queue_private_receipt(peer, sender.to_hex(), b'fixture', transport)
                receipt, = self.client._receipt_tasks
                if revoke == 'contact':
                    self.client.contacts[peer] = {'npub': ns.Keys.generate().public_key().to_bech32()}
                else:
                    allowed = False
                await receipt
                transport.send_event.assert_not_awaited()

    async def test_private_identity_and_events_stay_off_geo_only_relay(self):
        """Check the actual websocket traffic after location join and reconnect."""
        remote = ClientIdentity.generate()
        self.client.contacts[remote.peer] = {'npub': keys_for(remote).public_key().to_bech32()}
        geo_messages = []
        geo_subscribed = asyncio.Event()
        geo_published = asyncio.Event()

        async def geo_relay(connection):
            """Record the wire requests received by an automatically discovered relay."""
            async for raw in connection:
                message = json.loads(raw)
                geo_messages.append(message)
                if message[0] == 'REQ':
                    if message[1] == 'geo-channel':
                        geo_subscribed.set()
                    await connection.send(json.dumps(['EOSE', message[1]]))
                elif message[0] == 'EVENT':
                    await connection.send(json.dumps(['OK', message[1]['id'], True, '']))
                    if message[1]['kind'] == 20000:
                        geo_published.set()

        async with serve(geo_relay, '127.0.0.1', 0) as geo_server:
            geo_url = 'ws://127.0.0.1:' + str(geo_server.sockets[0].getsockname()[1])
            with patch('internet_client.nearest_relays', return_value=[geo_url]):
                await self.client.configure({'enabled': True})
                await self.client.join('9q8yy')
                await asyncio.wait_for(geo_subscribed.wait(), 5)
                geo_subscribed.clear()
                await self.client.configure({'enabled': True})
                await asyncio.wait_for(geo_subscribed.wait(), 5)
                await self.client.send_private(remote.peer, b'local private test envelope')
                await self.client.send('local location test')
                await asyncio.wait_for(geo_published.wait(), 5)
                self.assertTrue(any(message[0] == 'REQ' for message in geo_messages))
                self.assertTrue(any(event['kind'] == 1059 for event in self.published))
                self.assertFalse(any(message[0] == 'REQ' and message[1] == 'private-inbox'
                                     or message[0] == 'EVENT' and message[1]['kind'] == 1059
                                     for message in geo_messages))
                await self.client.close()

    async def test_private_submission_rechecks_route_client_and_recipient_after_encryption(self):
        """A policy or key change during encryption cannot send through a replacement client."""
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock
        recipient = ns.Keys.generate().public_key().to_bech32()
        peer = '1122334455667788'
        for mutation in ('permission', 'client', 'key'):
            with self.subTest(mutation=mutation):
                transport = Mock(send_event=AsyncMock())
                self.client.client = transport
                self.client.settings = InternetSettings(enabled=True)
                self.client.contacts[peer] = dict(npub=recipient)
                permission = [True]
                async def encrypt_and_change(function, *args):
                    event = function(*args)
                    if mutation == 'permission':
                        permission[0] = False
                    elif mutation == 'client':
                        self.client.client = Mock(send_event=AsyncMock())
                    else:
                        self.client.contacts[peer]['npub'] = ns.Keys.generate().public_key().to_bech32()
                    return event
                with patch('internet_client.asyncio.to_thread', side_effect=encrypt_and_change):
                    with self.assertRaises(ConnectionError):
                        await self.client.send_private(peer, b'fixture', guard=lambda: permission[0])
                transport.send_event.assert_not_awaited()
                self.client.client.send_event.assert_not_awaited()
                self.client.client = None

    async def test_private_send_is_revoked_while_old_relay_is_still_closing(self):
        """The previous settings cannot authorize a handoff during SDK shutdown."""
        from unittest.mock import AsyncMock, Mock
        stopping, finish = asyncio.Event(), asyncio.Event()

        async def shutdown():
            stopping.set()
            await finish.wait()

        transport = Mock(shutdown=shutdown, send_event=AsyncMock())
        self.client.client = transport
        self.client.settings = InternetSettings(enabled=True)
        peer = '1122334455667788'
        self.client.contacts[peer] = {'npub': ns.Keys.generate().public_key().to_bech32()}
        self.assertTrue(self.client.can_send_private(peer))
        closing = asyncio.create_task(self.client.configure({'enabled': False}))
        try:
            await asyncio.wait_for(stopping.wait(), 5)
            self.assertFalse(self.client.can_send_private(peer))
            with self.assertRaises(ValueError):
                await self.client.send_private(peer, b'fixture')
            transport.send_event.assert_not_awaited()
        finally:
            finish.set()
            await closing

    async def test_saved_nostr_key_must_identify_one_contact(self):
        """Preserve saved contacts while requiring an unambiguous per-peer Internet route."""
        from unittest.mock import AsyncMock, Mock

        key = ns.Keys.generate().public_key()
        first, second = '1122334455667788', '8877665544332211'
        self.client.client = Mock(send_event=AsyncMock(), shutdown=AsyncMock())
        self.client.settings = InternetSettings(enabled=True)
        self.client.contacts[first] = {'npub': key.to_bech32()}
        self.client.contacts[second] = {'npub': key.to_hex()}

        for peer in (first, second):
            self.assertFalse(self.client.can_send_private(peer))
            with self.assertRaises(ValueError):
                await self.client.send_private(peer, b'fixture')
        self.client.client.send_event.assert_not_awaited()
        self.assertEqual(len(self.client.contacts), 2)
        del self.client.contacts[second]
        self.assertTrue(self.client.can_send_private(first))

    async def test_tor_uses_socks_remote_hostname_and_does_not_fall_back(self):
        """Regression coverage: tor uses socks remote hostname and does not fall back."""
        greeted, hostnames = asyncio.Event(), []
        async def proxy(reader, writer):
            """Return the current proxy used by test tor uses socks remote hostname and does not fall back."""
            try:
                header = await reader.readexactly(2)
                await reader.readexactly(header[1])
                writer.write(b'\x05\x00')
                await writer.drain()
                command = await reader.readexactly(4)
                if command == b'\x05\x01\x00\x03':
                    length = (await reader.readexactly(1))[0]
                    hostnames.append((await reader.readexactly(length)).decode())
                    await reader.readexactly(2)
                    greeted.set()
                writer.write(b'\x05\x05\x00\x01' + b'\x00' * 6)
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()
        server = await asyncio.start_server(proxy, '127.0.0.1', 0)
        address = '127.0.0.1:' + str(server.sockets[0].getsockname()[1])
        try:
            with patch('internet_client.BUILTIN_RELAYS', ('wss://no-dns-resolution.invalid',)):
                await self.client.configure({'enabled': True, 'tor': True, 'proxy': address})
                await asyncio.wait_for(greeted.wait(), 8)
                self.assertEqual(hostnames, ['no-dns-resolution.invalid'])
                self.assertFalse(self.clients)
        finally:
            await self.client.close()
            server.close()
            await server.wait_closed()
