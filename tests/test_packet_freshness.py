"""Regression checks for packet freshness."""
import asyncio
import time
import unittest
from unittest.mock import Mock, patch

import bridge


class PacketFreshnessTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Packet Freshness Tests."""
        self.loop = asyncio.new_event_loop()
        self.addCleanup(self.loop.close)
        self.sender = bridge.BitchatBLEHandler(self.loop, 'synthetic sender')
        self.receiver = bridge.BitchatBLEHandler(self.loop, 'synthetic receiver')
        self.receiver.bind_peer(self.sender.my_id.hex(), signing_pub=self.sender.signing_pub)

    def packet(self, age, kind=bridge.TYPE_MESSAGE):
        """Return the current packet used by Packet Freshness Tests."""
        when = time.time() - age
        with patch.object(bridge.time, 'time', return_value=when):
            return self.sender.build_announce() if kind == bridge.TYPE_ANNOUNCE else self.sender.build_packet(kind, b'text')

    def receive(self, raw):
        """Receive the current state for Packet Freshness Tests."""
        self.receiver._handle_packet(*self.receiver._parse_packet(raw), raw=raw, source_addr='synthetic')

    def test_valid_signed_old_and_far_future_messages_are_rejected(self):
        """Regression coverage: valid signed old and far future messages are rejected."""
        for age in (86400, -86400):
            raw = self.packet(age)
            self.assertTrue(bridge.verify_packet_signature(raw, self.sender.signing_pub))
            self.receive(raw)
        self.assertFalse(self.receiver.history_bitchat)

    def test_mutable_history_flag_cannot_bypass_freshness_or_break_fresh_signature(self):
        """Regression coverage: mutable history flag cannot bypass freshness or break fresh signature."""
        old = bytearray(self.packet(86400))
        old[11] |= bridge.FLAG_IS_RSR
        self.assertTrue(bridge.verify_packet_signature(bytes(old), self.sender.signing_pub))
        self.receive(bytes(old))
        self.assertFalse(self.receiver.history_bitchat)
        fresh = bytearray(self.packet(0))
        fresh[11] |= bridge.FLAG_IS_RSR
        self.receive(bytes(fresh))
        self.assertEqual(len(self.receiver.history_bitchat), 1)

    def test_old_announce_never_rebinds_or_enters_discovery(self):
        """Regression coverage: old announce never rebinds or enters discovery."""
        raw = self.packet(86400, bridge.TYPE_ANNOUNCE)
        self.receive(raw)
        self.assertFalse(self.receiver.peer_ids)
        self.assertIsNone(bridge._verified_announce(raw))

    def test_replay_after_seen_cache_eviction_is_still_rejected(self):
        """Regression coverage: replay after seen cache eviction is still rejected."""
        raw = self.packet(0)
        self.receive(raw)
        self.receiver._seen_packets.clear()
        self.receiver.history_bitchat.clear()
        later = time.time() + bridge.PACKET_CLOCK_SKEW_SECONDS + 1
        with patch.object(bridge.time, 'time', return_value=later):
            self.receive(raw)
        self.assertFalse(self.receiver.history_bitchat)

    def test_clock_tolerance_accepts_valid_live_packets(self):
        """Regression coverage: clock tolerance accepts valid live packets."""
        for age in (-60, 60):
            self.receive(self.packet(age))
        self.assertEqual(len(self.receiver._seen_packets), 2)

    def test_public_message_admission_requires_a_broadcast_destination(self):
        """Keep addressed text out of desktop and legacy public forwarding."""
        for client_mode in (False, True):
            with self.subTest(client_mode=client_mode):
                self.receiver.client_mode = client_mode
                self.receiver.public_message_callback = Mock()
                self.receiver.chat_callback = Mock()
                self.receiver.history_bitchat.clear()
                self.receiver._seen_packets.clear()
                for recipient in (self.receiver.my_id, b'\x01' * 8):
                    self.receive(self.sender.build_packet(bridge.TYPE_MESSAGE, b'addressed text', recipient))
                self.assertFalse(self.receiver.history_bitchat)
                self.assertFalse(self.receiver._seen_packets)
                self.receiver.public_message_callback.assert_not_called()
                self.receiver.chat_callback.assert_not_called()
                for recipient, payload in ((None, b'legacy public'), (bridge.BROADCAST_ID, b'public group')):
                    self.receive(self.sender.build_packet(bridge.TYPE_MESSAGE, payload, recipient))
                if client_mode:
                    self.assertEqual(self.receiver.public_message_callback.call_count, 2)
                    self.assertEqual(self.receiver.chat_callback.call_count, 2)
                else:
                    self.assertEqual(len(self.receiver.history_bitchat), 2)
