"""Verify Tor lifecycle and option boundaries without contacting public relays."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import tempfile
import subprocess
import psutil
import unittest
from unittest.mock import AsyncMock, Mock, patch

from client_identity import ClientIdentity
from internet_client import InternetClient
from tor_client import TorClient, configuration, resource_root, verify_bundled_assets
import tor_runtime
from tor_settings import TorOptions
from tor_updates import REQUIRED, TorUpdater


class TorPreferenceTests(unittest.TestCase):
    def test_defaults_and_config_injection_are_rejected(self):
        """Smart mode and signed updates default on; bridge input stays one line."""
        defaults = TorOptions.from_config({})
        self.assertEqual(defaults.transport, 'auto')
        self.assertTrue(defaults.auto_update)
        for value in ({'transport': 'shell'}, {'exit_country': 'us\nSocksPort 0'},
                      {'bridges': ['obfs4 x\nLog debug file leak']}, {'transport': 'webtunnel'},
                      {'transport': 'direct', 'bridges': ['obfs4 1.2.3.4:1 fingerprint']}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                TorOptions.from_config(value)

    def test_native_config_keeps_network_disabled_until_owned(self):
        """Control ownership must precede network access and SOCKS readiness."""
        text = configuration(TorOptions(exit_country='de'), 'direct', Path(tempfile.gettempdir()) / 'tor')
        self.assertIn('DisableNetwork 1\n', text)
        self.assertIn('SocksPort auto\n', text)
        self.assertIn('ExitNodes {de}\nStrictNodes 1\n', text)
        self.assertNotIn('SocksPortWriteToFile', text)

    @unittest.skipUnless(os.name == 'nt' and (resource_root() / 'tor/tor.exe').exists(), 'Native Windows bundle not available')
    def test_actual_tor_accepts_each_generated_transport_configuration(self):
        """Ask the shipped daemon to parse every supported transport configuration."""
        with tempfile.TemporaryDirectory() as directory:
            for mode in ('direct', 'obfs4', 'snowflake', 'webtunnel'):
                bridges = ('webtunnel 192.0.2.1:443 ' + 'A' * 40 + ' url=https://example.invalid/bridge',) if mode == 'webtunnel' else ()
                text = configuration(TorOptions(transport=mode, bridges=bridges), mode, Path(directory))
                result = subprocess.run([str(resource_root() / 'tor/tor.exe'), '--verify-config', '-f', '-'],
                                        input=text, text=True, capture_output=True, timeout=15, creationflags=0x08000000)
                with self.subTest(mode=mode):
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class TorLifecycleTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(os.name == 'nt' and (resource_root() / 'tor/tor.exe').exists(), 'Native Windows bundle not available')
    async def test_real_transport_child_launches_in_private_cwd_and_stops_with_job(self):
        """A loopback-only bridge exercises actual PT launch, including paths with spaces."""
        with tempfile.TemporaryDirectory(prefix='MeshBridge transport fixture ') as directory:
            defaults = json.loads((resource_root() / 'tor/pluggable_transports/pt_config.json').read_text())
            parts = defaults['bridges']['obfs4'][0].split()
            # The sole bridge is deliberately unreachable loopback; automated
            # tests must never contact the bundled public bridge endpoints.
            parts[1] = '127.0.0.1:1'
            manager = TorClient(Path(directory) / 'profile.config', Mock())
            children = []
            try:
                await manager.start(dict(transport='obfs4', bridges=[' '.join(parts)]), network=False)
                await manager.control('SETCONF DisableNetwork=0')
                deadline = asyncio.get_running_loop().time() + 8
                while asyncio.get_running_loop().time() < deadline:
                    children = [child for child in psutil.Process(manager.process.pid).children(recursive=True)
                                if child.name().casefold() == 'lyrebird.exe']
                    if children:
                        break
                    await asyncio.sleep(.1)
                self.assertTrue(children, 'Tor parsed the transport but did not launch lyrebird')
                self.assertTrue((manager.directory / 'lyrebird.exe').is_file())
            finally:
                await manager.stop()
            for child in children:
                with self.subTest(child='owned transport'):
                    await asyncio.to_thread(child.wait, timeout=5)
                    self.assertFalse(child.is_running())
            self.assertEqual(list(Path(directory).iterdir()), [])

    async def test_job_is_closed_even_when_process_wait_fails(self):
        """A parent wait failure must never leave transport children unowned."""
        manager = TorClient('unused.config', Mock())
        manager.process = Mock(returncode=None, wait=AsyncMock(side_effect=OSError('fixture process wait')))
        job = manager.job = Mock()
        with patch('tor_runtime.erase', return_value=[]):
            with self.assertRaises(OSError):
                await manager.stop()
        job.close.assert_called_once()
        self.assertIsNone(manager.job)
        self.assertIsNone(manager.process)

    async def test_cancelled_start_can_be_started_again(self):
        """Cancelling bootstrap must release the launch guard as well as process state."""
        manager = TorClient('unused.config', Mock())
        entered = asyncio.Event()
        async def stall(*args):
            """Hold startup at an interruptible boundary without opening a process."""
            entered.set()
            await asyncio.Event().wait()
        with patch.object(manager, '_spawn_with_fallback', side_effect=stall), \
                patch.object(manager, '_stop_process', new=AsyncMock()) as stop:
            task = asyncio.create_task(manager.start({'transport': 'direct'}))
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertFalse(manager._starting)
            self.assertEqual(manager.snapshot()['status'], 'stopped')
            stop.assert_awaited_once()
            with patch.object(manager, '_spawn_with_fallback', new=AsyncMock()):
                await manager.start({'transport': 'direct'}, network=False)
            self.assertEqual(manager.snapshot()['status'], 'paused')

    async def test_memory_session_refuses_start_before_any_process_or_files(self):
        """Strict memory-only mode cannot silently create Tor work files."""
        manager = TorClient(None, Mock())
        with patch('tor_runtime.create') as create, patch('asyncio.create_subprocess_exec') as spawn:
            with self.assertRaises(ValueError):
                await manager.start({})
            create.assert_not_called()
            spawn.assert_not_called()

    async def test_corrupt_bundled_files_refuse_primary_and_fallback_launches(self):
        """Neither ordinary startup nor fallback runs a mismatched bundled executable."""
        with tempfile.TemporaryDirectory() as directory:
            scope = Path(directory)
            bundled = scope / 'bundled'
            updated = scope / 'updated'
            hashes = {}
            for name in REQUIRED:
                path = bundled / name
                path.parent.mkdir(parents=True, exist_ok=True)
                content = name.encode('ascii')
                path.write_bytes(content)
                hashes[name] = hashlib.sha256(content).hexdigest()
            with patch('tor_client.resource_root', return_value=bundled), \
                    patch('tor_client.bundled_manifest', return_value={'files': hashes}), \
                    patch('tor_runtime.create') as create, patch('asyncio.create_subprocess_exec') as spawn:
                verify_bundled_assets(bundled)
                (bundled / 'tor/tor.exe').write_bytes(b'fixture with invalid digest')
                manager = TorClient(scope / 'profile.config', Mock())
                with self.assertRaisesRegex(OSError, 'could not establish'):
                    await manager.start({'transport': 'direct'}, network=False)

                async def start_updated_then_fallback(options, mode, generation):
                    """Represent an unavailable signed update without starting a process."""
                    if manager._assets_root == updated:
                        raise OSError('fixture unavailable update')
                    await original_spawn(options, mode, generation)

                manager._assets_root = updated
                original_spawn = manager._spawn
                with patch.object(manager, '_spawn', side_effect=start_updated_then_fallback):
                    with self.assertRaisesRegex(OSError, 'could not establish'):
                        await manager.start({'transport': 'direct'}, network=False)
                self.assertTrue(manager.snapshot()['fallback'])
                create.assert_not_called()
                spawn.assert_not_called()

    async def test_old_socks_result_cannot_publish_or_stop_restarted_tor(self):
        """A delayed control result belongs only to the Tor process which requested it."""
        for failed in (False, True):
            with self.subTest(failed=failed):
                manager = TorClient('unused.config', Mock())
                entered, resume = asyncio.Event(), asyncio.Event()

                async def spawn(_options, mode, _generation):
                    manager.process = Mock(returncode=None)
                    manager._publish(transport=mode, progress=100)
                    manager._ready.set()

                async def read_proxy():
                    entered.set()
                    await resume.wait()
                    if failed:
                        raise OSError('Old control socket closed')
                    return '127.0.0.1:12345'

                async def cleanup():
                    manager.process = None

                with (patch.object(manager, '_spawn_with_fallback', side_effect=spawn),
                        patch.object(manager, '_socks_proxy', side_effect=read_proxy),
                        patch.object(manager, '_stop_process', side_effect=cleanup) as stop,
                        patch.object(manager, 'control', new_callable=AsyncMock)):
                    old = asyncio.create_task(manager.start({'transport': 'direct'}))
                    try:
                        await asyncio.wait_for(entered.wait(), 2)
                        await manager.stop()
                        await manager.start({'transport': 'obfs4'}, network=False)
                    finally:
                        resume.set()
                        with self.assertRaises(asyncio.CancelledError):
                            await old
                    stop.assert_awaited_once()
                    self.assertTrue(manager.snapshot()['running'])
                    self.assertEqual(manager.snapshot()['status'], 'paused')
                    self.assertEqual(manager.snapshot()['transport'], 'obfs4')
                    self.assertIsNone(manager.proxy)

    async def test_relay_client_waits_for_tor_without_direct_fallback(self):
        """Enabled internet preferences cannot bypass an unavailable owned proxy."""
        manager = Mock(proxy=None)
        manager.snapshot.return_value = {'status': 'connecting'}
        client = InternetClient(ClientIdentity.generate(), lambda: 'test', Mock(), tor_client=manager)
        with patch('internet_client.ns.ClientBuilder') as builder:
            await client.configure(dict(enabled=True, tor=True, embedded_tor=True))
            builder.return_value.build.assert_not_called()
        self.assertIsNone(client.client)
        self.assertEqual(client._geo['status'], 'waiting_tor')
        await client.close()

    async def test_control_parser_rejects_errors_multiline_data_and_unbounded_reply(self):
        """Only bounded successful responses for the supported commands are accepted."""
        for payload in (b'515 Authentication failed\r\n', b'250+data\r\n', b'x\r\n', b'250-' + b'x' * 8200 + b'\r\n'):
            reader = asyncio.StreamReader()
            reader.feed_data(payload)
            reader.feed_eof()
            with self.subTest(payload=payload[:30]), self.assertRaises(OSError):
                await TorClient._response(reader)
        reader = asyncio.StreamReader()
        reader.feed_data(b'250-version=0.4.9\r\n250 OK\r\n')
        self.assertEqual(await TorClient._response(reader), ['version=0.4.9', 'OK'])

    @unittest.skipUnless(os.name == 'nt' and (resource_root() / 'tor/tor.exe').exists(), 'Native Windows bundle not available')
    async def test_real_daemon_control_and_owned_work_directory_cleanup(self):
        """Launch actual Tor with networking disabled, then verify process and file removal."""
        with tempfile.TemporaryDirectory() as directory:
            manager = TorClient(Path(directory) / 'profile.config', Mock())
            try:
                result = await manager.start({'transport': 'direct'}, network=False)
                self.assertEqual(result['status'], 'paused')
                self.assertTrue(result['running'])
                self.assertIsNone(manager.proxy)
                self.assertTrue(manager.directory.is_dir())
                process, workdir = manager.process, manager.directory
                self.assertTrue(any(row.startswith('version=') for row in await manager.control('GETINFO version')))
            finally:
                await manager.stop()
            self.assertIsNotNone(process.returncode)
            self.assertFalse(workdir.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])


class OwnedCleanupTests(unittest.TestCase):
    def test_locked_directory_retains_ownership_after_payload_is_gone(self):
        """A child retaining its cwd must not make the empty directory uncollectable."""
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / 'profile.config'
            work = tor_runtime.create(profile)
            original = Path.rmdir
            def locked(path, *args, **kwargs):
                """Simulate the short delay between job closure and cwd release."""
                if path == work:
                    raise PermissionError('fixture cwd lock')
                return original(path, *args, **kwargs)
            with patch.object(Path, 'rmdir', locked):
                self.assertEqual(tor_runtime.erase(profile), [work])
            self.assertTrue((work / tor_runtime.MARKER).exists())
            self.assertEqual(tor_runtime.erase(profile), [])

    def test_cleanup_retains_marker_after_locked_payload_and_can_retry(self):
        """A partial deletion must not lose the evidence needed for a later retry."""
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / 'profile.config'
            work = tor_runtime.create(profile)
            payload = work / 'state'
            payload.write_text('temporary')
            original = Path.unlink
            def locked(path, *args, **kwargs):
                """Simulate Windows denying deletion of a daemon-owned file."""
                if path == payload:
                    raise PermissionError('fixture lock')
                return original(path, *args, **kwargs)
            with patch.object(Path, 'unlink', locked):
                self.assertEqual(tor_runtime.erase(profile), [work])
            self.assertTrue((work / tor_runtime.MARKER).exists())
            self.assertEqual(tor_runtime.erase(profile), [])
            self.assertFalse(work.exists())

    def test_orphan_stage_cleanup_preserves_foreign_and_live_process_trees(self):
        """Only marked abandoned stages may be removed from the component cache."""
        with tempfile.TemporaryDirectory() as directory:
            updater = TorUpdater(Mock(), root=directory)
            own = Path(directory) / ('.update-' + 'a' * 32)
            foreign = Path(directory) / ('.update-' + 'b' * 32)
            live = Path(directory) / ('.update-' + 'c' * 32)
            for path in (own, foreign, live):
                path.mkdir()
            for path, pid in ((own, os.getpid()), (live, os.getpid() + 100000)):
                (path / '.stage.json').write_text(json.dumps(dict(owner='MeshBridge/TorStage', pid=pid)))
            with patch('tor_updates.psutil.pid_exists', return_value=True):
                updater._clean_stages()
            self.assertFalse(own.exists())
            self.assertTrue(foreign.exists())
            self.assertTrue(live.exists())
            updater._executor.shutdown()
