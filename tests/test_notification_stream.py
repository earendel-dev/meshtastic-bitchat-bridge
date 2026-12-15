"""Wire fixtures built independently of the bridge's packet encoder."""
import asyncio
import hashlib
import struct
import time
import unittest
from unittest.mock import Mock, patch

import nacl.signing
import bridge


def announce_fixture():
    """Return the current announce fixture used by test notification stream."""
    key = nacl.signing.SigningKey(bytes(range(32)))
    noise = bytes(reversed(range(32)))
    sender = hashlib.sha256(noise).digest()[:8]
    payload = b'\x01\x07fixture' + b'\x02\x20' + noise + b'\x03\x20' + bytes(key.verify_key)
    timestamp = struct.pack('>Q', int(time.time() * 1000))
    size = struct.pack('>H', len(payload))
    identity = sender + b'\xff' * 8 + payload
    unsigned = b'\x01\x01\x00' + timestamp + b'\x01' + size + identity
    canonical = unsigned + bytes([256 - len(unsigned)]) * (256 - len(unsigned))
    raw = b'\x01\x01\x05' + timestamp + b'\x03' + size + identity + key.sign(canonical).signature
    return raw, sender.hex(), bytes(key.verify_key)


class NotificationStreamTests(unittest.TestCase):
    def test_each_possible_split_of_a_signed_announce(self):
        """Regression coverage: each possible split of a signed announce."""
        raw, _, _ = announce_fixture()
        for split in range(1, len(raw)):
            stream = bridge._new_notification_stream()
            self.assertEqual(stream.feed(raw[:split]), [])
            self.assertEqual(stream.feed(raw[split:]), [raw])

    def test_multiple_frames_and_padding_in_one_notification(self):
        """Regression coverage: multiple frames and padding in one notification."""
        raw, _, _ = announce_fixture()
        stream = bridge._new_notification_stream()
        padded = raw + bytes([256 - len(raw)]) * (256 - len(raw))
        self.assertEqual(stream.feed(padded + raw), [raw, raw])

    def test_partial_frame_is_encrypted_between_notifications(self):
        """Regression coverage: partial frame is encrypted between notifications."""
        raw, _, _ = announce_fixture()
        stream = bridge._new_notification_stream()
        partial = raw[:70]
        stream.feed(partial)
        self.assertNotIn(partial, stream._pending)
        self.assertEqual(bytes.fromhex(bridge.open_text(stream._pending)), partial)

    def test_streams_do_not_mix_links(self):
        """Regression coverage: streams do not mix links."""
        raw, _, _ = announce_fixture()
        first, second = bridge._new_notification_stream(), bridge._new_notification_stream()
        self.assertEqual(first.feed(raw[:40]), [])
        self.assertEqual(second.feed(raw), [raw])
        self.assertEqual(first.feed(raw[40:]), [raw])

    def test_invalid_v2_length_clears_pending_bytes(self):
        """Regression coverage: invalid v2 length clears pending bytes."""
        stream = bridge._new_notification_stream()
        malformed = b'\x02\x01\x05' + b'\0' * 8 + b'\x02' + struct.pack('>I', 65537) + b'a' * 8
        self.assertEqual(stream.feed(malformed), [])
        self.assertFalse(stream._pending)

    def test_expired_partial_frame_does_not_consume_new_announce(self):
        """Regression coverage: expired partial frame does not consume new announce."""
        raw, _, _ = announce_fixture()
        stream = bridge._new_notification_stream()
        stream.feed(raw[:35])
        with patch('bitchat_stream.time.monotonic', return_value=stream._updated + 6):
            self.assertEqual(stream.feed(raw), [raw])

    def test_v2_route_length_is_included(self):
        """Regression coverage: v2 route length is included."""
        payload = b'content'
        raw = (b'\x02\x04\x05' + b'\0' * 8 + b'\x0b' + struct.pack('>I', len(payload))
               + b'a' * 8 + b'b' * 8 + b'\x02' + b'c' * 16 + payload + b's' * 64)
        stream = bridge._new_notification_stream()
        self.assertEqual(stream.feed(raw[:35]), [])
        self.assertEqual(stream.feed(raw[35:]), [raw])

    def test_protocol_fragments_are_encrypted_until_reassembled(self):
        """Regression coverage: protocol fragments are encrypted until reassembled."""
        raw, peer, _ = announce_fixture()
        parts = [raw[:60], raw[60:]]
        table = {}
        def fragment(index):
            """Return the current fragment used by test protocol fragments are encrypted until reassembled."""
            return b'f' * 8 + struct.pack('>HHB', index, 2, 1) + parts[index]
        self.assertIsNone(bridge._assemble_fragment(table, bytes.fromhex(peer), fragment(0), 'link'))
        stored = next(iter(table.values()))['parts'][0]
        self.assertNotIn(parts[0], stored)
        self.assertEqual(bytes.fromhex(bridge.open_text(stored)), parts[0])
        self.assertEqual(bridge._assemble_fragment(table, bytes.fromhex(peer), fragment(1), 'link'), raw)
        self.assertFalse(table)

    def test_partial_announce_authenticates_only_after_complete_signature(self):
        """Regression coverage: partial announce authenticates only after complete signature."""
        raw, peer, public = announce_fixture()
        loop = asyncio.new_event_loop()
        try:
            receiver = bridge.BitchatBLEHandler(loop, 'test', target_peer=peer)
            receiver.bind_peer(peer, signing_pub=public)
            client = Mock(address='fixture-link')
            for byte in raw[:-1]:
                receiver._notification(client, None, bytes([byte]))
            self.assertNotIn(client.address, receiver.peer_ids)
            receiver._notification(client, None, raw[-1:])
            self.assertEqual(receiver.peer_ids[client.address], peer)
        finally:
            loop.close()
