"""Explicitly started Tor client with bounded process ownership and control I/O.

Tor is a separate process, not a VPN for Bluetooth or LoRa. Its SOCKS endpoint
is exposed to the relay client only after bootstrap. Raw daemon output, bridge
lines, cookies and addresses are never copied into application diagnostics.
"""
import asyncio
import contextlib
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sys
import time

from tor_settings import TorOptions
import tor_runtime
from tor_updates import REQUIRED, bundled_manifest
from windows_job import ProcessJob

log = logging.getLogger(__name__)


def resource_root():
    """Locate the reviewed Expert Bundle in source and frozen installations."""
    return Path(sys._MEIPASS) / 'tor' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent / 'vendor/tor'


def verify_bundled_assets(root):
    """Check the packaged runtime files against their reviewed digests before launch."""
    if root.is_symlink() or root.is_junction():
        raise ValueError('Invalid bundled Tor component path')
    scope = root.resolve()
    hashes = bundled_manifest()['files']
    for name in REQUIRED:
        file = root / name
        if file.is_symlink() or not file.is_file() or not file.resolve().is_relative_to(scope):
            raise ValueError('Invalid bundled Tor component path')
        digest = hashlib.sha256()
        remaining = 96 * 1024 * 1024
        with file.open('rb') as stream:
            while chunk := stream.read(1024 * 1024):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ValueError('Bundled Tor component exceeds its size limit')
                digest.update(chunk)
        if digest.hexdigest() != hashes.get(name):
            raise ValueError('Bundled Tor component integrity check failed')


def configuration(options, mode, directory, *, network=False, root=None):
    """Build torrc text from validated preferences and fixed local paths."""
    options = TorOptions.from_config(options.values())
    root = Path(root) if root is not None else resource_root()
    quote = lambda path: json.dumps(str(Path(path).resolve()), ensure_ascii=False)
    rows = ['ClientOnly 1', 'RunAsDaemon 0', 'AvoidDiskWrites 1', 'SafeLogging 1',
            'Log notice stdout', f'DisableNetwork {0 if network else 1}',
            f'__OwningControllerProcess {os.getpid()}',
            'SocksPort auto', 'ControlPort auto', 'CookieAuthentication 1',
            f'DataDirectory {quote(directory)}',
            f'GeoIPFile {quote(root / "data/geoip")}', f'GeoIPv6File {quote(root / "data/geoip6")}',
            f'CookieAuthFile {quote(directory / "control.cookie")}',
            f'ControlPortWriteToFile {quote(directory / "control.port")}']
    if options.exit_country:
        rows += [f'ExitNodes {{{options.exit_country}}}', 'StrictNodes 1']
    if mode != 'direct':
        if mode not in ('obfs4', 'snowflake', 'webtunnel'):
            raise ValueError('Unsupported Tor transport')
        defaults = json.loads((root / 'tor/pluggable_transports/pt_config.json').read_text(encoding='utf-8'))
        bridges = [line for line in options.bridges if line.startswith(mode + ' ')]
        bridges = bridges or defaults['bridges'].get(mode, [])
        if not bridges:
            raise ValueError('The selected transport requires a bridge line')
        # ClientTransportPlugin uses its own command parser. Quoting an
        # absolute executable path here can become part of argv[0] on Windows.
        # A fixed ASCII name in the owned cwd also supports profiles with spaces.
        rows += ['UseBridges 1', f'ClientTransportPlugin {mode} exec lyrebird.exe']
        rows += ['Bridge ' + line for line in bridges]
    return '\n'.join(rows) + '\n'


class TorClient:
    """Own one Tor process tree; no constructor or configuration auto-start."""
    def __init__(self, profile, emit, asset_provider=None):
        """Store a profile cleanup scope and a sanitized state-event callback."""
        self.profile, self.emit = profile, emit
        self.asset_provider = asset_provider
        self._assets_root = resource_root()
        self.process = self.job = self.directory = self._reader = None
        self._lock = asyncio.Lock()
        self._ready = asyncio.Event()
        self._generation = 0
        self._starting = False
        self._last_newnym = 0.0
        self.proxy = None
        self._state = dict(status='stopped', progress=0, transport='auto', error='', version='')

    def snapshot(self):
        """Return public process state without control credentials or paths."""
        wait = max(0, 10 - (time.monotonic() - self._last_newnym)) if self._last_newnym else 0
        return dict(self._state, running=bool(self.process and self.process.returncode is None),
                    new_circuit_wait=int(wait + .999))

    def _publish(self, **values):
        """Emit only fixed state fields and numeric bootstrap progress."""
        previous = (self._state.get('status'), self._state.get('progress'), self._state.get('transport'))
        self._state.update(values)
        current = (self._state.get('status'), self._state.get('progress'), self._state.get('transport'))
        if current != previous:
            log.info('Tor state changed: status=%s progress=%s transport=%s', *current)
        self.emit('tor', self.snapshot())

    async def start(self, values, *, network=True):
        """Start on explicit request; smart mode tries independent transports."""
        options = TorOptions.from_config(values)
        if not self.profile:
            raise ValueError('A saved session is required for embedded Tor')
        async with self._lock:
            if self._starting or self.process is not None:
                raise ValueError('Tor is already running or starting')
            self._starting = True
            self._generation += 1
            generation = self._generation
            self._publish(status='starting', progress=0, error='', fallback=False)
        modes = [options.transport]
        if options.transport == 'auto':
            custom = [line.split()[0] for line in options.bridges]
            modes = list(dict.fromkeys(['direct'] + custom + ['obfs4', 'snowflake']))
        try:
            if self.asset_provider:
                self._assets_root, version = await asyncio.to_thread(self.asset_provider)
                self._publish(bundle=version)
            for mode in modes:
                if generation != self._generation:
                    raise asyncio.CancelledError()
                try:
                    async with self._lock:
                        if generation != self._generation:
                            raise asyncio.CancelledError()
                        await self._spawn_with_fallback(options, mode, generation)
                    if generation != self._generation:
                        raise asyncio.CancelledError()
                    if not network:
                        self._publish(status='paused')
                        return self.snapshot()
                    await self.control('SETCONF DisableNetwork=0')
                    timeout = {'direct': 120, 'obfs4': 180, 'webtunnel': 180, 'snowflake': 240}[mode]
                    await asyncio.wait_for(self._ready.wait(), timeout)
                    if generation != self._generation:
                        raise asyncio.CancelledError()
                    if self._state['progress'] < 100 or not self.process or self.process.returncode is not None:
                        raise OSError('Tor bootstrap failed')
                    proxy = await self._socks_proxy()
                    if generation != self._generation:
                        raise asyncio.CancelledError()
                    self.proxy = proxy
                    self._publish(status='ready', error='')
                    return self.snapshot()
                except (OSError, TimeoutError, ValueError):
                    async with self._lock:
                        if generation != self._generation:
                            raise asyncio.CancelledError()
                        await self._stop_process()
                    if generation != self._generation:
                        raise asyncio.CancelledError()
                    self._publish(status='connecting', error='transport_failed')
            self._publish(status='failed', error='bootstrap_failed')
            raise OSError('Tor could not establish a connection')
        except asyncio.CancelledError:
            if generation == self._generation:
                await self.stop()
            raise
        finally:
            if generation == self._generation:
                self._starting = False

    async def _spawn(self, options, mode, generation):
        """Launch disabled-network Tor, own its job, then authenticate control."""
        if self._assets_root == resource_root():
            await asyncio.to_thread(verify_bundled_assets, self._assets_root)
            if generation != self._generation:
                raise asyncio.CancelledError()
        self.directory = tor_runtime.create(self.profile)
        if mode != 'direct':
            await asyncio.to_thread(shutil.copyfile, self._assets_root / 'tor/pluggable_transports/lyrebird.exe',
                                    self.directory / 'lyrebird.exe')
        self._ready.clear()
        self.proxy = None
        self._publish(status='starting', progress=0, transport=mode, error='')
        flags = 0x08000000 if os.name == 'nt' else 0  # CREATE_NO_WINDOW
        self.process = await asyncio.create_subprocess_exec(
            str(self._assets_root / 'tor/tor.exe'), '-f', '-', cwd=self.directory,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, creationflags=flags, limit=65536)
        self.job = ProcessJob(self.process)
        self._reader = asyncio.create_task(self._read_output(generation))
        self.process.stdin.write(configuration(options, mode, self.directory, root=self._assets_root).encode('utf-8'))
        await self.process.stdin.drain()
        self.process.stdin.close()
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if generation != self._generation:
                raise asyncio.CancelledError()
            if self.process.returncode is not None:
                raise OSError('Tor process exited during startup')
            if all((self.directory / name).is_file() for name in ('control.port', 'control.cookie')):
                values = await self.control('GETINFO version')
                version = next((row.split('=', 1)[1] for row in values if row.startswith('version=')), '')
                self._publish(version=version[:64], status='connecting')
                return
            await asyncio.sleep(.1)
        raise TimeoutError('Tor control port did not become available')

    async def _spawn_with_fallback(self, options, mode, generation):
        """Recover from an incompatible updated binary using reviewed bundled assets."""
        try:
            await self._spawn(options, mode, generation)
        except (OSError, ValueError, TimeoutError):
            if self._assets_root == resource_root() or generation != self._generation:
                raise
            await self._stop_process()
            self._assets_root = resource_root()
            self._publish(fallback=True)
            await self._spawn(options, mode, generation)

    async def _socks_proxy(self):
        """Publish only an actual loopback SOCKS listener after bootstrap."""
        listeners = await self.control('GETINFO net/listeners/socks')
        endpoints = [re.fullmatch(r'net/listeners/socks="(127\.0\.0\.1):(\d+)"', row) for row in listeners]
        endpoint = next((match for match in endpoints if match), None)
        if endpoint is None or not 1 <= int(endpoint[2]) <= 65535:
            raise ValueError('Tor SOCKS listener is not a numeric loopback endpoint')
        return endpoint[1] + ':' + endpoint[2]

    async def _read_output(self, generation):
        """Observe progress and EOF while discarding the daemon's raw text."""
        process = self.process
        try:
            while line := await process.stdout.readline():
                if generation != self._generation:
                    continue
                match = re.search(rb'Bootstrapped (\d{1,3})%', line)
                if match:
                    progress = min(100, int(match[1]))
                    self._publish(progress=progress)
                    if progress == 100:
                        self._ready.set()
            if generation == self._generation and self.process is process:
                self._publish(status='failed', error='process_exited')
                self._ready.set()
        except (OSError, ValueError):
            if generation == self._generation and self.process is process:
                self._publish(status='failed', error='process_output_failed')
                self._ready.set()

    def _port(self, name):
        """Read Tor's loopback-only listener file with a strict size bound."""
        path = self.directory / name
        if path.stat().st_size > 1024:
            raise ValueError('Invalid Tor listener file')
        match = re.fullmatch(r'PORT=(127\.0\.0\.1):(\d+)\s*', path.read_text(encoding='ascii'))
        if not match or not 1 <= int(match[2]) <= 65535:
            raise ValueError('Tor listener is not a numeric loopback endpoint')
        return match[1] + ':' + match[2]

    async def control(self, command):
        """Authenticate each bounded control exchange with the private cookie."""
        if '\r' in command or '\n' in command or len(command) > 1024:
            raise ValueError('Invalid Tor control command')
        if not self.directory:
            raise OSError('Tor is not running')
        async with asyncio.timeout(5):
            host, port = self._port('control.port').split(':')
            cookie = (self.directory / 'control.cookie').read_bytes()
            if len(cookie) != 32:
                raise ValueError('Invalid Tor control cookie')
            reader, writer = await asyncio.open_connection(host, int(port), limit=65536)
            try:
                writer.write(b'AUTHENTICATE ' + cookie.hex().encode('ascii') + b'\r\n')
                await writer.drain()
                await self._response(reader)
                writer.write(command.encode('ascii') + b'\r\n')
                await writer.drain()
                return await self._response(reader)
            finally:
                writer.close()
                with contextlib.suppress(OSError):
                    await writer.wait_closed()

    @staticmethod
    async def _response(reader):
        """Parse the small single-command replies used by this controller."""
        values = []
        for _ in range(64):
            line = await reader.readline()
            if len(line) > 8192 or len(line) < 4 or not line[:3].isdigit():
                raise OSError('Invalid Tor control response')
            if line[:3] != b'250' or line[3:4] == b'+':
                raise OSError('Tor rejected the control operation')
            values.append(line[4:].decode('utf-8', errors='replace').strip())
            if line[3:4] == b' ':
                return values
        raise OSError('Tor control response exceeded its bound')

    async def new_circuit(self):
        """Request new circuits, respecting Tor's minimum NEWNYM interval."""
        if self._state['status'] != 'ready' or self.snapshot()['new_circuit_wait']:
            raise ValueError('A new Tor circuit is not available yet')
        await self.control('SIGNAL NEWNYM')
        log.info('Tor new circuits requested')
        self._last_newnym = time.monotonic()
        self._publish()

    async def stop(self):
        """Cancel bootstrap, stop the process tree and erase its working files."""
        self._generation += 1
        generation = self._generation
        self._ready.set()
        self._starting = True
        self.proxy = None
        self._publish(status='stopping')
        try:
            async with self._lock:
                if generation != self._generation:
                    return
                await self._stop_process()
            if generation == self._generation:
                self._publish(status='stopped', progress=0, error='')
        except OSError:
            if generation == self._generation:
                self._publish(status='failed', progress=0, error='cleanup_failed')
            raise
        finally:
            if generation == self._generation:
                self._starting = False

    async def _stop_process(self):
        """Drain the owned process before recursive runtime-directory cleanup."""
        process, self.process = self.process, None
        try:
            if process and process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 4)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        process.kill()
                    await asyncio.wait_for(process.wait(), 4)
        finally:
            # Kill-on-close remains mandatory even if waiting for the parent
            # raises or is cancelled; transport children belong to this job.
            if self.job:
                self.job.close()
                self.job = None
            if self._reader:
                self._reader.cancel()
                await asyncio.gather(self._reader, return_exceptions=True)
                self._reader = None
            self.proxy = None
            self.directory = None
            # Closing a Windows job initiates asynchronous child termination.
            # Retry bounded cleanup while their cwd/image handles are released.
            for attempt in range(30):
                failed = tor_runtime.erase(self.profile)
                if not failed:
                    break
                if attempt < 29:
                    await asyncio.sleep(.1)
            if failed:
                raise OSError('Tor working files could not be deleted')
