"""Behavior regressions for protocol handling and GUI lifecycle; no hardware I/O."""
from __future__ import annotations

import asyncio
import os
import struct
import threading
import time
import unittest
import zlib
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

import bridge
import i18n
from gui.core import events
from gui.core.search import DeviceSearch, Finder
from gui.core.session import BridgeSession, EngineConfig
from gui.pages.radio import RadioPage
from gui.pages.session_bridge import EngineSession
from gui.window import MainWindow


APP = QApplication.instance() or QApplication([])


def pump_until(predicate, timeout=3):
    """Return the current pump until used by test regressions."""
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(.005)
    APP.processEvents()
    return predicate()


class MessageHandlingTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Message Handling Tests."""
        self.language = i18n.language()
        i18n.set_language("en")
        self.loop = asyncio.new_event_loop()
        self.sender = bridge.BitchatBLEHandler(self.loop, "test-sender")
        self.receiver = bridge.BitchatBLEHandler(self.loop, "test-receiver")
        self.receiver.bind_peer(self.sender.my_id.hex(), signing_pub=self.sender.signing_pub)

    def tearDown(self):
        """Release fixtures and restore process state after the test."""
        self.loop.close()
        i18n.set_language(self.language)

    def packet(self, text="hello"):
        """Return the current packet used by Message Handling Tests."""
        return self.sender.build_packet(bridge.TYPE_MESSAGE, text.encode())

    def receive(self, raw):
        """Receive the current state for Message Handling Tests."""
        self.receiver._handle_packet(*self.receiver._parse_packet(raw), raw=raw, source_addr="test-link")

    def fragment(self, raw, sender=None):
        """Return the current fragment used by Message Handling Tests."""
        midpoint = len(raw) // 2
        for index, part in enumerate((raw[:midpoint], raw[midpoint:])):
            payload = b"12345678" + struct.pack(">HHB", index, 2, bridge.TYPE_MESSAGE) + part
            self.receiver._handle_fragment(sender or self.sender.my_id, payload, 0, source_addr="test-link")

    def v2_packet(self, payload=b"hello", packet_type=bridge.TYPE_MESSAGE, route=(), compressed=False,
                  recipient=bridge.BROADCAST_ID):
        """Return the current v2 packet used by Message Handling Tests."""
        flags = bridge.FLAG_HAS_SIGNATURE | bridge.FLAG_HAS_RECIPIENT
        if route:
            flags |= 0x08
        if compressed:
            flags |= bridge.FLAG_IS_COMPRESSED
        header = bytes((2, packet_type, 7)) + struct.pack(">QBI", int(time.time() * 1000), flags, len(payload))
        addresses = self.sender.my_id + recipient
        routing = bytes((len(route),)) + b"".join(route) if route else b""
        unsigned_header = bytearray(header)
        unsigned_header[2] = 0
        unsigned_header[11] &= ~bridge.FLAG_HAS_SIGNATURE
        signature = self.sender.signing_key.sign(
            bridge.BitchatBLEHandler._pad(bytes(unsigned_header) + addresses + routing + payload)).signature
        return header + addresses + routing + payload + signature

    def test_v2_signed_routed_message_is_verified_and_buffered(self):
        """Regression coverage: v2 signed routed message is verified and buffered."""
        self.receive(self.v2_packet(route=(b"route001", b"route002")))
        self.assertEqual(len(self.receiver.history_bitchat), 1)
        self.assertTrue(bridge.open_text(self.receiver.history_bitchat[0]["sealed"]).endswith(" hello"))

    def test_v2_tampered_message_is_rejected(self):
        """Regression coverage: v2 tampered message is rejected."""
        packet = bytearray(self.v2_packet())
        packet[-1] ^= 1
        self.receive(bytes(packet))
        self.assertEqual(len(self.receiver.history_bitchat), 0)

    def test_v2_announce_preserves_identity_verification(self):
        """Regression coverage: v2 announce preserves identity verification."""
        payload = self.sender._parse_packet(self.sender.build_announce())[-1]
        self.receive(self.v2_packet(payload, packet_type=bridge.TYPE_ANNOUNCE))
        self.assertEqual(self.receiver.peer_ids["test-link"], self.sender.my_id.hex())

    def test_v2_truncated_routing_is_rejected(self):
        """Regression coverage: v2 truncated routing is rejected."""
        packet = self.v2_packet(route=(b"route001",))
        self.assertIsNone(self.receiver._parse_packet(packet[:34]))

    def test_v2_compressed_payload_uses_four_byte_size(self):
        """Regression coverage: v2 compressed payload uses four byte size."""
        body = b"hello compressed"
        self.receive(self.v2_packet(struct.pack(">I", len(body)) + zlib.compress(body), compressed=True))
        self.assertTrue(bridge.open_text(self.receiver.history_bitchat[0]["sealed"]).endswith(" hello compressed"))

    def test_v2_compressed_fragments_reassemble_through_the_live_parser(self):
        """Preserve the sender's four-byte length throughout normal fragmented delivery."""
        message = self.v2_packet(b'fragmented v2 message')
        parts = (message[:60], message[60:])
        link = Mock(address='test-link')
        for index, part in enumerate(parts):
            body = b'testfrag' + struct.pack('>HHB', index, len(parts), bridge.TYPE_MESSAGE) + part
            wrapped = struct.pack('>I', len(body)) + zlib.compress(body)
            raw = self.v2_packet(wrapped, bridge.TYPE_FRAGMENT, compressed=True)
            self.receiver._receive_frame(link, None, raw)
        self.assertEqual(len(self.receiver.history_bitchat), 1)
        self.assertTrue(bridge.open_text(self.receiver.history_bitchat[0]['sealed']).endswith('fragmented v2 message'))

    def test_v2_compressed_noise_handshake_keeps_its_peer_and_payload(self):
        """Carry a normal Noise XX initiation within the packet type's decoding bound."""
        from bitchat_noise import NoiseSessions
        self.receiver.client_mode = True
        self.receiver.noise_callback = Mock()
        sender = NoiseSessions(self.sender.noise_private)
        first = sender.start(self.receiver.my_id.hex())
        wrapped = struct.pack('>I', len(first)) + zlib.compress(first)
        raw = self.v2_packet(wrapped, 0x10, compressed=True, recipient=self.receiver.my_id)
        self.receiver._receive_frame(Mock(address='test-link'), None, raw)
        self.receiver.noise_callback.assert_called_once_with(self.sender.my_id.hex(), 0x10, first)

    def test_unknown_packet_version_is_rejected(self):
        """Regression coverage: unknown packet version is rejected."""
        packet = bytearray(self.v2_packet())
        packet[0] = 3
        self.assertIsNone(self.receiver._parse_packet(bytes(packet)))

    def test_fragmented_outgoing_packet_survives_signed_round_trip(self):
        """Regression coverage: fragmented outgoing packet survives signed round trip."""
        from unittest.mock import AsyncMock
        import random
        alphabet = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
        packet = self.packet(''.join(random.Random(42).choices(alphabet, k=600)))
        client = Mock(mtu_size=185, address="test-link")
        with patch.object(self.sender, "_write_raw", new_callable=AsyncMock) as write:
            self.loop.run_until_complete(self.sender._write(client, packet))
        frames = [call.args[1] for call in write.await_args_list]
        self.assertGreater(len(frames), 1)
        self.assertTrue(all(len(frame) <= 182 for frame in frames))
        reconstructed = b"".join(self.sender._parse_packet(frame)[-1][13:] for frame in frames)
        self.assertEqual(reconstructed, packet)
        self.assertTrue(bridge.verify_packet_signature(reconstructed, self.sender.signing_pub))
        for frame in frames:
            self.receiver._notification(client, None, bytearray(frame))
        self.assertEqual(len(self.receiver.history_bitchat), 1)

    def test_probe_keeps_identity_and_refreshes_announce_timestamp(self):
        """Regression coverage: probe keeps identity and refreshes announce timestamp."""
        saved = bridge._PROBE_IDENTITY[:]
        bridge._PROBE_IDENTITY.clear()
        try:
            with patch.object(bridge.time, "time", return_value=1000):
                first = bridge._probe_announce_packet()
            with patch.object(bridge.time, "time", return_value=2000):
                second = bridge._probe_announce_packet()
            parsed_first = self.sender._parse_packet(first)
            parsed_second = self.sender._parse_packet(second)
            self.assertEqual(parsed_first[0], parsed_second[0])
            self.assertEqual(parsed_first[2], 1000000)
            self.assertEqual(parsed_second[2], 2000000)
            signing_key = bridge.parse_announce_fields(parsed_second[-1])[3]
            self.assertTrue(bridge.verify_packet_signature(second, signing_key))
        finally:
            bridge._PROBE_IDENTITY[:] = saved

    def test_truncated_v1_recipient_is_rejected(self):
        """Regression coverage: truncated v1 recipient is rejected."""
        packet = self.packet()
        packet = bytearray(packet)
        packet[11] |= bridge.FLAG_HAS_RECIPIENT
        self.assertIsNone(self.receiver._parse_packet(bytes(packet)))

    def test_both_directions_through_real_handlers_and_gatt_frames(self):
        """Regression coverage: both directions through real handlers and gatt frames."""
        from unittest.mock import AsyncMock
        self.receiver.configure_sync(bridge.SyncPolicy('both', 'once'))
        radio = Mock(nodes={})
        mesh = bridge.MeshtasticHandler(self.loop, {"kind": "tcp", "target": "127.0.0.1"},
                                       lora_send_interval=0)
        mesh.interface = radio
        mesh.set_ble_handler(self.receiver)
        self.receiver.set_meshtastic_handler(mesh)
        client = Mock(address="test-link", mtu_size=185)
        client.write_gatt_char = AsyncMock()
        self.receiver.connected[client.address] = client
        self.receiver._chars[client.address] = "test-characteristic"

        async def exchange():
            """Return the current exchange used by test both directions through real handlers and gatt frames."""
            self.receive(self.packet("phone to radio"))
            self.assertEqual(await self.receiver.resend_bitchat(10), 1)
            await mesh.flush_texts()
            await asyncio.sleep(.05)
            radio.sendText.assert_called_once_with(
                "@" + self.sender.my_id.hex()[:4] + ": phone to radio", channelIndex=0)
            self.assertTrue(self.receiver.history_bitchat[0]["sent_lora"])
            self.assertEqual(self.receiver.get_stats()["_sent"], 1)
            self.receiver.configure_sync(bridge.SyncPolicy('both', 'automatic'))
            mesh.on_receive({"id": 123, "fromId": "!11111111", "to": bridge.BROADCAST_NUM,
                             "channel": 0, "decoded": {"portnum": "TEXT_MESSAGE_APP", "text": "radio to phone"}},
                             interface=radio)
            await asyncio.sleep(.1)
            self.assertTrue(mesh.history_lora[-1]["delivered"])

        self.loop.run_until_complete(exchange())
        frames = [call.args[1] for call in client.write_gatt_char.await_args_list]
        self.assertGreater(len(frames), 0)
        if self.sender._parse_packet(frames[0])[1] == bridge.TYPE_FRAGMENT:
            wire = b"".join(self.sender._parse_packet(frame)[-1][13:] for frame in frames)
        else:
            wire = frames[0]
        self.assertTrue(bridge.verify_packet_signature(wire, self.receiver.signing_pub))
        self.assertIn("radio to phone", self.sender._parse_packet(wire)[-1].decode("utf-8"))

    def test_translation_accepts_text_placeholder(self):
        """Regression coverage: translation accepts text placeholder."""
        self.assertEqual(i18n.tr("{text}: {count}", text="value", count=2), "value: 2")

    def read_probe(self, packets, diagnostics=None):
        """Read probe for Message Handling Tests."""
        from unittest.mock import AsyncMock
        notes = []
        client = Mock(address="probe-link", is_connected=True)
        client.stop_notify = AsyncMock()
        async def subscribe(characteristic, callback):
            """Subscribe the current state for read probe."""
            client.callback = callback
        async def write(characteristic, body, response):
            """Persist validated profile values unless this lifecycle has blocked writes."""
            for index, packet in enumerate(packets):
                self.loop.call_later(index * .02, client.callback, characteristic, packet)
        client.start_notify = subscribe
        client.write_gatt_char = write
        with patch.object(bridge, "_bitchat_characteristics", return_value=[Mock(handle=1)]), \
             patch.object(bridge, "PROBE_WAIT", .25), \
             patch.object(bridge.random, "uniform", return_value=0):
            result = self.loop.run_until_complete(bridge._read_announce(client, notes, b"probe", diagnostics))
        client.stop_notify.assert_awaited_once()
        return result, notes

    def test_discovery_waits_past_service_traffic_for_signed_announce(self):
        """Regression coverage: discovery waits past service traffic for signed announce."""
        service = self.sender.build_packet(0x10, b"service")
        announce = self.sender.build_announce()
        result, notes = self.read_probe([service, announce])
        self.assertTrue(result)
        self.assertEqual(notes, [announce])

    def test_discovery_timeout_reports_received_service_packets(self):
        """Regression coverage: discovery timeout reports received service packets."""
        service = self.sender.build_packet(0x10, b"service")
        diagnostics = {"error": None}
        result, notes = self.read_probe([service], diagnostics)
        self.assertFalse(result)
        self.assertEqual(notes, [])
        self.assertEqual(diagnostics["notifications"], 1)
        self.assertTrue(diagnostics["error"])

    def test_discovery_reassembles_fragmented_announce(self):
        """Regression coverage: discovery reassembles fragmented announce."""
        announce = self.sender.build_announce()
        chunks = [announce[index:index + 60] for index in range(0, len(announce), 60)]
        frames = [self.sender.build_packet(bridge.TYPE_FRAGMENT,
                  b"probe123" + struct.pack(">HHB", index, len(chunks), bridge.TYPE_ANNOUNCE) + chunk)
                  for index, chunk in enumerate(chunks)]
        result, notes = self.read_probe(frames)
        self.assertTrue(result)
        self.assertEqual(notes, [announce])

    def test_discovery_ignores_invalid_signature_until_valid_announce(self):
        """Regression coverage: discovery ignores invalid signature until valid announce."""
        announce = self.sender.build_announce()
        invalid = bytearray(announce)
        invalid[-1] ^= 1
        result, notes = self.read_probe([bytes(invalid), announce])
        self.assertTrue(result)
        self.assertEqual(notes, [announce])

    def test_discovery_rejects_identity_without_noise_key(self):
        """Regression coverage: discovery rejects identity without noise key."""
        payload = b"\x01\x04test\x03\x20" + self.sender.signing_pub
        packet = self.sender.build_packet(bridge.TYPE_ANNOUNCE, payload)
        self.assertIsNone(bridge._verified_announce(packet))

    def test_fresh_probe_preserves_keys_and_overrides_cached_hint(self):
        """Regression coverage: fresh probe preserves keys and overrides cached hint."""
        identity = bridge._verified_announce(self.sender.build_announce())
        peer = identity["peer"]
        previous = bridge._ANNOUNCE_MEMORY.get(peer)
        bridge._ANNOUNCE_MEMORY[peer] = (time.time(), "old cached name")
        device = {"target": "test-link", "name": "Bitchat", "rssi": -30,
                  "service_peer": peer, "probe_peer": peer,
                  "probe_signature_ok": True, "probe_info": identity}
        try:
            with patch.object(bridge, "_identify_one", side_effect=AssertionError("unexpected repeat probe")):
                phones = bridge._identify_locked([device], b"unused", .1)
            self.assertEqual(len(phones), 1)
            self.assertEqual(phones[0]["nickname"], "test-sender")
            self.assertEqual(phones[0]["signing_pub"], self.sender.signing_pub)
            self.assertEqual(phones[0]["noise_pub"], self.sender.noise_public)
            self.assertEqual(phones[0]["fingerprint"], bridge.peer_fingerprint(self.sender.signing_pub))
        finally:
            if previous is None:
                bridge._ANNOUNCE_MEMORY.pop(peer, None)
            else:
                bridge._ANNOUNCE_MEMORY[peer] = previous

    def test_known_peer_cannot_replace_its_signing_key(self):
        """Regression coverage: known peer cannot replace its signing key."""
        impostor = bridge.BitchatBLEHandler(self.loop, "impostor")
        impostor.my_id = self.sender.my_id
        impostor.noise_public = self.sender.noise_public
        packet = impostor.build_announce()
        self.assertIsNotNone(bridge._verified_announce(packet))
        self.receive(packet)
        self.assertEqual(self.receiver.peer_keys[self.sender.my_id.hex()], self.sender.signing_pub)
        self.assertNotIn("test-link", self.receiver.peer_ids)

    def connection_client(self):
        """Return the current connection client used by Message Handling Tests."""
        from unittest.mock import AsyncMock
        client = Mock(address="test-link", is_connected=True)
        client.connect = AsyncMock()
        client.disconnect = AsyncMock()
        client.start_notify = AsyncMock()
        return client

    def test_peer_limit_preserves_existing_identity(self):
        """A full session still recognizes its pinned phone and bounds new keys."""
        newcomer = bridge.BitchatBLEHandler(self.loop, "newcomer")
        with patch.object(self.receiver, 'MAX_SESSION_PEERS', 1):
            self.receive(newcomer.build_announce())
            self.receive(self.sender.build_announce())
        self.assertEqual(set(self.receiver.peer_keys), {self.sender.my_id.hex()})
        self.assertEqual(self.receiver.peer_ids['test-link'], self.sender.my_id.hex())

    def test_cached_identity_does_not_authorize_a_new_connection(self):
        """Regression coverage: cached identity does not authorize a new connection."""
        from unittest.mock import AsyncMock
        client = self.connection_client()
        self.receiver.peer_ids[client.address] = self.sender.my_id.hex()
        self.receiver._last_seen[client.address] = time.time()
        device = Mock(address=client.address, name="phone")
        with patch.object(bridge, "BleakClient", return_value=client), \
             patch.object(bridge, "_bitchat_characteristics", return_value=[type("Char", (), {"handle": 1})()]), \
             patch.object(self.receiver, "_write_raw", new_callable=AsyncMock), \
             patch.object(self.receiver, "_wait_for_peer", new_callable=AsyncMock, return_value=None):
            self.loop.run_until_complete(self.receiver.connect(device))
        self.assertEqual(self.receiver.connected, {})
        client.disconnect.assert_awaited_once()

    def test_new_connection_accepts_a_fresh_matching_signed_announce(self):
        """Regression coverage: new connection accepts a fresh matching signed announce."""
        from unittest.mock import AsyncMock
        client = self.connection_client()
        device = Mock(address=client.address, name="phone")
        async def announce(connected, packet):
            """Return the current announce used by test new connection accepts a fresh matching signed announce."""
            self.receiver._notification(client, None, bytearray(self.sender.build_announce()))
        with patch.object(bridge, "BleakClient", return_value=client), \
             patch.object(bridge, "_bitchat_characteristics", return_value=[type("Char", (), {"handle": 1})()]), \
             patch.object(self.receiver, "_write_raw", new_callable=AsyncMock, side_effect=announce):
            self.loop.run_until_complete(self.receiver.connect(device))
        self.assertIs(self.receiver.connected[client.address], client)

    def test_address_resolution_does_not_replace_a_pinned_key(self):
        """Regression coverage: address resolution does not replace a pinned key."""
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        peer = self.sender.my_id.hex()
        device = SimpleNamespace(address="test-link", name="Bitchat")
        adv = SimpleNamespace(service_uuids=[bridge.BITCHAT_SERVICE_UUID],
                              service_data={bridge.BITCHAT_SERVICE_UUID:self.sender.my_id},
                              local_name="Bitchat")
        changed = {"peer":peer,"target":device.address,"signature_ok":True,"signing_pub":b"z"*32}
        with patch.object(bridge.BleakScanner, "discover", new_callable=AsyncMock,
                          return_value={device.address:(device,adv)}), \
             patch.object(bridge, "_identify_peers", return_value=[changed]):
            found = self.loop.run_until_complete(self.receiver._resolve_bound_address())
        self.assertIsNone(found)
        self.assertEqual(self.receiver.peer_keys[peer], self.sender.signing_pub)

    def test_signed_message_reaches_encrypted_buffer(self):
        """Regression coverage: signed message reaches encrypted buffer."""
        self.receive(self.packet())
        self.assertEqual(len(self.receiver.history_bitchat), 1)
        entry = self.receiver.history_bitchat[0]
        self.assertEqual(bridge.open_text(entry["sealed"]), "@" + self.sender.my_id.hex()[:4] + ": hello")
        self.assertEqual(entry["preview"], "")

    def test_signed_fragmented_message_reaches_buffer(self):
        """Regression coverage: signed fragmented message reaches buffer."""
        self.fragment(self.packet())
        self.assertEqual(len(self.receiver.history_bitchat), 1)

    def test_tampered_fragmented_message_is_rejected(self):
        """Regression coverage: tampered fragmented message is rejected."""
        raw = bytearray(self.packet())
        raw[-1] ^= 1
        self.fragment(bytes(raw))
        self.assertEqual(len(self.receiver.history_bitchat), 0)

    def test_known_custom_peer_without_signature_is_rejected(self):
        """Regression coverage: known custom peer without signature is rejected."""
        self.receiver.forward_mode = "custom"
        self.receiver.bitchat_sources.add(self.sender.my_id.hex())
        self.assertFalse(self.receiver._packet_allowed(self.sender.my_id, None, "test-link"))

    def test_known_reply_peer_without_signature_is_rejected(self):
        """Regression coverage: known reply peer without signature is rejected."""
        self.receiver.forward_mode = "replies"
        self.receiver.bitchat_replied.add(self.sender.my_id.hex())
        self.assertFalse(self.receiver._packet_allowed(self.sender.my_id, None, "test-link"))

    def test_foreign_peer_cannot_override_destination(self):
        """Regression coverage: foreign peer cannot override destination."""
        self.receiver._buffer_text("/dm !12345678 hello", "foreign", "f" * 16, False)
        entry = self.receiver.history_bitchat[-1]
        self.assertIsNone(entry["destination"])
        self.assertIn("/dm !12345678 hello", bridge.open_text(entry["sealed"]))

    def test_foreign_peer_cannot_override_channel(self):
        """Regression coverage: foreign peer cannot override channel."""
        self.receiver._buffer_text("/c7 hello", "foreign", "f" * 16, False)
        self.assertEqual(self.receiver.history_bitchat[-1]["channel"], 0)

    def test_refused_queue_entry_is_not_counted_as_queued(self):
        """Regression coverage: refused queue entry is not counted as queued."""
        self.receiver.history_bitchat.append({"peer": self.sender.my_id.hex()})
        self.receiver.meshtastic = Mock()
        self.receiver.meshtastic.send_history_entry.return_value = False
        self.assertEqual(self.loop.run_until_complete(self.receiver.resend_bitchat(10)), 0)

    def test_multibyte_text_fits_radio_payload_limit(self):
        """Regression coverage: multibyte text fits radio payload limit."""
        from meshtastic.protobuf import mesh_pb2
        self.receiver._buffer_text("界" * 400, "author", self.sender.my_id.hex(), True)
        text = bridge.open_text(self.receiver.history_bitchat[-1]["sealed"])
        self.assertLessEqual(len(text.encode()), mesh_pb2.Constants.DATA_PAYLOAD_LEN)
        self.assertTrue(text.endswith("…"))

    def test_unsigned_announce_cannot_replace_link_identity(self):
        """Regression coverage: unsigned announce cannot replace link identity."""
        raw = bytearray(self.sender.build_announce())
        raw[-1] ^= 1
        client = Mock(address="test-link")
        self.receiver._notification(client, None, raw)
        self.assertNotIn("test-link", self.receiver.peer_ids)

    def test_full_queue_keeps_existing_entries(self):
        """Regression coverage: full queue keeps existing entries."""
        mesh = bridge.MeshtasticHandler(self.loop, {"kind": "tcp", "target": "127.0.0.1"})
        for _ in range(bridge.MAX_QUEUE):
            self.assertTrue(mesh.enqueue_text("test"))
        first = mesh.pending_texts[0]
        self.assertFalse(mesh.enqueue_text("overflow"))
        self.assertIs(mesh.pending_texts[0], first)


class BluetoothSearchFailureTests(unittest.TestCase):
    def scanner(self):
        """Return the current scanner used by Bluetooth Search Failure Tests."""
        from unittest.mock import AsyncMock
        scanner = Mock()
        scanner.start = AsyncMock(side_effect=RuntimeError("scanner denied"))
        scanner.stop = AsyncMock()
        return scanner

    def test_strict_search_reports_scan_failure_and_cleans_up(self):
        """Regression coverage: strict search reports scan failure and cleans up."""
        scanner = self.scanner()
        with patch.object(bridge, "BleakScanner", return_value=scanner):
            with self.assertRaisesRegex(RuntimeError, "scanner denied"):
                bridge.scan_bitchat_peers(.1, raise_on_error=True)
        scanner.stop.assert_awaited_once()

    def test_console_search_preserves_empty_result_on_failure(self):
        """Regression coverage: console search preserves empty result on failure."""
        with patch.object(bridge, "BleakScanner", return_value=self.scanner()):
            self.assertEqual(bridge.scan_bitchat_peers(.1), [])

    def test_gui_emits_failure_instead_of_empty_phone_list(self):
        """Regression coverage: gui emits failure instead of empty phone list."""
        finder = DeviceSearch()
        failures, phones = [], []
        finder.failed.connect(failures.append)
        finder.phones.connect(phones.append)
        try:
            with patch.object(bridge, "BleakScanner", return_value=self.scanner()):
                finder.find_phones(.1)
                self.assertTrue(pump_until(lambda: bool(failures)))
            self.assertIn("scanner denied", failures[0])
            self.assertEqual(phones, [])
        finally:
            pump_until(lambda: not finder.busy)
            finder.shutdown()


class GuiRegressionTests(unittest.TestCase):
    def test_phone_change_requires_new_confirmation(self):
        """Regression coverage: phone change requires new confirmation."""
        page = RadioPage(None)
        try:
            page.set_phone({"peer": "a" * 16, "signing_pub": b"a" * 32})
            page._phone_confirmed = True
            page.set_phone({"peer": "b" * 16, "signing_pub": b"b" * 32})
            self.assertFalse(page._phone_confirmed)
        finally:
            page.close()

    def test_key_change_requires_new_confirmation(self):
        """Regression coverage: key change requires new confirmation."""
        page = RadioPage(None)
        try:
            page.set_phone({"peer": "a" * 16, "signing_pub": b"a" * 32})
            page._phone_confirmed = True
            page.set_phone({"peer": "a" * 16, "signing_pub": b"b" * 32})
            self.assertFalse(page._phone_confirmed)
        finally:
            page.close()

    def test_searches_are_serialized_and_refresh_is_queued(self):
        """Regression coverage: searches are serialized and refresh is queued."""
        search = DeviceSearch()
        release = threading.Event()
        finished = []
        started = threading.Event()
        def slow():
            """Return the current slow used by test searches are serialized and refresh is queued."""
            started.set()
            release.wait(2)
            return "first"
        try:
            self.assertTrue(search.run_queued(slow, finished.append))
            self.assertTrue(started.wait(1))
            self.assertFalse(search.run_queued(lambda: "unexpected", finished.append))
            self.assertTrue(search.run_queued(lambda: "second", finished.append, queued=True, tag="refresh"))
            self.assertEqual(len(search._threads), 1)
            release.set()
            self.assertTrue(pump_until(lambda: len(finished) == 2))
            self.assertEqual(finished, ["first", "second"])
        finally:
            release.set()
            pump_until(lambda: not search.busy)
            search.shutdown()

    def test_edited_direction_is_reflected_in_schedule_state(self):
        """Regression coverage: edited direction is reflected in schedule state."""
        core = BridgeSession(EngineConfig())
        core.scheduler = bridge.SyncScheduler()
        core._apply_default_repeat()
        core.ble, core.mesh = object(), object()
        session = EngineSession(core)
        self.assertEqual(session.schedule("bit2lora", 20, 300), "")
        self.assertEqual(core.schedule_state()["direction"], "bit2lora")
        self.assertEqual(core.schedule_state()["minutes"], 5)
        self.assertEqual(len(core.scheduler.jobs), 2)

    def test_stop_requested_during_initialization_is_preserved(self):
        """Stopping during private-client initialization must prevent a later radio launch."""
        from gui.core.desktop import DesktopSession
        from unittest.mock import AsyncMock
        entered, release = threading.Event(), threading.Event()
        def hardening():
            """Return the current hardening used by test stop requested during initialization is preserved."""
            entered.set()
            release.wait(2)
        core = DesktopSession(EngineConfig())
        with patch.object(bridge, "_keep_dumps_off_memory", hardening), \
             patch.object(DesktopSession, '_start_client_profile', new_callable=AsyncMock), \
             patch.object(bridge.MeshtasticHandler, "start") as radio_start:
            core.start()
            self.assertTrue(entered.wait(1))
            core.request_stop()
            release.set()
            self.assertTrue(core.shutdown(3))
            radio_start.assert_not_called()

    def test_green_status_requires_both_links(self):
        """Regression coverage: green status requires both links."""
        previous = i18n.language()
        i18n.set_language("en")
        window = MainWindow(EngineConfig(), autostart=False, finder=Finder())
        try:
            window._on_started()
            self.assertEqual(window.core_label.text(), "Connecting…")
            window.receive(events.LinkEvent("radio", True))
            self.assertEqual(window.core_label.text(), "Connecting…")
            window.receive(events.LinkEvent("phone", True))
            self.assertEqual(window.core_label.text(), "Running")
            window.receive(events.LinkEvent("phone", False))
            self.assertEqual(window.core_label.text(), "Connecting…")
        finally:
            window.close()
            i18n.set_language(previous)


if __name__ == "__main__":
    unittest.main()
