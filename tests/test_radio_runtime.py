"""Exercise PhoneAPI framing boundaries and counters without physical radios."""
import concurrent.futures
import ipaddress
import socket
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.protobuf.message import DecodeError
from meshtastic.protobuf import mesh_pb2

from radio_discovery import local_endpoints
from radio_shared import _open_authenticated_client
from radio_stats import RadioStats
from radio_tcp import HeartbeatMixin, RadioTCPInterface


class HeartbeatTests(unittest.TestCase):
    def test_concurrent_heartbeats_have_unique_nonces_and_skip_mesh_ping(self):
        """Concurrent timer calls must never generate the firmware's ping nonce."""
        sender = HeartbeatMixin()
        sender._sendToRadio = Mock()
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _: sender.sendHeartbeat(), range(200)))
        values = [call.args[0].heartbeat.nonce for call in sender._sendToRadio.call_args_list]
        self.assertEqual(sorted(values), list(range(2, 202)))
        sender._heartbeat_nonce = 0xffffffff
        sender.sendHeartbeat()
        sender.sendHeartbeat()
        self.assertEqual([call.args[0].heartbeat.nonce for call in sender._sendToRadio.call_args_list[-2:]], [0xffffffff, 2])
        sender._wantExit = True
        sender.sendHeartbeat()
        self.assertEqual(sender._sendToRadio.call_count, 202)


class PhoneAPITests(unittest.TestCase):
    def setUp(self):
        """Allocate the real adapter without starting SDK configuration threads."""
        self.radio = object.__new__(RadioTCPInterface)
        self.radio._wantExit = False
        self.radio._radio_connect_timeout = 60
        self.radio.isConnected = threading.Event()
        self.radio.isConnected.set()
        self.radio._disconnected = Mock()
        self.addCleanup(self._close)

    def _close(self):
        """Release a loopback socket even if a framing assertion fails."""
        sock = getattr(self.radio, 'socket', None)
        if sock:
            sock.close()

    def test_only_valid_frames_reach_the_sdk_and_refresh_liveness(self):
        """Treat SDK decode errors as dropped frames and preserve a following valid message."""
        raw = mesh_pb2.FromRadio(my_info=mesh_pb2.MyNodeInfo(my_node_num=10)).SerializeToString()
        self.radio._last_radio_rx = 7
        with patch('meshtastic.mesh_interface.MeshInterface._handleFromRadio') as handle:
            self.radio._handleFromRadio(b'x' * 513)
            with patch('radio_tcp.mesh_pb2.FromRadio') as parser:
                parser.FromString.side_effect = DecodeError('Fixture decode rejected the frame')
                self.radio._handleFromRadio(raw)
            handle.assert_not_called()
            self.assertEqual(self.radio._last_radio_rx, 7)
            with patch('radio_tcp.time.monotonic', return_value=8):
                self.radio._handleFromRadio(raw)
            handle.assert_called_once_with(raw)
            self.assertEqual(self.radio._last_radio_rx, 8)

    def test_real_socket_read_write_and_eof_do_not_reopen_connection(self):
        """SDK transport I/O must retain one owner across a remote disconnect."""
        with socket.socket() as server:
            server.bind(('127.0.0.1', 0))
            server.listen()
            self.radio.hostname, self.radio.portNumber = server.getsockname()
            self.radio.myConnect()
            with server.accept()[0] as peer:
                self.assertEqual(self.radio.socket.gettimeout(), 5)
                self.assertEqual(self.radio.socket.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY), 1)
                peer.sendall(b'abc')
                self.assertEqual(self.radio._readBytes(3), b'abc')
                received_at = self.radio._last_radio_rx
                self.radio._writeBytes(b'def')
                self.assertEqual(peer.recv(3), b'def')
                self.assertEqual(self.radio._last_radio_rx, received_at)
            self.assertEqual(self.radio._readBytes(1), b'')
            with patch.object(self.radio, 'myConnect') as reconnect:
                self.radio._reconnect()
                self.radio._reconnect()
            reconnect.assert_not_called()
            self.radio._disconnected.assert_called_once()
            self.assertTrue(self.radio._wantExit)
            self.assertFalse(self.radio.isConnected.is_set())

    def test_read_timeouts_expire_only_after_inbound_inactivity(self):
        """A quiet five-second read is transient until the PhoneAPI deadline."""
        self.radio.metadata = Mock(firmware_version='2.8.2')
        self.radio._last_radio_rx = 100
        with patch('meshtastic.tcp_interface.TCPInterface._readBytes', side_effect=socket.timeout), \
                patch('radio_tcp.time.monotonic', return_value=189):
            self.assertIsNone(self.radio._readBytes(1))
        with patch('meshtastic.tcp_interface.TCPInterface._readBytes', side_effect=socket.timeout), \
                patch('radio_tcp.time.monotonic', return_value=190):
            with self.assertRaises(TimeoutError):
                self.radio._readBytes(1)

    def test_legacy_firmware_silence_does_not_force_a_reconnect(self):
        """Older firmware need not reply to local API heartbeats during radio silence."""
        self.radio.metadata = Mock(firmware_version='2.5.20')
        self.radio._last_radio_rx = 100
        with patch('meshtastic.tcp_interface.TCPInterface._readBytes', side_effect=socket.timeout), \
                patch('radio_tcp.time.monotonic', return_value=999999):
            self.assertIsNone(self.radio._readBytes(1))


class LocalAuthenticationTests(unittest.TestCase):
    def test_client_closes_its_handle_after_authentication_deadline(self):
        """An unavailable local authentication reply releases the client's partial handle."""
        connection = Mock()
        connection.poll.return_value = False
        with patch('multiprocessing.connection.Client', return_value=connection):
            with self.assertRaises(TimeoutError):
                _open_authenticated_client('fixture', b'a' * 32)
        connection.recv_bytes.assert_not_called()
        connection.close.assert_called_once_with()


class PacketCounterTests(unittest.TestCase):
    def test_handoff_and_ack_are_distinct_and_duplicate_callbacks_are_ignored(self):
        """An SDK return value alone must never count as remote delivery."""
        stats = RadioStats()
        broadcast = stats.begin(False)
        stats.accepted(broadcast, .01)
        target = stats.begin(True)
        stats.response(target, {'decoded': {'routing': {}}})
        stats.accepted(target, .02)
        stats.response(target, {'decoded': {'routing': {}}})
        result = stats.snapshot()
        self.assertEqual((result['attempts'], result['submitted'], result['confirmed'], result['pending']), (2, 2, 1, 0))
        self.assertEqual(result['last_send_ms'], 20)

    def test_late_ack_corrects_timeout_and_nack_counts_failure(self):
        """A late response corrects uncertainty without duplicating an attempt."""
        stats = RadioStats()
        with patch('radio_stats.time.monotonic', return_value=10):
            token = stats.begin(True)
        with patch('radio_stats.time.monotonic', return_value=311):
            self.assertEqual(stats.snapshot()['unconfirmed'], 1)
            stats.response(token, {'decoded': {'routing': {}}})
        self.assertEqual(stats.snapshot()['unconfirmed'], 0)
        token = stats.begin(True)
        stats.response(token, {'decoded': {'routing': {'errorReason': 'NO_ROUTE'}}})
        self.assertEqual(stats.snapshot()['failed'], 1)

    def test_malformed_responses_and_bursts_keep_tracking_bounded(self):
        """Untrusted callback data and missing ACKs cannot grow memory forever."""
        stats = RadioStats()
        token = stats.begin(True)
        for packet in (None, [], {}, {'decoded': None}, {'decoded': []}, {'decoded': {'routing': []}}):
            stats.response(token, packet)
        self.assertEqual(stats.snapshot()['pending'], 1)
        for _ in range(1500):
            stats.begin(True)
        self.assertLessEqual(len(stats._pending), 500)
        self.assertLessEqual(len(stats._late), 500)


class DiscoveryBoundaryTests(unittest.TestCase):
    def test_dns_hints_are_lan_only_and_do_not_override_exclusions(self):
        """A service record must not redirect discovery outside the local subnet."""
        networks = [dict(ip='192.168.42.2', network=ipaddress.ip_network('192.168.42.0/24'))]
        info = SimpleNamespace(port=4404, parsed_addresses=lambda _: [
            '192.168.42.2', '192.168.42.63', '192.168.42.61', '127.0.0.1',
            '192.168.42.255', '192.168.42.0', '224.0.0.1', '8.8.8.8', 'invalid'])
        self.assertEqual(local_endpoints(info, networks, ['192.168.42.61']), [('192.168.42.63', 4404)])
        info.port = 65536
        self.assertEqual(local_endpoints(info, networks), [])
