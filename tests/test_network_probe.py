"""Test real TLS through a local SOCKS tunnel with no external network access."""
import asyncio
import contextlib
from datetime import datetime, timedelta, timezone
import ipaddress
import os
from pathlib import Path
import ssl
import struct
import tempfile
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import network_probe


class HTTPSRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Create a trusted local TLS origin and a SOCKS5 forwarding fixture."""
        self.directory = tempfile.TemporaryDirectory()
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'destination.invalid')])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
                .not_valid_after(now + timedelta(days=1))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName('destination.invalid'),
                                                          x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), critical=False)
                .sign(key, hashes.SHA256()))
        certfile, keyfile = Path(self.directory.name) / 'cert.pem', Path(self.directory.name) / 'key.pem'
        certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_context.load_cert_chain(certfile, keyfile)
        self.client_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.client_context.load_verify_locations(certfile)
        self.body = b'fixture response'
        self.headers = None
        self.status = b'200 OK'
        self.requests, self.destinations = [], []
        self.tasks = set()
        self.origin = await asyncio.start_server(self._origin, '127.0.0.1', 0, ssl=server_context)
        self.origin_port = self.origin.sockets[0].getsockname()[1]
        self.proxy = await asyncio.start_server(self._socks, '127.0.0.1', 0)
        self.proxy_address = '127.0.0.1:' + str(self.proxy.sockets[0].getsockname()[1])
        self.original_context = network_probe._tls_context
        self.context_patch = patch('network_probe._tls_context', return_value=self.client_context)
        self.context_patch.start()

    async def asyncTearDown(self):
        """Drain fixture connections and remove the temporary test certificate."""
        self.context_patch.stop()
        for server in (self.origin, self.proxy):
            server.close()
            await server.wait_closed()
        if self.tasks:
            await asyncio.wait(list(self.tasks), timeout=.5)
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*list(self.tasks), return_exceptions=True)
        self.directory.cleanup()

    async def _origin(self, reader, writer):
        """Serve one bounded response or a deliberately malformed body size."""
        self.tasks.add(asyncio.current_task())
        try:
            request = await reader.readuntil(b'\r\n\r\n')
            self.requests.append(request)
            header = self.headers or b'Content-Length: ' + str(len(self.body)).encode()
            writer.write(b'HTTP/1.1 ' + self.status + b'\r\n' + header + b'\r\nConnection: close\r\n\r\n')
            if not request.startswith(b'HEAD '):
                writer.write(self.body)
            await writer.drain()
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()
            self.tasks.discard(asyncio.current_task())

    async def _socks(self, reader, writer):
        """Record a remotely resolved hostname and tunnel to the fixture origin."""
        self.tasks.add(asyncio.current_task())
        upstream = None
        copies = []
        try:
            version, count = await reader.readexactly(2)
            self.assertEqual(version, 5)
            await reader.readexactly(count)
            writer.write(b'\x05\x00')
            await writer.drain()
            self.assertEqual(await reader.readexactly(4), b'\x05\x01\x00\x03')
            size = (await reader.readexactly(1))[0]
            host = (await reader.readexactly(size)).decode()
            port = struct.unpack('!H', await reader.readexactly(2))[0]
            self.destinations.append((host, port))
            source, upstream = await asyncio.open_connection('127.0.0.1', self.origin_port)
            writer.write(b'\x05\x00\x00\x01' + b'\x00' * 6)
            await writer.drain()
            async def copy(source, destination):
                """Forward encrypted bytes without inspecting the application payload."""
                while chunk := await source.read(65536):
                    destination.write(chunk)
                    await destination.drain()
            copies = [asyncio.create_task(copy(reader, upstream)), asyncio.create_task(copy(source, writer))]
            await asyncio.wait(copies, return_when=asyncio.FIRST_COMPLETED)
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            for task in copies:
                task.cancel()
            await asyncio.gather(*copies, return_exceptions=True)
            for stream in (writer, upstream):
                if stream:
                    stream.close()
                    with contextlib.suppress(OSError):
                        await stream.wait_closed()
            self.tasks.discard(asyncio.current_task())

    async def test_tls_request_uses_remote_dns_and_ignores_environment_proxy(self):
        """An unresolvable destination works only through the selected SOCKS route."""
        with patch.dict(os.environ, {'HTTPS_PROXY': 'http://127.0.0.1:1', 'ALL_PROXY': 'http://127.0.0.1:1'}):
            result = await network_probe.request('https://destination.invalid/resource', proxy=self.proxy_address)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.body, self.body)
        self.assertEqual(self.destinations, [('destination.invalid', 443)])
        self.assertEqual(len(self.requests), 1)
        self.assertGreater(result.milliseconds, 0)

    async def test_proxy_failure_does_not_retry_a_reachable_origin_directly(self):
        """Even a locally reachable HTTPS origin stays unreachable after SOCKS failure."""
        closed = asyncio.Event()

        async def reject(reader, writer):
            """Reject SOCKS authentication before any destination can be contacted."""
            try:
                await reader.read(32)
                writer.write(b'\x05\xff')
                await writer.drain()
                if await reader.read() == b'':
                    closed.set()
            finally:
                writer.close()
                await writer.wait_closed()
        server = await asyncio.start_server(reject, '127.0.0.1', 0)
        try:
            proxy = '127.0.0.1:' + str(server.sockets[0].getsockname()[1])
            with self.assertRaises(OSError):
                await network_probe.request(f'https://127.0.0.1:{self.origin_port}/', proxy=proxy)
            await asyncio.wait_for(closed.wait(), 2)
            self.assertEqual(self.requests, [])
        finally:
            server.close()
            server.close_clients()
            await server.wait_closed()

    async def test_declared_and_streamed_size_limits_and_content_encoding(self):
        """Both framing paths must enforce the download limit before retaining data."""
        for headers in (b'Content-Length: 10000', b'Content-Type: text/plain', b'Content-Encoding: gzip'):
            self.headers = headers
            with self.subTest(headers=headers), self.assertRaises(ValueError):
                await network_probe.request('https://destination.invalid/', proxy=self.proxy_address, limit=3)

    async def test_head_check_retains_no_body(self):
        """Reachability does not retain content or exceed the chosen destination."""
        result = await network_probe.request('https://destination.invalid/', proxy=self.proxy_address, method='HEAD', limit=0)
        self.assertEqual(result.body, b'')
        self.assertTrue(self.requests[0].startswith(b'HEAD /'))

    async def test_redirect_response_is_returned_without_contacting_another_origin(self):
        """Redirect policy belongs to the caller and cannot bypass its origin allowlist."""
        self.status = b'302 Found'
        self.headers = b'Content-Length: 0\r\nLocation: https://unapproved.invalid/'
        self.body = b''
        result = await network_probe.request('https://destination.invalid/', proxy=self.proxy_address)
        self.assertEqual(result.status, 302)
        self.assertEqual(self.destinations, [('destination.invalid', 443)])
        self.assertEqual(result.headers['location'], 'https://unapproved.invalid/')

    def test_default_tls_context_does_not_create_keylog_file(self):
        """Environment key logging cannot persist TLS session secrets."""
        path = Path(self.directory.name) / 'must-not-exist.log'
        with patch.dict(os.environ, {'SSLKEYLOGFILE': str(path)}):
            context = self.original_context.__wrapped__()
        self.assertIsNone(context.keylog_filename)
        self.assertFalse(path.exists())
