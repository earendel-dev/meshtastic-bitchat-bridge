"""One persistent Bitchat client; Meshtastic relay attaches to the same loop."""
from __future__ import annotations

from bridge_diagnostics import startup_failure

import asyncio
import contextlib
from collections import deque
from dataclasses import is_dataclass, replace
import copy
import hashlib
import logging
import threading
import time
import uuid

from PySide6.QtCore import Signal

import bridge
from app_preferences import AppPreferences
from client_identity import ClientIdentity
from desktop_integration import on_ac_power
import public_history
from identity_verification import VerificationSessions
from bitchat_noise import NoiseSessions, SessionUnavailable, private_text, read_private_text
from connection_health import SystemAwake
from conversation_history import ConversationHistory
from client_nickname import random_nickname, resolve_nickname
from peer_snapshot import is_named_peer, neighbors
from private_ingress import PrivateIngress
from tor_bridge import (FAVORITE_FIELDS, contact_key_is_unique, favorite_control, favorite_order,
                        private_contact_key, save_favorite_state, unique_contact_key)
from i18n import tr
from . import events as ev
from .session import BridgeSession, _quiet

log = logging.getLogger(__name__)
PRIVATE_DELIVERY_SECONDS = 600
PRIVATE_RETRY_SECONDS = 5
PRIVATE_RETRY_MAX_SECONDS = 30
RELAY_PROFILE_FIELDS = ('transport', 'chat_target', 'channel', 'private_enabled', 'private_peer', 'private_source',
    'bridge_kind', 'bitchat_peer', 'bitchat_key', 'bitchat_nickname', 'bitchat_fingerprint', 'sync_direction',
    'sync_mode', 'sync_interval', 'public_settings')


def _presentation_flags(settings):
    """Read only explicitly saved, valid attribution preferences."""
    if not isinstance(settings, dict):
        return {}
    return {key: settings[key] for key in ('show_tag', 'show_nickname') if type(settings.get(key)) is bool}


class DesktopSession(BridgeSession):
    phones_changed = Signal(int, list)

    def __init__(self, cfg, parent=None):
        """Initialize Desktop Session state and its owned resources."""
        super().__init__(cfg, parent)
        sync = cfg.saved_choices.get('sync') or {}
        if isinstance(sync, dict) and sync.get('version') == 2:
            cfg.public_settings.update(_presentation_flags(sync.get('public')))
        if cfg.contact_book is None:
            cfg.contact_book = {row['peer']: dict(row, added_at=None) for row in
                cfg.saved_choices.get('known_phones', ()) if isinstance(row, dict) and row.get('peer')}
            for peer, row in cfg.internet_contacts.items():
                cfg.contact_book[peer] = {**cfg.contact_book.get(peer, {}), **row,
                    'peer': peer, 'identity_verified': True, 'added_at': row.get('added_at')}
            for record in cfg.relay_blocklist:
                peer = record.get('peer')
                if peer and peer not in cfg.contact_book:
                    cfg.contact_book[peer] = dict(record, added_at=None)
        self.generation = 0
        self._relay_running = False
        from bridge_supervision import RemoteHeartbeat
        self.supervisor = RemoteHeartbeat('Bitchat', cfg.autonomy)
        self._resume_pending = self.supervisor.value['resume'] and self.supervisor.value['was_running']
        self._resume_blocked = False
        self._resume_task = None
        self._radio_ready = False
        self._radio_ingress = threading.BoundedSemaphore(256)
        self._radio_names = {}
        self._relay_requested = False
        self._closing = False
        self._discard_events = False
        self._all_stop = None
        self._client_tasks = []
        self._relay_tasks = []
        self._private_ingress = None
        self._records = {}
        self._history = ConversationHistory()
        self._history_lock = threading.RLock()
        self._outbox = deque(maxlen=1000)
        self._private_seen = deque(maxlen=1000)
        self._favorite_announcements = {}
        self._favorite_lock = asyncio.Lock()
        self._favorite_session_at = time.time_ns()
        self._noise = None
        self._awake = None
        self._nickname = resolve_nickname(cfg.name)
        cfg.name = self._nickname
        self._last_client_state = None
        self._last_internet_stats = {}
        self._last_internet_state = {}
        from tor_client import TorClient
        from tor_updates import TorUpdater
        self._updater = TorUpdater(self._internet_event)
        self._tor = TorClient(cfg.profile_path or cfg.config_path, self._internet_event, self._updater.selected_assets)
        self._last_tor_state = self._tor.snapshot()
        self._last_tor_update = self._updater.snapshot()
        self._network_checks = set()
        self._active_cfg = None
        self._relay_buffers = {}
        self._sent_private = {}
        self._pending_private = {}
        self._profile_lock = asyncio.Lock()
        self._relay_start_complete = asyncio.Event()
        self._relay_start_complete.set()
        self._relay_epoch = 0
        self._peripheral = None
        self._client_error = ''
        self._advertisements = []
        self._preferences = AppPreferences.from_config(cfg.app_preferences)
        if cfg.privacy_mode:
            self._preferences = self._preferences.memory_only()
            cfg.app_preferences = self._preferences.values()
        self._history_dirty = False
        self._history_saved_at = 0.0
        self._history_io_lock = asyncio.Lock()
        self._verification = VerificationSessions()
        self._internet = None
        from public_bridge import PublicBridge
        self.public_bridge = PublicBridge('Bitchat', self._public_send_radio, self._public_send_chat,
            self._public_state, self._public_log, self._public_author_blocked,
            bridge.seal_text, bridge.open_text)
        self._public_callback = None

    @property
    def alive(self):
        """Report the current alive condition for Desktop Session."""
        return self._relay_running or self._relay_requested

    @property
    def client_alive(self):
        """Report the current client alive condition for Desktop Session."""
        return bool(self._thread and self._thread.is_alive())

    def start_client(self):
        """Start client for Desktop Session."""
        if self.client_alive or self._closing:
            return
        self._ready.clear()
        self._stop_requested.clear()
        self._thread = threading.Thread(target=self._run_engine_loop, name='bitchat-client', daemon=True)
        self._thread.start()

    def start(self):
        """Run the owned Desktop Session operation within this lifecycle."""
        if self.alive or self._closing:
            return
        self._resume_pending = False
        self._relay_requested = True
        self._error = ''
        self.start_client()
        if self.loop and self._ready.is_set():
            self.call(self._begin_relay)

    def _emit(self, signal, value):
        """Emit the current state for Desktop Session."""
        if self._discard_events:
            return
        if is_dataclass(value) and not isinstance(value, ev.ClientEnvelope):
            value = ev.ClientEnvelope(self.generation, value)
        super()._emit(signal, value)

    async def _main(self):
        """Own the asynchronous client lifecycle and drain resources on exit."""
        self._all_stop = asyncio.Event()
        self.loop = asyncio.get_running_loop()
        try:
            if self._closing:
                return
            await asyncio.to_thread(bridge._keep_dumps_off_memory)
            await self._start_client_profile()
            self._ready.set()
            if self._closing:
                self._all_stop.set()
            elif self._relay_requested:
                await self._begin_relay()
            await self._all_stop.wait()
        finally:
            await self._end_relay(notify=False)
            await self._stop_client_profile()
            if self._closing:
                self.cfg.client_identity = None

    async def _start_client_profile(self):
        """Start client profile for Desktop Session."""
        if self._closing:
            return
        if self.cfg.config_path and not self.cfg.privacy_mode:
            from pathlib import Path
            path = Path(self.cfg.config_path)
            await asyncio.to_thread(self.public_bridge.open_storage,
                path.with_name(path.stem + '.public-seen'), self.cfg.config_path, True)
        if self.cfg.client_identity is None:
            self.cfg.client_identity = ClientIdentity.generate()
        self.ble = bridge.BitchatBLEHandler(asyncio.get_running_loop(), self._nickname,
                                          scan_seconds=max(6, self.cfg.scan_seconds), client_mode=True,
                                          identity=self.cfg.client_identity)
        self.ble.relay_blocklist = bridge.RelayBlocklist(self.cfg.relay_blocklist)
        self._noise = NoiseSessions(self.ble.noise_private)
        from internet_client import InternetClient
        from location_channels import keys_for
        self._internet = InternetClient(self.cfg.client_identity, self._nickname, self._internet_event,
                                        self._receive_internet_private, self.cfg.internet_contacts, self._tor,
                                        private_receipt_allowed=lambda: not self._closing and not self._discard_events)
        if self.generation == 0 and self._preferences.save_public_history:
            try:
                restored = await asyncio.to_thread(public_history.load, self.cfg.config_path,
                                                  ev.ChatMessageEvent, bridge.seal_text)
                with self._history_lock:
                    self._history.extend(restored)
            except (OSError, ValueError, bridge.secure_config.ConfigError):
                log.warning('Protected public history could not be restored')
        generation = self.generation
        self._client_error = ''
        self.ble.watchdog_enabled = self.supervisor.value['watchdog']
        self.ble.connection_error_callback = self._report_client_error
        self.ble.neighbor_callback = self._observe_neighbors
        if self.generation == 0:
            for peer, contact in self.cfg.internet_contacts.items():
                if isinstance(contact, dict) and len(peer) == 16:
                    self._records[peer] = dict(contact, peer=peer, verified=True,
                                              nickname_known=True, last_seen=0)
            for record in (self.cfg.saved_choices.get('known_phones') or ()):
                if not isinstance(record, dict):
                    continue
                if record.get('peer') and isinstance(record.get('signing_pub'), bytes) and len(record['signing_pub']) == 32:
                    self._records.setdefault(record['peer'], dict(record, verified=True, last_seen=0))
                    self.ble.peer_keys[record['peer']] = record['signing_pub']
                    if isinstance(record.get('noise_pub'), bytes) and len(record['noise_pub']) == 32:
                        self.ble.peer_noise_keys[record['peer']] = record['noise_pub']
        self.ble.relay_chat_callback = lambda text: self._receive_chat(
            '', 'Meshtastic', text, outgoing=True, status='sent', generation=generation)
        self.ble.chat_callback = lambda peer, name, text, private: self._receive_chat(
            peer, name, text, private, generation=generation)
        self.ble.public_message_callback = lambda identity, author, name, text: self.public_bridge.chat(
            identity, author, name, text, source='public')
        self.ble.peer_callback = lambda record: self._receive_peer(record, generation)
        self._private_ingress = PrivateIngress(self._receive_noise)
        ingress = self._private_ingress
        self.ble.noise_callback = lambda peer, kind, payload: ingress.submit(
            peer, kind, payload, generation)
        self._client_tasks = [asyncio.create_task(self._supervise(factory)) for factory in (
            self.ble.scanner, self.ble.announce_loop, self.ble.maintenance_loop,
            self._desktop_ticker, self._flush_outbox, self._private_ingress.run, self._public_loop)]
        self._client_tasks.append(asyncio.create_task(self._supervise(
            lambda: self._flush_outbox(internet=True))))
        self._resume_task = asyncio.create_task(self._restore_relay_loop())
        self._client_tasks.append(self._resume_task)
        self._client_tasks.append(asyncio.create_task(self._start_internet()))
        self._client_tasks.append(asyncio.create_task(self._tor_update_loop()))
        if self.cfg.enable_peripheral:
            from windows_peripheral import WindowsPeripheral
            self._peripheral = WindowsPeripheral(self.ble)
            self._peripheral.error_callback = self._report_client_error
            self._client_tasks.append(asyncio.create_task(self._peripheral.run()))

    def _report_client_error(self, reason):
        """Report client error for Desktop Session."""
        self._client_error = bridge.safe_text.plain(reason, limit=200)

    async def _start_internet(self):
        """Start internet for Desktop Session."""
        try:
            await self._internet.configure(self.cfg.internet_settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning('Optional internet transport could not start')
            self._internet_event('state', dict(status='error', connected=0, total=0))

    def _observe_neighbors(self, records):
        """Observe neighbors for Desktop Session."""
        self._advertisements = [dict(record) for record in records[:128]]

    async def _supervise(self, factory):
        """Supervise the current state for Desktop Session."""
        delay = 1
        while True:
            try:
                await factory()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception('Bitchat client task failed; retry scheduled')
                self._emit(self.event, ev.LogEvent(tr('Bitchat client error; retrying.'), ev.Level.ERROR))
            while not self.supervisor.value['watchdog']:
                await asyncio.sleep(1)
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)

    def _receive_peer(self, record, generation):
        """Receive peer for Desktop Session."""
        if generation != self.generation or self._discard_events:
            return
        old = self._records.get(record['peer'], {})
        record = dict(record)
        record['last_seen'] = time.monotonic()
        if not record.get('target'):
            record['target'] = old.get('target')
        self._records[record['peer']] = record
        if len(self._records) > 1000:
            for key in list(self._records):
                if key != self.ble.bound_peer and key not in self.ble.peer_ids.values():
                    self._records.pop(key, None)
                    break

    def _receive_chat(self, peer, name, text, private=False, *, outgoing=False,
                      message_id=None, generation=None, status=''):
        """Receive chat for Desktop Session."""
        if self._discard_events or (generation is not None and generation != self.generation):
            return
        if peer in self._records:
            self._records[peer]['last_seen'] = time.monotonic()
        event = ev.ChatMessageEvent(message_id or str(uuid.uuid4()), peer, name,
                                    bridge.seal_text(text), private, outgoing, time.time(), status)
        with self._history_lock:
            self._history.append(event)
        if not private:
            self._history_dirty = True
        self._emit(self.event, event)

    def chat_snapshot(self):
        """Copy sealed conversation entries under the history lock."""
        with self._history_lock:
            return list(self._history)

    async def _desktop_ticker(self):
        """Publish client health and expire pending work on the client event loop."""
        previous = {}
        while True:
            await asyncio.sleep(1)
            now = time.monotonic()
            if self.cfg.privacy_mode:
                self._expire_memory_history()
            self._update_awake()
            if self._history_dirty and now - self._history_saved_at >= 5:
                await self._save_public_history()
            self._emit(self.heartbeat, now - self._last_tick)
            self._last_tick = now
            for peer in list(self._verification.pending):
                await self._send_verification_challenge(peer)
            for peer in tuple(self.cfg.internet_contacts):
                await self._announce_internet_contact(peer)
            ble = self.ble
            phones = []
            connected_peers = {ble.peer_ids.get(address) for address in ble.connected}
            roster = neighbors(self._records, self._advertisements, connected_peers, ble.connecting, now)
            roster = self.bridge_contacts(roster, connected_peers)
            for peer, record in list(self._records.items()):
                if peer in connected_peers and is_named_peer(record):
                    phones.append(dict(record, available=True))
            state = ev.ClientStateEvent(ble.nickname, ble.my_id.hex(), bool(ble.connected),
                tuple(dict(value) for value in self._records.values() if is_named_peer(value)), tuple(phones),
                private_sessions=sum(self._noise.ready(peer) for peer in self._records),
                public_pending=sum(not entry['peer'] for entry in self._outbox),
                private_pending=sum(bool(entry['peer']) for entry in self._outbox),
                advertising=bool(self._peripheral and self._peripheral.advertising),
                client_error=self._client_error, neighbors=roster)
            if state != self._last_client_state:
                self._last_client_state = state
                self._emit(self.event, state)
                self.phones_changed.emit(self.generation, list(roster))
            events = [('radio', ev.LinkEvent('radio', bool(self.mesh and self.mesh.interface),
                                              self.mesh.describe_target() if self.mesh else '')),
                      ('phone', ev.LinkEvent('phone', self._private_link_available() if self._relay_running else bool(ble.connected),
                          'Tor' if self._relay_running and getattr(self._active_cfg, 'private_source', 'ble').startswith('tor:')
                          else ', '.join(ble.connected)))]
            for key, event in events:
                if previous.get(key) != event:
                    self._emit(self.event, event)
                    previous[key] = event
            self._emit(self.event, self.counts_event())
            if self._relay_running:
                self._emit_new_forwardings(ble)

    async def _public_loop(self):
        """Public radio pacing never blocks client heartbeats or private scheduling."""
        while True:
            try:
                if self._relay_running:
                    await self._supervision_tick()
                    source = self.public_bridge.settings.source
                    if not source.startswith('tor:') or self._tor_source_valid(source):
                        await self.public_bridge.tick(private_pending=bool(
                            self.cfg.private_enabled and self.mesh and self.mesh.pending_texts))
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self._public_log('Public', type(error).__name__, '', -1)
            await asyncio.sleep(1)

    def _tor_source_valid(self, source):
        """Recheck verified source identity and the live Tor-only relay client."""
        from tor_bridge import contact_token
        if not source.startswith('tor:') or self._closing or self._discard_events:
            return False
        peer = source.split(':')[1]
        contact = self.cfg.internet_contacts.get(peer)
        client = self._internet
        if (not contact or contact.get('peer_favorite') is False
                or contact_token(peer, contact) != source or not client
                or not client.settings.enabled or not client.settings.tor or not client.client):
            return False
        if client.settings.embedded_tor and self._tor.snapshot().get('status') != 'ready':
            return False
        return (self._last_internet_state.get('connected', 0) > 0
                and client.can_send_private(peer) and not self.ble.bridge_blocked(peer))

    def bridge_contacts(self, nearby, connected=()):
        """Merge confirmed Tor sources without inventing BLE presence or peer liveness."""
        from tor_bridge import contact_rows
        rows = [dict(row) for row in nearby
                if row.get('target') or row.get('address') or row['peer'] not in self.cfg.internet_contacts]
        selected = getattr(self._active_cfg, 'private_source', '')
        public_source = self.public_bridge.settings.source
        for row in contact_rows(self.cfg.internet_contacts):
            available = self._tor_source_valid(row['source'])
            if available or row['source'] in (selected, public_source):
                rows.append(dict(row, route_available=available))
        return tuple(rows)

    def _private_link_available(self):
        """A selected Tor route never silently falls back to Bluetooth."""
        if not self._private_route_active():
            return False
        cfg = self._active_cfg
        source = getattr(cfg, 'private_source', 'ble')
        if source.startswith('tor:'):
            return (source.split(':')[1] == cfg.private_peer and self._tor_source_valid(source))
        return source == 'ble' and bool(self.ble.connected)

    def _private_route_active(self):
        """Admit private work only after the selected radio and chat route are applied."""
        cfg = self._active_cfg
        return bool(self._relay_running and self._radio_ready and not self._closing
                    and not self._discard_events and cfg and cfg.private_enabled
                    and cfg.bridge_kind == 'private'
                    and (self.mesh is None or self.mesh.private_mode_enabled))

    async def _begin_relay(self):
        """Begin relay for Desktop Session."""
        if self._relay_running or not self._relay_requested or self._closing:
            return
        epoch = self._relay_epoch
        self._radio_ready = False
        self._radio_names = {}
        cfg = copy.deepcopy(self.cfg)
        if cfg.private_enabled and cfg.private_source != 'ble' and (
                not cfg.private_source.startswith('tor:' + cfg.private_peer + ':')
                or not self._tor_source_valid(cfg.private_source)):
            self._relay_requested = False
            self._emit(self.stopped, 'Tor contact unavailable')
            return
        if cfg.private_enabled and (cfg.bridge_kind != 'private' or not cfg.private_peer or
                not cfg.chat_target or cfg.chat_target.get('kind') != 'dm' or
                type(cfg.chat_target.get('node')) is not int or
                not 0 < cfg.chat_target['node'] < bridge.BROADCAST_NUM):
            self._relay_requested = False
            self._error = 'Choose one Bitchat participant and one private Meshtastic node.'
            self._emit(self.event, ev.LogEvent(self._error, ev.Level.ERROR))
            self._emit(self.stopped, self._error)
            return
        from public_bridge import PublicSettings
        if not cfg.private_enabled and not PublicSettings.read(cfg.public_settings).enabled:
            self._relay_requested = False
            self._emit(self.stopped, '')
            return
        ble = self.ble
        if cfg.private_enabled and cfg.bitchat_peer:
            ble.bind_peer(cfg.bitchat_peer, cfg.bitchat_nickname, cfg.bitchat_fingerprint, cfg.bitchat_key)
        mesh = bridge.MeshtasticHandler(asyncio.get_running_loop(), cfg.transport,
                                        default_channel=cfg.channel, lora_send_interval=cfg.lora_send_interval,
                                        history_limit=cfg.history_limit, lora_stale_seconds=cfg.lora_stale_seconds)
        mesh.set_chat_target(cfg.chat_target)
        mesh.private_required = True
        mesh._local_radio_id = (cfg.radio_expectation or {}).get('radio_id')
        mesh.presentation = PublicSettings.read(cfg.public_settings)
        mesh.private_mode_enabled = False
        mesh.set_ble_handler(ble)
        mesh.private_source_guard = self._private_link_available
        mesh.private_source = cfg.private_source
        ble.relay_source = cfg.private_source
        ble.set_meshtastic_handler(mesh)
        ble.set_forward_mode('custom')
        ble.bitchat_sources = {cfg.private_peer}
        ble.configure_sync(bridge.SyncPolicy(cfg.sync_direction, cfg.sync_mode, cfg.sync_interval))
        ble.public_relay_enabled = False
        ble.private_delivery_callback = self._queue_private_relay
        ble.relay_link_available = self._private_link_available
        self.mesh = mesh
        self._active_cfg = cfg
        self._restore_relay_buffer(mesh, cfg)
        self.scheduler = bridge.SyncScheduler()
        self._relay_running = True
        self._relay_start_complete.clear()
        self._update_awake()
        self._relay_requested = False
        self._emit(self.started, None)
        try:
            mesh.watchdog_enabled = self.supervisor.value['watchdog']
            await asyncio.to_thread(mesh.start)
            if not self._relay_running or self.mesh is not mesh:
                return
            if cfg.private_enabled and mesh.interface is not None:
                from private_route import public_key
                local = getattr(getattr(mesh.interface, 'myInfo', None), 'my_node_num', None)
                if mesh._target_node_num() == local:
                    raise ValueError('Choose one Bitchat participant and one private Meshtastic node.')
                current_key = public_key(mesh.interface, mesh._target_node_num())
                if current_key is None or getattr(mesh, '_private_key', None) not in (None, current_key):
                    raise ValueError('Private routing requires firmware 2.5+ and the selected node public key.')
                mesh._private_key = current_key
            if cfg.radio_expectation:
                if mesh.interface is None:
                    raise ConnectionError('Selected radio is unavailable')
                from bridge_supervision import radio_snapshot, validate_profile
                state = await asyncio.to_thread(radio_snapshot, mesh.interface)
                validate_profile(state, cfg.radio_expectation, cfg.private_enabled, bool(cfg.public_settings.get('enabled')))
                self.dashboard_state = state
                self._radio_names = {row['id']: row['name'] for row in state['nodes']}
            from pubsub import pub
            def received(packet, interface=None):
                """Reserve a bounded slot before posting SDK work to the protocol loop."""
                self._schedule_supervised_packet(packet, mesh, interface)
            self._public_callback = received
            pub.subscribe(received, 'meshtastic.receive')
            if epoch != self._relay_epoch or not self._relay_running or self.mesh is not mesh:
                return
            from public_bridge import PublicChannelConsentRequired
            try:
                await self.public_bridge.configure(cfg.public_settings)
            except PublicChannelConsentRequired:
                if not cfg.private_enabled:
                    raise
                cfg.public_settings['enabled'] = False
                self._emit(self.event, ev.LogEvent(tr('Confirm forwarding on this open or factory-key channel.'), ev.Level.ERROR))
            if epoch != self._relay_epoch or not self._relay_running or self.mesh is not mesh:
                return
            flags = _presentation_flags(self.cfg.public_settings)
            cfg.public_settings.update(flags)
            self._set_live_presentation(flags)
            await self._persist_resume(True, cfg, epoch)
            if epoch != self._relay_epoch or not self._relay_running or self.mesh is not mesh:
                return
            mesh.private_mode_enabled = cfg.private_enabled
            self._radio_ready = True
            self._relay_tasks = [asyncio.create_task(mesh.text_flush_loop()),
                                 asyncio.create_task(mesh.health_loop()),
                                 asyncio.create_task(ble.sync_policy_loop())]
            for task in self._relay_tasks:
                task.add_done_callback(self._background_done)
        except Exception as exc:
            self._error = startup_failure(exc)
            self._emit(self.event, ev.LogEvent(self._error, ev.Level.ERROR))
            transient = mesh.interface is None or isinstance(exc, (OSError, ConnectionError, TimeoutError))
            await self._end_relay()
            supervision = self.supervisor.value
            if (transient and cfg.radio_expectation and epoch == self._relay_epoch
                    and not self._closing and supervision['watchdog'] and supervision['resume']):
                await self._persist_resume(True, cfg)
                self._resume_pending = True
                if self._resume_task is None or self._resume_task.done():
                    self._resume_task = asyncio.create_task(self._restore_relay_loop())
                    self._client_tasks.append(self._resume_task)
        finally:
            self._relay_start_complete.set()

    @staticmethod
    def _route_signature(cfg):
        """Identify the conversation and route that own a frozen bridge buffer."""
        target = cfg.chat_target or {}
        radio = cfg.transport or {}
        proof = cfg.radio_expectation or {}
        source = getattr(cfg, 'private_source', 'ble')
        return (cfg.bridge_kind, cfg.private_peer if cfg.bridge_kind == 'private' else '',
                source, cfg.bitchat_key if source == 'ble' else None, radio.get('kind'), radio.get('target'),
                int(radio.get('port') or bridge.MESHTASTIC_TCP_PORT) if radio.get('kind') == 'tcp' else None,
                target.get('kind'),
                target.get('node'), target.get('index'), proof.get('radio_id'), proof.get('peer_key'))

    def _freeze_relay_buffer(self, mesh):
        """Keep private route work under its original identity within a fixed scope limit."""
        entries = [entry for entry in self._outbox if entry.get('relay')]
        self._outbox = deque((entry for entry in self._outbox if not entry.get('relay')),
                             maxlen=self._outbox.maxlen)
        owner = mesh._route_token
        self._relay_buffers[self._route_signature(self._active_cfg)] = dict(
            bitchat=[entry for entry in self.ble.history_bitchat if entry.get('route_owner', owner) == owner],
            lora=[entry for entry in mesh.history_lora if entry.get('route_owner', owner) == owner],
            radio_queue=list(mesh.pending_texts), client_queue=entries,
            private_key=getattr(mesh, '_private_key', None))
        if len(self._relay_buffers) > 64:
            retired = self._relay_buffers.pop(next(iter(self._relay_buffers)))
            for entry in retired['client_queue']:
                self._discard_outbox(entry)

    def _restore_relay_buffer(self, mesh, cfg):
        """Restore exact-scope history and require a fresh batch for manual policies."""
        previous = self._relay_buffers.pop(self._route_signature(cfg), None)
        if previous is None:
            return
        mesh._private_key = previous.get('private_key')
        for entry in previous['lora']:
            entry['route_owner'] = mesh._route_token
        for entry in previous['bitchat']:
            entry['route_owner'] = mesh._route_token
        self.ble.history_bitchat.extend(previous['bitchat'])
        mesh.history_lora.extend(previous['lora'])
        for entry in previous['radio_queue']:
            if entry.get('submitted'):
                continue
            history = entry.get('history')
            if isinstance(history, dict):
                history['route_owner'] = mesh._route_token
            if cfg.sync_mode != 'automatic' and isinstance(history, dict):
                history['queued_lora'] = False
            else:
                mesh.pending_texts.append(entry)
        for entry in previous['client_queue']:
            if entry.get('expired') or entry.get('receipt'):
                continue
            entry['relay']['route_owner'] = mesh._route_token
            if cfg.sync_mode != 'automatic':
                entry['relay'].pop('queued_client', None)
            elif len(self._outbox) == self._outbox.maxlen:
                self._discard_outbox(entry)
            else:
                self._outbox.append(entry)

    def apply_profile(self):
        """Apply profile for Desktop Session."""
        return self.call(self._apply_profile, copy.deepcopy(self.cfg), self.generation, self._relay_epoch)

    async def _apply_profile(self, cfg, generation=None, epoch=None):
        """Apply profile for Desktop Session."""
        await self._relay_start_complete.wait()
        async with self._profile_lock:
            if generation is not None and generation != self.generation:
                return
            if epoch is not None and epoch != self._relay_epoch:
                return
            await self._apply_profile_locked(cfg)

    async def apply_presentation(self, flags=None):
        """Update live public prefixes without checking or restarting either route."""
        async with self._profile_lock:
            if flags is None:
                # The window already saved its latest intent. A delayed request must not restore an old click.
                flags = _presentation_flags(self.cfg.public_settings.copy())
            else:
                self.cfg.public_settings.update(flags)
            if self._active_cfg:
                self._active_cfg.public_settings.update(flags)
            self._set_live_presentation(flags)
            resume = self.supervisor.value.get('resume_route', {}).get('cfg', {})
            if resume.get('public_settings'):
                resume['public_settings'].update(flags)
                await self._persist_resume(self.supervisor.value.get('was_running', False))

    def _set_live_presentation(self, flags):
        """Apply the newest formatting at admission while preserving route generations and queues."""
        self.public_bridge.settings = replace(self.public_bridge.settings, **flags)
        if self.mesh:
            self.mesh.presentation = replace(self.mesh.presentation, **flags)

    async def _apply_profile_locked(self, cfg):
        """Apply profile locked for Desktop Session."""
        if not self._relay_running or not self._radio_ready or self._closing:
            return
        from bridge_preferences import private_chat
        if cfg.private_enabled and (cfg.bridge_kind != 'private' or not cfg.private_peer or private_chat(cfg.chat_target) is None):
            cfg.private_enabled = False
            self._public_log('Private', 'endpoints_unavailable', '', -1)
        epoch = self._relay_epoch
        previous = self._active_cfg
        mesh, ble = self.mesh, self.ble
        route_changed = self._route_signature(cfg) != self._route_signature(previous)
        if route_changed and cfg.transport != previous.transport:
            await self._end_relay(notify=False)
            if self._closing or epoch != self._relay_epoch:
                return
            cfg.public_settings.update(_presentation_flags(self.cfg.public_settings))
            for name in (*RELAY_PROFILE_FIELDS, 'radio_expectation'):
                setattr(self.cfg, name, getattr(cfg, name))
            self._relay_requested = True
            await self._begin_relay()
            return
        policy = bridge.SyncPolicy(cfg.sync_direction, cfg.sync_mode, cfg.sync_interval)
        if route_changed or cfg.private_enabled != previous.private_enabled or policy != ble.sync_policy:
            # Keep the previous ownership intact while revoking admission and pending writes.
            mesh.private_mode_enabled = False
        if cfg.private_enabled and not previous.private_enabled:
            from private_route import public_key
            if public_key(mesh.interface, cfg.chat_target['node']) is None:
                cfg.private_enabled = False
                self._public_log('Private', 'PKI_unavailable', '', -1)
        if cfg.radio_expectation:
            from bridge_supervision import radio_snapshot, validate_profile
            state = await asyncio.to_thread(radio_snapshot, mesh.interface)
            if epoch != self._relay_epoch or self.mesh is not mesh or self._closing:
                return
            validate_profile(state, cfg.radio_expectation, cfg.private_enabled, bool(cfg.public_settings.get('enabled')))
        cfg.public_settings.update(_presentation_flags(self.cfg.public_settings))
        if cfg.public_settings != previous.public_settings:
            from public_bridge import PublicChannelConsentRequired
            try:
                await self.public_bridge.configure(cfg.public_settings)
            except PublicChannelConsentRequired:
                cfg.public_settings['enabled'] = False
                self._emit(self.event, ev.LogEvent(tr('Confirm forwarding on this open or factory-key channel.'), ev.Level.ERROR))
        if epoch != self._relay_epoch or self.mesh is not mesh or self._closing:
            return
        if route_changed:
            self._freeze_relay_buffer(mesh)
            ble.history_bitchat.clear()
            mesh.history_lora.clear()
            mesh.pending_texts.clear()
            mesh._route_token = object()
            mesh.set_chat_target(cfg.chat_target)
            mesh._private_key = None
            ble.bound_peer = ble.target_peer = None
            if cfg.bitchat_peer:
                ble.bind_peer(cfg.bitchat_peer, cfg.bitchat_nickname, cfg.bitchat_fingerprint, cfg.bitchat_key)
            self._restore_relay_buffer(mesh, cfg)
        mesh.private_source = ble.relay_source = cfg.private_source
        from public_bridge import PublicSettings
        mesh.presentation = PublicSettings.read(cfg.public_settings)
        ble.set_forward_mode('custom')
        ble.bitchat_sources = {cfg.private_peer}
        if policy != ble.sync_policy:
            for entry in list(self._outbox):
                if entry.get('relay'):
                    entry['relay'].pop('queued_client', None)
                    self._outbox.remove(entry)
            ble.configure_sync(policy)
        self._active_cfg = cfg
        flags = _presentation_flags(self.cfg.public_settings)
        cfg.public_settings.update(flags)
        self._set_live_presentation(flags)
        mesh.private_mode_enabled = cfg.private_enabled and epoch == self._relay_epoch and self._radio_ready
        await self._persist_resume(bool(cfg.private_enabled or cfg.public_settings.get('enabled')), cfg, epoch)

    async def _end_relay(self, notify=True):
        """End relay for Desktop Session."""
        self._radio_ready = False
        self.public_bridge.stop()
        if self._public_callback:
            from pubsub import pub
            pub.unsubscribe(self._public_callback, 'meshtastic.receive')
            self._public_callback = None
        was_running = self.alive
        self._relay_requested = self._relay_running = False
        if self.mesh:
            self.mesh._stopping = True
        if self.ble:
            self.ble.meshtastic = None
        for task in self._relay_tasks:
            task.cancel()
        await asyncio.gather(*self._relay_tasks, return_exceptions=True)
        self._relay_tasks.clear()
        mesh, self.mesh = self.mesh, None
        if mesh and self._active_cfg:
            self._freeze_relay_buffer(mesh)
        if mesh:
            await _quiet(asyncio.to_thread(mesh.stop), 'radio stop')
            mesh.history_lora.clear()
            mesh.pending_texts.clear()
        if self.ble:
            self.ble.history_bitchat.clear()
            self.ble.bound_peer = self.ble.target_peer = None
            self.ble.public_relay_enabled = True
            self.ble.private_delivery_callback = None
        if self._awake:
            self._awake.__exit__(None, None, None)
            self._awake = None
        if notify and was_running:
            self._emit(self.stopped, self._error)

    def request_stop(self):
        """Request relay shutdown on its owning event loop without blocking Qt."""
        self._resume_pending = False
        self.supervisor.value['was_running'] = False
        self._radio_ready = False
        self.public_bridge.stop()
        if self.mesh:
            self.mesh.private_mode_enabled = False
        self._relay_epoch += 1
        self._relay_requested = False
        if self.loop and self.loop.is_running():
            self.call(self._complete_requested_stop, self._relay_epoch)
        else:
            if self.cfg.config_path and not self.cfg.privacy_mode:
                try:
                    config = bridge.load_config(self.cfg.config_path)
                    config['autonomy'] = copy.deepcopy(self.supervisor.value)
                    bridge.save_config(self.cfg.config_path, config)
                    self.cfg.autonomy = copy.deepcopy(self.supervisor.value)
                except Exception:
                    self._emit(self.event, ev.LogEvent('Unable to save stopped bridge intent.', ev.Level.ERROR))
            self._emit(self.stopped, '')

    async def _complete_requested_stop(self, epoch):
        """Acknowledge Stop even when the radio failed and only saved intent remained."""
        async with self._profile_lock:
            await self._end_relay(notify=False)
            if epoch != self._relay_epoch or self._closing:
                return
            try:
                await self._persist_resume(False)
            except Exception:
                self._emit(self.event, ev.LogEvent('Unable to save stopped bridge intent.', ev.Level.ERROR))
            self._emit(self.stopped, '')

    async def _stop_client_profile(self):
        """Stop client profile for Desktop Session."""
        self.public_bridge.stop()
        if not self._discard_events and not self.cfg.privacy_mode:
            await _quiet(asyncio.to_thread(self.public_bridge._save_seen), 'public duplicate state')
        self.public_bridge.storage = self.public_bridge.storage_profile = None
        self.public_bridge.queues.clear()
        self.public_bridge.seen.clear()
        self.public_bridge.notices.clear()
        for task in list(self._network_checks):
            task.cancel()
        await asyncio.gather(*list(self._network_checks), return_exceptions=True)
        await _quiet(self._updater.stop(), 'Tor updater stop')
        if self._internet:
            await _quiet(self._internet.close(), 'internet stop')
            self._internet = None
        await _quiet(self._tor.stop(), 'Tor stop')
        self._updater.release_assets()
        if not self._discard_events:
            await self._save_public_history()
        if self._private_ingress:
            self._private_ingress.close()
        if self._peripheral:
            await self._peripheral.stop()
            self._peripheral = None
        for task in self._client_tasks:
            task.cancel()
        await asyncio.gather(*self._client_tasks, return_exceptions=True)
        self._client_tasks.clear()
        self._private_ingress = None
        if self.ble:
            await self.ble.stop()
            for name in ('peer_keys', 'peer_noise_keys', 'peer_nicknames', 'peer_aliases',
                         'peer_fingerprints', 'peer_ids', 'advertised_peers', '_known_addresses'):
                getattr(self.ble, name).clear()
            self.ble.history_bitchat.clear()
            self.ble.nickname = ''
            self.ble.noise_private = self.ble.noise_public = b''
            self.ble.signing_key = None
            self.ble.signing_pub = self.ble.my_id = b''
        if self._noise:
            self._noise.clear()
        self._records.clear()
        self._advertisements.clear()
        self._outbox.clear()
        self._private_seen.clear()
        self._relay_buffers.clear()
        self._sent_private.clear()
        self._pending_private.clear()
        self._active_cfg = None
        with self._history_lock:
            self._history.clear()
        self._last_client_state = None
        self._last_internet_stats = {}
        self._verification = VerificationSessions()

    async def wipe(self):
        """Terminal privacy operation: no new identity, advertising or restart."""
        self._closing = True
        self._discard_events = True
        self._relay_requested = False
        self._relay_epoch += 1
        self.generation += 1
        async with self._profile_lock:
            await self._end_relay(notify=False)
            await self._stop_client_profile()
            bridge._ANNOUNCE_MEMORY.clear()
            bridge._PROBE_IDENTITY.clear()
            self._nickname = ''
            self.cfg.name = ''
            self.cfg.relay_blocklist = []
            self.cfg.relay_radio_blocks = []
            self.cfg.client_identity = None
            self._preferences = AppPreferences()
            self.cfg.app_preferences = self._preferences.values()
            self.cfg.internet_settings = {}
            self.cfg.contact_book.clear()
            self.cfg.internet_contacts.clear()
            self.cfg.saved_choices.clear()
            self.cfg.transport = self.cfg.chat_target = None
            self.cfg.bitchat_peer = self.cfg.bitchat_target = None
            if self._all_stop:
                self._all_stop.set()

    async def enter_memory_only(self):
        """A deliberate mode change creates a fresh in-memory client session."""
        self._relay_epoch += 1
        async with self._profile_lock:
            self._discard_events = True
            try:
                await self._end_relay(notify=False)
                await self._stop_client_profile()
                if self._closing:
                    return
                bridge.wipe_sensitive_memory()
                self.generation += 1
                self.cfg.privacy_mode = True
                self.cfg.config_path = None
                self.cfg.saved_choices.clear()
                self.cfg.contact_book.clear()
                self.cfg.internet_contacts.clear()
                self.cfg.relay_blocklist.clear()
                self.cfg.internet_settings = {}
                self._nickname = random_nickname(self._nickname)
                self.cfg.name = self._nickname
                self.cfg.client_identity = ClientIdentity.generate()
                self.cfg.transport = self.cfg.chat_target = None
                self.cfg.bitchat_peer = self.cfg.bitchat_target = None
                self._preferences = self._preferences.memory_only()
                self.cfg.app_preferences = self._preferences.values()
            finally:
                self._discard_events = self._closing
            if not self._closing:
                await self._start_client_profile()

    def identity_snapshot(self):
        """Return public identity fields for the Settings view."""
        identity = self.cfg.client_identity
        if identity is None:
            return {}
        from location_channels import keys_for
        return dict(nickname=self._nickname, peer=identity.peer, fingerprint=identity.fingerprint,
                    npub=keys_for(identity).public_key().to_bech32())

    def _internet_event(self, kind, values):
        """Cache internet status and marshal its event across the Qt boundary."""
        if kind == 'state':
            self._last_internet_state = dict(values)
        if kind == 'tor':
            self._last_tor_state = dict(values)
            if values.get('fallback'):
                self._updater._publish(status='fallback')
        if kind == 'tor_update':
            self._last_tor_update = dict(values)
        if kind == 'stats':
            self._last_internet_stats = dict(values)
        if kind == 'message':
            if self.cfg.privacy_mode and values.get('timestamp', 0) < time.time() - 900:
                return
            values = dict(values, sealed=bridge.seal_text(values['text']))
            del values['text']
        self._emit(self.event, ev.InternetEvent(kind, values))

    def _expire_memory_history(self):
        """Expire memory history for Desktop Session."""
        before = time.time() - 900
        with self._history_lock:
            self._history.expire_before(before)
        histories = []
        if self.ble:
            histories.append(self.ble.history_bitchat)
        if self.mesh:
            histories.extend((self.mesh.history_lora, self.mesh.pending_texts))
        for buffer in self._relay_buffers.values():
            histories.extend(buffer.get(key, []) for key in ('bitchat', 'lora', 'radio_queue'))
            queue = buffer.get('client_queue', [])
            queue[:] = [entry for entry in queue if time.monotonic() - entry.get('created', 0) < 900]
        for history in histories:
            kept = [entry for entry in history if entry.get('ts', entry.get('queued_at', 0)) >= before]
            history.clear()
            history.extend(kept)
        self._emit(self.event, ev.HistoryExpiredEvent(before))

    async def configure_internet(self, values):
        """Apply relay settings without implicitly starting a Tor process."""
        from internet_settings import InternetSettings
        updated = InternetSettings.from_config(values)
        if self.cfg.privacy_mode and updated.tor and updated.embedded_tor:
            raise ValueError('Embedded Tor requires a saved session')
        previous = self._internet.settings
        old_options, new_options = previous.tor_options, updated.tor_options
        changed = ((old_options.transport, old_options.bridges, old_options.exit_country)
                   != (new_options.transport, new_options.bridges, new_options.exit_country))
        tor_state = self._tor.snapshot()
        if (tor_state['running'] or tor_state.get('status') in ('starting', 'connecting')) and (
                changed or not updated.tor or not updated.embedded_tor):
            await self._internet.close()
            await self._tor.stop()
            self._updater.release_assets()
        await self._internet.configure(values)
        self.cfg.internet_settings = values

    async def start_tor(self):
        """Start the applied embedded-Tor configuration only on a user action."""
        from internet_settings import InternetSettings
        settings = InternetSettings.from_config(self.cfg.internet_settings)
        if self._closing or self.cfg.privacy_mode or not settings.tor or not settings.embedded_tor:
            raise ValueError('Embedded Tor is not enabled for this saved session')
        generation = self.generation
        if self._internet:
            await self._internet.close()
        await self._tor.start(settings.tor_options.values())
        if self._closing or generation != self.generation:
            await self._tor.stop()
            self._updater.release_assets()
            return
        if self._internet:
            await self._internet.configure(self.cfg.internet_settings)

    async def stop_tor(self):
        """Stop owned Tor relay traffic without falling back to direct sockets."""
        from internet_settings import InternetSettings
        settings = InternetSettings.from_config(self.cfg.internet_settings)
        if self._internet and settings.tor and settings.embedded_tor:
            await self._internet.close()
        await self._tor.stop()
        self._updater.release_assets()
        if self._internet and settings.tor and settings.embedded_tor:
            await self._internet.configure(self.cfg.internet_settings)

    async def new_tor_circuit(self):
        """Reconnect relay sockets after an explicitly requested NEWNYM signal."""
        await self._tor.new_circuit()
        if self._internet:
            await self._internet.configure(self.cfg.internet_settings)

    def _network_proxy(self, route):
        """Resolve the selected route without permitting implicit direct fallback."""
        from internet_settings import InternetSettings
        if route == 'direct':
            return None
        if route != 'tor':
            raise ValueError('Invalid network-check route')
        settings = InternetSettings.from_config(self.cfg.internet_settings)
        if settings.embedded_tor:
            if self._tor.snapshot()['status'] != 'ready' or not self._tor.proxy:
                raise ValueError('Tor is not connected')
            return self._tor.proxy
        return settings.proxy

    async def check_network(self, route='tor'):
        """Run an explicitly selected pair of HTTPS checks outside LoRa routing."""
        if self._closing or self._discard_events:
            return
        import network_probe
        task = asyncio.current_task()
        self._network_checks.add(task)
        try:
            result = await network_probe.reachability(self._network_proxy(route))
            self._internet_event('network_check', dict(result, route=route))
            return result
        finally:
            self._network_checks.discard(task)

    async def update_tor(self):
        """Update component files without starting Tor or touching the radio."""
        from internet_settings import InternetSettings
        if self._closing or self._discard_events or self.cfg.privacy_mode:
            raise ValueError('Tor updates are unavailable for this session')
        settings = InternetSettings.from_config(self.cfg.internet_settings)
        proxy = self._network_proxy('tor') if settings.tor else None
        return await self._updater.check(proxy)

    async def _tor_update_loop(self):
        """Check opt-in internet sessions periodically; never start the daemon."""
        from internet_settings import InternetSettings
        next_check = 0.0
        while not self._closing:
            await asyncio.sleep(30)
            settings = InternetSettings.from_config(self.cfg.internet_settings)
            allowed = (not self.cfg.privacy_mode and not self._discard_events and settings.tor_options.auto_update
                       and (settings.enabled or self._tor.snapshot()['status'] == 'ready'))
            if not allowed or time.monotonic() < next_check:
                continue
            if settings.tor and settings.embedded_tor and self._tor.snapshot()['status'] != 'ready':
                continue
            try:
                await self.update_tor()
            except Exception:
                next_check = time.monotonic() + 600
            else:
                next_check = time.monotonic() + 86400

    async def join_location(self, cell):
        """Join the requested location cell through the independent internet client."""
        await self._internet.join(cell)

    async def leave_location(self):
        """Leave the location channel without stopping Bluetooth or the radio bridge."""
        await self._internet.leave()

    async def send_location(self, cell, sealed):
        """Bind a desktop draft to the location cell selected when submitted."""
        await self._internet.send(bridge.open_text(sealed), expected_cell=cell)

    async def _receive_internet_private(self, peer, payload, *, sent_at=None):
        """Keep administrator text separate unless this exact confirmed Tor source is selected."""
        if self._closing or self._discard_events:
            return
        contact = self.cfg.internet_contacts.get(peer)
        key = unique_contact_key(self.cfg.internet_contacts, peer)
        if not key:
            return
        message = read_private_text(payload)
        if message:
            message_id, text = message
            control = await self._receive_favorite(peer, text, message_id, sent_at=sent_at)
            if control is False:
                return None
            with self._history_lock:
                duplicate = (peer, message_id) in self._private_seen or any(item.message_id == message_id and not item.outgoing
                                for item in self._history.conversation(peer))
            if control is None and not duplicate:
                self._private_seen.append((peer, message_id))
                self._receive_chat(peer, contact.get('nickname') or '@' + peer[:8], text, True, message_id=message_id)
                from tor_bridge import contact_token
                token = contact_token(peer, contact)
                if token and self._tor_source_valid(token):
                    cfg = self._active_cfg
                    if (self._private_route_active()
                            and cfg.private_peer == peer and cfg.private_source == token
                            and not self.ble.bridge_blocked(peer)):
                        self.ble._buffer_text(text, contact.get('nickname') or '@' + peer[:8], peer, False)
                    if self.public_bridge.active and self.public_bridge.settings.source == token:
                        self.public_bridge.chat(message_id, peer, contact.get('nickname', ''), text, source=token)
            return self.ble.build_private_packet(0x11, b'\x03' + message_id.encode('utf-8'), peer)
        elif payload and payload[0] in (2, 3):
            self._receive_private_receipt(peer, payload, key)

    async def _receive_favorite(self, peer, text, message_id, *, sent_at=None):
        """Consume permission controls, withholding a receipt if protected storage fails."""
        control = favorite_control(text)
        if control is None:
            return None
        requested, proposed_key = control
        if requested is None or (requested and not proposed_key):
            return True
        async with self._favorite_lock:
            contact = self.cfg.internet_contacts.get(peer)
            key = unique_contact_key(self.cfg.internet_contacts, peer)
            if not key or self._closing or self._discard_events:
                return True
            allowed = requested and proposed_key == key
            previous_at, was_revoked = favorite_order(contact)
            control_id = hashlib.sha256(message_id.encode('utf-8')).hexdigest()
            same_event = contact.get('favorite_control_id') == control_id
            if (peer, message_id) in self._private_seen:
                return True
            if sent_at is None:
                stamp = previous_at if same_event else max(time.time_ns(), previous_at + 1)
            else:
                stamp = sent_at * 1_000_000_000
                cutoff = previous_at or (self._favorite_session_at if was_revoked else 0)
                if stamp < cutoff or (stamp == cutoff and allowed and was_revoked):
                    return True
            if same_event and allowed:
                return True
            state = dict(peer_favorite=allowed, favorite_control_at=stamp, favorite_control_id=control_id)
            if not allowed:
                contact.update(state)
            path = self.cfg.config_path
            if path and not self.cfg.privacy_mode:
                try:
                    saved = await asyncio.to_thread(save_favorite_state, path, peer, dict(contact, **state))
                except (OSError, ValueError, bridge.secure_config.ConfigError):
                    saved = False
                if (self._closing or self._discard_events or self.cfg.config_path != path
                        or self.cfg.internet_contacts.get(peer) is not contact):
                    return False
                if not saved:
                    contact['peer_favorite'] = False
                    self._emit(self.event, ev.LogEvent('Unable to save contact permission.', ev.Level.ERROR))
                    return False
            contact.update(state)
            self._private_seen.append((peer, message_id))
            self._emit(self.event, ev.VerificationEvent(peer, 'favorite'))
        return True

    async def _announce_internet_contact(self, peer):
        """Share our Nostr key using Android's favorite control after explicit verification."""
        from tor_bridge import contact_token
        contact = self.cfg.internet_contacts.get(peer)
        if not unique_contact_key(self.cfg.internet_contacts, peer) or not self._noise or not self._noise.ready(peer):
            return
        identity = self.cfg.client_identity
        if not identity:
            return
        token = (identity.peer, contact_token(peer, contact))
        if not token[1] or self._favorite_announcements.get(peer) == token:
            return
        from location_channels import keys_for
        _, payload = private_text('[FAVORITED]:' + keys_for(identity).public_key().to_bech32())
        try:
            if await self._send_private_control(peer, payload):
                self._favorite_announcements[peer] = token
        except (SessionUnavailable, OSError, ValueError):
            log.debug('Internet contact key exchange deferred')

    def _matches_contact_removal(self, shown, cutoff):
        """Revalidate the exact saved or previously discovered identity."""
        from contact_retention import older_contact
        peer = shown['key']
        record = self.cfg.contact_book.get(peer)
        if cutoff is not None:
            if (not record or record.get('added_at') != shown.get('added_at')
                    or not older_contact(record.get('added_at'), cutoff)):
                return False
        elif record is None and shown.get('discovered'):
            record = self._records.get(peer)
            if record is None:
                record = next((row for row in self.cfg.saved_choices.get('known_phones', ())
                               if row.get('peer') == peer), None)
        key = record.get('signing_pub') if record else None
        actual = key.hex() if isinstance(key, bytes) else ''
        return record is not None and actual == shown['signing_key']

    def _forget_local_contacts(self, selected, cutoff):
        """Remove only the reviewed contact identities, their saved choices and relay work."""
        if self._closing or self._discard_events:
            raise ValueError('Client closed')
        deleted = set()
        for shown in selected:
            peer = shown['key']
            if peer in deleted or not self._matches_contact_removal(shown, cutoff):
                continue
            self.public_bridge.retire_blocked()
            saved = self.cfg.contact_book.pop(peer, None)
            if saved is not None:
                self.cfg.relay_blocklist = [row for row in self.cfg.relay_blocklist if row.get('peer') != peer]
                self._apply_blocklist(self.cfg.relay_blocklist)
                self.cfg.internet_contacts.pop(peer, None)
                self._favorite_announcements.pop(peer, None)
                self._verification.pending.pop(peer, None)
                for entry in list(self._outbox):
                    if entry.get('peer') == peer:
                        self._discard_outbox(entry)
            self._records.pop(peer, None)
            if self.cfg.bitchat_peer == peer:
                self.cfg.bitchat_peer = self.cfg.bitchat_target = self.cfg.bitchat_key = None
            deleted.add(peer)
        if deleted:
            choices = self.cfg.saved_choices
            choices['known_phones'] = [row for row in choices.get('known_phones', ()) if row.get('peer') not in deleted]
            choices['confirmed_phones'] = {identity for identity in choices.get('confirmed_phones', ())
                                           if identity and identity[0] not in deleted}
            if (choices.get('phone') or {}).get('peer') in deleted:
                choices.update(phone=None, phone_confirmed=False)
            self._forget_contact_resume(deleted)
        return dict(deleted=sorted(deleted), failed=len(selected) - len(deleted))

    def _forget_contact_resume(self, deleted):
        """Prevent saved auto-start from reintroducing a removed source."""
        value = copy.deepcopy(self.supervisor.value)
        cfg = value.get('resume_route', {}).get('cfg', {})
        changed = False
        if cfg.get('private_peer') in deleted or cfg.get('bitchat_peer') in deleted:
            cfg.update(private_enabled=False, private_peer='', private_source='ble',
                       bitchat_peer=None, bitchat_key=None, bitchat_nickname='', bitchat_fingerprint='')
            changed = True
        for settings in (self.cfg.public_settings, cfg.get('public_settings') or {}):
            source = settings.get('source', '')
            if source.startswith('tor:') and source.split(':', 2)[1] in deleted:
                settings.update(enabled=False, source='')
                self.public_bridge.stop()
                changed = True
        if changed:
            if not cfg.get('private_enabled') and not (cfg.get('public_settings') or {}).get('enabled'):
                value['was_running'] = False
                self._resume_pending = False
            self.cfg.autonomy = value
            self.supervisor.configure(value)

    def forget_contacts_offline(self, selected, cutoff=None):
        """Remove contact data while there is no client thread or active transport."""
        if self.client_alive:
            raise ValueError('Client is starting')
        return self._forget_local_contacts(selected, cutoff)

    async def forget_contacts(self, selected, cutoff=None):
        """Remove a confirmed selection on the client loop independently of phone presence."""
        async with self._profile_lock:
            candidates = {row['key'] for row in selected if self._matches_contact_removal(row, cutoff)}
            if self.ble and candidates.intersection((self.ble.bound_peer, self.cfg.bitchat_peer)):
                self._relay_epoch += 1
                await self._end_relay()
            return self._forget_local_contacts(selected, cutoff)

    async def forget_contact(self, peer, signing_key):
        """Remove an exact saved identity for callers using the single-contact API."""
        result = await self.forget_contacts([dict(key=peer, signing_key=signing_key)])
        if not result['deleted']:
            raise ValueError('Contact identity changed')
        return True

    async def verify_contact(self, url):
        """Verify contact for Desktop Session."""
        peer = self._verification.begin(url)
        if peer == self.cfg.client_identity.peer:
            self._verification.pending.pop(peer, None)
            raise ValueError('Cannot verify this client against itself')
        self._emit(self.event, ev.VerificationEvent(peer, 'pending'))
        await self._send_verification_challenge(peer)
        return peer

    async def _send_verification_challenge(self, peer):
        """Send verification challenge for Desktop Session."""
        pending = self._verification.pending.get(peer)
        if not pending or pending.deadline < time.monotonic():
            self._verification.pending.pop(peer, None)
            self._emit(self.event, ev.VerificationEvent(peer, 'expired'))
            return
        if not self._noise.ready(peer):
            first = self._noise.start(peer)
            if first:
                await self.ble._broadcast_packet(self.ble.build_private_packet(0x10, first, peer))
            return
        payload = self._verification.challenge(peer)
        if payload:
            try:
                sent = await self._send_private_control(peer, payload)
            except Exception:
                sent = False
                log.debug('Verification challenge send failed')
            if not sent and self._verification.pending.get(peer) is pending:
                pending.sent = False

    def _update_awake(self):
        """Update awake for Desktop Session."""
        wanted = self._preferences.stay_awake and self._relay_running and on_ac_power()
        if wanted and self._awake is None:
            self._awake = SystemAwake()
            self._awake.__enter__()
        elif not wanted and self._awake is not None:
            self._awake.__exit__(None, None, None)
            self._awake = None

    async def apply_preferences(self, values):
        """Apply preferences for Desktop Session."""
        self._preferences = AppPreferences.from_config(values)
        if self.cfg.privacy_mode:
            self._preferences = self._preferences.memory_only()
        self.cfg.app_preferences = self._preferences.values()
        self._update_awake()
        if not self._preferences.save_public_history:
            async with self._history_io_lock:
                public_history.clear(self.cfg.config_path)
        else:
            self._history_dirty = True
            await self._save_public_history()

    async def apply_settings(self, preferences, internet, generation=None):
        """Apply settings for Desktop Session."""
        async with self._profile_lock:
            if self._closing or generation is not None and generation != self.generation:
                return False
            if self._preferences != AppPreferences.from_config(preferences):
                await self.apply_preferences(preferences)
            from internet_settings import InternetSettings
            if self._internet.settings != InternetSettings.from_config(internet):
                await self.configure_internet(internet)
            return True

    async def _save_public_history(self):
        """Save public history for Desktop Session."""
        async with self._history_io_lock:
            if not self._preferences.save_public_history or not self._history_dirty:
                return
            self._history_dirty = False
            operation = asyncio.create_task(asyncio.to_thread(public_history.save, self.cfg.config_path,
                                                              self.chat_snapshot(), bridge.open_text))
            try:
                await asyncio.shield(operation)
            except asyncio.CancelledError:
                # A worker cannot be cancelled while replacing the file. Wait
                # before Wipe is allowed to delete the old profile's history.
                await operation
                raise
            except (OSError, ValueError, bridge.secure_config.ConfigError):
                self._history_dirty = True
                log.warning('Protected public history could not be saved')
            finally:
                self._history_saved_at = time.monotonic()

    def _public_author_blocked(self, author):
        """Resolve radio IDs separately from verified Bitchat participant identities."""
        radio_blocks = self.cfg.relay_radio_blocks
        if not author:
            return bool(radio_blocks)
        if author.startswith('!'):
            return author in radio_blocks
        return (self.ble.bridge_blocked(author) if self.ble else
                any(row['peer'] == author for row in self.cfg.relay_blocklist))

    def update_relay_blocks(self, entries=None, node=None, blocked=None):
        """Commit the requested block on the worker before acknowledging the change."""
        from public_bridge import normalize_radio_blocks
        if self._closing or self._discard_events:
            raise ValueError('Client closed')
        self.public_bridge.retire_blocked()
        policy = bridge.RelayBlocklist(self.cfg.relay_blocklist if entries is None else entries)
        radio = set(self.cfg.relay_radio_blocks)
        if node is not None:
            if type(blocked) is not bool or normalize_radio_blocks([node]) != [node]:
                raise ValueError('Invalid Meshtastic forwarding block')
            radio.add(node) if blocked else radio.discard(node)
        radio = normalize_radio_blocks(list(radio))
        if self.cfg.config_path and not self.cfg.privacy_mode:
            values = bridge.load_config(self.cfg.config_path)
            values.update(relay_blocklist=policy.entries(), relay_radio_blocks=radio,
                          contact_book=self.cfg.contact_book)
            bridge.save_config(self.cfg.config_path, values)
        self.cfg.relay_radio_blocks = radio
        self._apply_blocklist(policy.entries())
        return True

    def _apply_blocklist(self, entries):
        """Apply participant policy and retire previously admitted public queue entries."""
        self.cfg.relay_blocklist = entries
        if self.ble:
            self.ble.relay_blocklist = bridge.RelayBlocklist(entries)
            # Discard blocked relay inputs across active and frozen routes.
            histories = [self.ble.history_bitchat]
            histories.extend(buffer['bitchat'] for buffer in self._relay_buffers.values())
            for history in histories:
                kept = [entry for entry in history if not self.ble.bridge_blocked(entry.get('peer'))]
                history.clear()
                history.extend(kept)
        self.public_bridge.retire_blocked()

    async def _queue_chat(self, sealed, peer=None, generation=None):
        """Queue chat for Desktop Session."""
        if (self._discard_events or self._closing or generation is not None and generation != self.generation):
            raise ValueError('Client identity changed; the message was not queued')
        text = bridge.open_text(sealed)
        if not text.strip() or len(text.encode('utf-8')) > 255:
            raise ValueError(tr('A message must contain 1–255 UTF-8 bytes.'))
        if len(self._outbox) >= 1000 or (peer and len(self._pending_private) >= 1000):
            raise ValueError(tr('The message queue is full.'))
        if peer and peer not in self._records:
            raise ValueError(tr('Choose a known Bitchat peer.'))
        message_id = str(uuid.uuid4())
        entry = dict(id=message_id, sealed=sealed, peer=peer, at=time.monotonic())
        self._outbox.append(entry)
        if peer:
            entry['internet_key'] = unique_contact_key(self.cfg.internet_contacts, peer)
            self._pending_private[message_id] = entry
        self._receive_chat(peer or '', self.ble.nickname, text, bool(peer), outgoing=True,
                           message_id=message_id, status='pending')
        return message_id

    def send_chat(self, sealed, peer=None):
        """Send chat for Desktop Session."""
        return self.call(self._queue_chat, sealed, peer, self.generation)

    async def _send_private_control(self, peer, plaintext):
        """Send private control for Desktop Session."""
        encrypted = self._noise.encrypt(peer, plaintext)
        return await self.ble._broadcast_packet(self.ble.build_private_packet(0x11, encrypted, peer))

    async def _queue_private_relay(self, entry):
        """Queue private relay for Desktop Session."""
        owner = entry.get('route_owner')
        if (not self._private_route_active() or not self.ble.sync_policy.to_bitchat or entry.get('delivered')
                or owner is not None and (self.mesh is None or owner != self.mesh._route_token)):
            return False
        if self.ble.bridge_blocked(self._active_cfg.private_peer):
            return False
        if entry.get('queued_client') or len(self._outbox) >= 1000 or len(self._pending_private) >= 1000:
            return False
        peer = self._active_cfg.private_peer
        from message_attribution import radio_text
        text = radio_text(bridge.open_text(entry.get('sealed')))
        if not text.strip():
            return False
        # Keep the original sealed item pending rather than silently losing text.
        if len(text.encode('utf-8')) > 255:
            self._emit(self.event, ev.LogEvent(tr('Private message exceeds 255 UTF-8 bytes; it remains buffered.'), ev.Level.ERROR))
            return False
        entry['queued_client'] = True
        message_id = entry.setdefault('client_message_id', str(uuid.uuid4()))
        pending = dict(id=message_id, sealed=bridge.seal_text(text), peer=peer,
                       at=time.monotonic(), relay=entry,
                       source=getattr(self._active_cfg, 'private_source', 'ble'))
        self._outbox.append(pending)
        self._pending_private[message_id] = pending
        with self._history_lock:
            visible = any(event.message_id == message_id and event.outgoing
                          for event in self._history.conversation(peer))
        if not visible:
            self._receive_chat(peer, self.ble.nickname, text, True, outgoing=True,
                               message_id=message_id, status='pending')
        else:
            self._chat_status(message_id, peer, 'pending')
        return True

    async def _receive_noise(self, peer, kind, payload, generation):
        """Receive noise for Desktop Session."""
        if generation != self.generation or self._discard_events or self._closing:
            return
        try:
            if kind == 0x10:
                response = self._noise.handshake(peer, payload, self.ble.peer_noise_keys.get(peer))
                if response:
                    await self.ble._broadcast_packet(self.ble.build_private_packet(0x10, response, peer))
                if self._noise.ready(peer):
                    self._records.setdefault(peer, dict(peer=peer, nickname='@' + peer[:8], verified=True))
                    for entry in self._outbox:
                        if entry['peer'] == peer:
                            entry['next_attempt'] = 0
                return
            plaintext = self._noise.decrypt(peer, payload)
            if plaintext and plaintext[0] == 0x10:
                response = self._verification.answer(peer, plaintext[1:], self.cfg.client_identity)
                if response:
                    await self._send_private_control(peer, response)
                return
            if plaintext and plaintext[0] == 0x11:
                pending = self._verification.pending.get(peer)
                if self._verification.complete(peer, plaintext[1:]):
                    values = pending.values
                    verified = dict(nickname=values['nick'], signing_pub=bytes.fromhex(values['sign']),
                                    noise_pub=bytes.fromhex(values['noise']))
                    self._records.setdefault(peer, {}).update(verified, peer=peer, verified=True, nickname_known=True)
                    key = private_contact_key(values)
                    if contact_key_is_unique(self.cfg.internet_contacts, peer, key):
                        import nostr_sdk as ns
                        npub = ns.PublicKey.parse(key).to_bech32()
                        previous = self.cfg.internet_contacts.get(peer)
                        contact = dict(verified, npub=npub, added_at=previous.get('added_at') if previous else time.time())
                        if (previous and private_contact_key(previous) == key
                                and previous.get('signing_pub') == verified['signing_pub']
                                and previous.get('noise_pub') in (None, verified['noise_pub'])):
                            contact.update({field: previous[field] for field in FAVORITE_FIELDS if field in previous})
                        self.cfg.internet_contacts[peer] = contact
                        if len(self.cfg.internet_contacts) > 64:
                            self.cfg.internet_contacts.pop(next(iter(self.cfg.internet_contacts)))
                    self._emit(self.event, ev.VerificationEvent(peer, 'verified'))
                    await self._announce_internet_contact(peer)
                return
            message = read_private_text(plaintext)
            if message:
                message_id, text = message
                control = await self._receive_favorite(peer, text, message_id)
                if control is False:
                    return
                with self._history_lock:
                    already_visible = any(event.message_id == message_id and not event.outgoing
                                          for event in self._history.conversation(peer))
                if control is None and (peer, message_id) not in self._private_seen and not already_visible:
                    self._private_seen.append((peer, message_id))
                    name = self._records.get(peer, {}).get('nickname') or '@' + peer[:8]
                    self._receive_chat(peer, name, text, True, message_id=message_id, generation=generation)
                    cfg = self._active_cfg
                    if (self._private_route_active()
                            and peer == cfg.private_peer and getattr(cfg, 'private_source', 'ble') == 'ble'):
                        # Private text is literal; /c and /dm must never override this route.
                        self.ble._buffer_text(text, self.ble._clean_name(name) or '@' + peer[:8], peer, False)
                await self._send_private_control(peer, b'\x03' + message_id.encode('utf-8'))
            elif plaintext and plaintext[0] in (2, 3):
                self._receive_private_receipt(peer, plaintext, 'ble')
        except SessionUnavailable:
            first = self._noise.start(peer)
            if first:
                await self.ble._broadcast_packet(self.ble.build_private_packet(0x10, first, peer))
        except Exception:
            log.debug('Private packet rejected for peer %s', peer[:8])

    def _remove_outbox(self, entry):
        """Remove outbox for Desktop Session."""
        with contextlib.suppress(ValueError):
            self._outbox.remove(entry)

    def _discard_outbox(self, entry):
        """Discard outbox for Desktop Session."""
        entry['expired'] = True
        self._remove_outbox(entry)
        if self._pending_private.get(entry['id']) is entry:
            self._pending_private.pop(entry['id'])
        if entry.get('relay') is not None:
            entry['relay'].pop('queued_client', None)
        self._chat_status(entry['id'], entry['peer'], 'failed')

    def _chat_status(self, message_id, peer, status):
        """Publish a message-status transition for the matching conversation entry."""
        with self._history_lock:
            recorded = self._history.update_status(message_id, peer, status)
        self._emit(self.event, ev.ChatStatusEvent(message_id, recorded or status))

    def _acknowledge_private(self, message_id, peer, status):
        """Accept a receipt only for the matching peer and pending message."""
        entry = self._pending_private.get(message_id)
        if entry is not None and entry['peer'] == peer:
            entry['receipt'] = status
            if entry.get('relay') is not None:
                entry['relay']['delivered'] = True
                entry['relay'].pop('queued_client', None)
            self._pending_private.pop(message_id)
            self._remove_outbox(entry)
        self._chat_status(message_id, peer, status)

    def _mark_private_submission(self, entry, transport):
        """Record the authenticated delivery route before a receipt can arrive."""
        routes = entry.setdefault('sent_transports', set())
        routes.add(transport)
        self._sent_private[entry['id']] = (entry['peer'], routes)
        if len(self._sent_private) > 1000:
            self._sent_private.pop(next(iter(self._sent_private)))

    def _receive_private_receipt(self, peer, payload, transport):
        """Accept receipts from a peer and transport that received this message."""
        message_id = payload[1:].decode('utf-8')
        entry = self._pending_private.get(message_id)
        if entry is not None:
            sender, routes = entry['peer'], entry.get('sent_transports', ())
        else:
            sender, routes = self._sent_private.get(message_id, (None, ()))
        if sender == peer and transport in routes:
            self._acknowledge_private(message_id, peer, 'read' if payload[0] == 2 else 'delivered')

    def _expire_outbox(self, now):
        """Expire outbox for Desktop Session."""
        candidates = {entry['id']: entry for entry in self._outbox}
        candidates.update(self._pending_private)
        for entry in candidates.values():
            if now - entry['at'] > PRIVATE_DELIVERY_SECONDS:
                self._discard_outbox(entry)

    def _admin_internet_allowed(self, entry):
        """Recheck the original Internet recipient of an administrator message."""
        key = entry.get('internet_key')
        return (not self._closing and not self._discard_events and bool(key)
                and self._pending_private.get(entry['id']) is entry
                and key == unique_contact_key(self.cfg.internet_contacts, entry['peer']))

    def _uses_internet(self, entry):
        """Choose the available authenticated transport without relabelling relay work."""
        if entry.get('relay') is not None:
            return entry.get('source', '').startswith('tor:')
        peer = entry['peer']
        return bool(peer and self._internet and (not self.ble.connected or not self._noise.ready(peer))
                    and self._admin_internet_allowed(entry) and self._internet.can_send_private(peer))

    def _next_outbox(self, now, *, internet):
        """Select an eligible message for this transport's serial writer."""
        for entry in list(self._outbox):
            if entry.get('expired') or entry.get('receipt'):
                self._remove_outbox(entry)
                continue
            if entry.get('relay') is not None:
                if self.ble.bridge_blocked(entry['peer']):
                    self._discard_outbox(entry)
                    continue
                if not self._relay_entry_allowed(entry):
                    continue
            if (not entry.get('submitting') and now >= entry.get('next_attempt', 0)
                    and self._uses_internet(entry) == internet):
                return entry
        return None

    def _relay_entry_allowed(self, entry):
        """Recheck retained work after encryption, immediately before relay publication."""
        cfg = self._active_cfg
        return bool(self._private_route_active() and entry['peer'] == cfg.private_peer
            and entry.get('source', 'ble') == getattr(cfg, 'private_source', 'ble')
            and self.ble.sync_policy.to_bitchat and not self.ble.bridge_blocked(entry['peer'])
            and not entry.get('expired') and not entry.get('receipt')
            and any(item is entry for item in self._outbox))

    def _retry_outbox(self, entry):
        """Retry outbox for Desktop Session."""
        entry['attempts'] = min(4, entry.get('attempts', 0) + 1)
        entry['next_attempt'] = time.monotonic() + min(
            PRIVATE_RETRY_SECONDS * 2 ** (entry['attempts'] - 1), PRIVATE_RETRY_MAX_SECONDS)
        self._defer_outbox(entry)

    def _defer_outbox(self, entry):
        """Move only the attempted entry behind younger work."""
        if entry in self._outbox:
            self._outbox.remove(entry)
            self._outbox.append(entry)

    async def _flush_outbox(self, *, internet=False):
        """Write one chat at a time per transport and keep their progress independent."""
        while True:
            await asyncio.sleep(.25)
            now = time.monotonic()
            if not internet:
                self._expire_outbox(now)
            if (entry := self._next_outbox(now, internet=internet)) is None:
                continue
            entry['submitting'] = True
            peer = entry['peer']
            cfg, epoch = self._active_cfg, self._relay_epoch

            def relay_allowed():
                return (self._active_cfg is cfg and self._relay_epoch == epoch
                        and self._relay_entry_allowed(entry))

            try:
                if internet:
                    await self._submit_internet_entry(entry, relay_allowed)
                    continue
                if not self.ble.connected:
                    continue
                if peer and not self._noise.ready(peer):
                    first = self._noise.start(peer)
                    if first:
                        await self.ble._broadcast_packet(self.ble.build_private_packet(0x10, first, peer))
                    entry['next_attempt'] = time.monotonic() + 1
                    self._defer_outbox(entry)
                    continue
                text = bridge.open_text(entry['sealed'])
                if not text:
                    self._discard_outbox(entry)
                    continue
                if peer:
                    _, typed = private_text(text, entry['id'])
                    packet = self.ble.build_private_packet(0x11, self._noise.encrypt(peer, typed), peer)
                    # Register before awaiting native I/O: valid early receipts win.
                    self._mark_private_submission(entry, 'ble')
                else:
                    packet = self.ble.build_packet(bridge.TYPE_MESSAGE, text.encode('utf-8'), recipient=bridge.BROADCAST_ID)
                if entry.get('relay'):
                    written = await self.ble._broadcast_packet(packet, guard=relay_allowed)
                else:
                    written = await self.ble._broadcast_packet(packet)
                if entry.get('receipt') or entry.get('expired'):
                    continue
                if written:
                    self._chat_status(entry['id'], peer, 'sent')
                    if not peer:
                        self._remove_outbox(entry)
                        continue
                # Each retry encrypts afresh with the same application message ID.
                self._retry_outbox(entry)
            except SessionUnavailable:
                self._retry_outbox(entry)
            except Exception:
                if not entry.get('receipt') and not entry.get('expired'):
                    log.warning('Chat transport write failed; retry retained')
                    self._retry_outbox(entry)
            finally:
                entry.pop('submitting', None)

    async def _submit_internet_entry(self, entry, relay_allowed):
        """Submit one pinned Internet message while BLE keeps serving its own queue."""
        peer = entry['peer']
        source = entry.get('source')

        def authorized():
            if entry.get('relay') is not None:
                return relay_allowed() and self._tor_source_valid(source)
            return self._admin_internet_allowed(entry)

        if not authorized():
            self._retry_outbox(entry)
            return
        text = bridge.open_text(entry['sealed'])
        if not text:
            self._discard_outbox(entry)
            return
        _, typed = private_text(text, entry['id'])
        await self._internet.send_private(peer, self.ble.build_private_packet(0x11, typed, peer),
            guard=authorized, on_submit=lambda key: self._mark_private_submission(entry, key))
        if not entry.get('receipt') and not entry.get('expired'):
            self._chat_status(entry['id'], peer, 'sent')
            self._retry_outbox(entry)

    def shutdown(self, timeout=12):
        """Stop owned Desktop Session work and release its resources."""
        self._closing = True
        if self.loop and self._all_stop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._all_stop.set)
        if self._thread:
            self._thread.join(timeout)
        return not self.client_alive


    def _public_log(self, mode, result, source, channel):
        """Journal mode and channel outcomes without message text or encryption keys."""
        from diagnostics import JOURNAL, PUBLIC_TYPES
        event_type = 'public_bridge.' + result
        if event_type in PUBLIC_TYPES:
            level = 'WARNING' if result in ('message_too_large', 'queue_full', 'route_changed', 'radio_uncertain') else 'INFO'
            JOURNAL.note(level, event_type)
        self._emit(self.event, ev.LogEvent(f'Bitchat / {mode} / {result} / channel {channel}'))

    async def _public_state(self):
        """Read the existing radio owner state for public route validation."""
        from public_bridge import channel_rows
        mesh = self.mesh
        def snapshot():
            """Read current radio identity and channel settings from the owned SDK cache."""
            if not mesh or not mesh.interface:
                return dict(connected=False, channels=[])
            interface = mesh.interface
            source = self.public_bridge.settings.source
            chat_connected = self._tor_source_valid(source) if source.startswith('tor:') else bool(self.ble and self.ble.connected)
            return dict(connected=interface.isConnected.is_set(), chat_connected=chat_connected, radio_id=interface.myInfo.my_node_num,
                channels=channel_rows(interface), statistics=mesh.radio_metrics())
        return await asyncio.to_thread(snapshot)

    async def _public_send_radio(self, scope, text, guard):
        """Delegate one authorized public channel frame to the shared radio adapter."""
        original_guard = guard
        guard = lambda: original_guard() and (not scope[0].startswith('tor:') or self._tor_source_valid(scope[0]))
        from radio_ownership import operation
        def send():
            """Recheck mode authorization and channel identity at final SDK submission."""
            mesh = self.mesh
            if not mesh or not mesh.interface:
                raise ConnectionError('Radio disconnected')
            with operation(mesh.interface):
                from public_bridge import channel_rows, public_radio_payload
                channel = next((row for row in channel_rows(mesh.interface) if row['index'] == scope[2]), None)
                if not guard() or mesh.interface.myInfo.my_node_num != scope[1] or not channel or channel['fingerprint'] != scope[3]:
                    raise ValueError('Public route changed before handoff')
                options = dict(destinationId=0xffffffff, channelIndex=scope[2], portNum=1, wantAck=False)
                if getattr(mesh.interface, '_meshbridge_shared', False) is True:
                    return mesh.interface.send_guarded('sendData', (text.encode(),), options, guard, scope, relay_frame=True)
                return mesh.interface.sendData(public_radio_payload(text), **options)
        from public_bridge import sdk_call
        await sdk_call(send)

    async def _public_send_chat(self, source, text, operation, guard=lambda: True):
        """Publish only the radio sender still eligible at the native transport boundary."""
        from message_attribution import radio_text
        text = radio_text(text)
        if not text.strip():
            return
        if source.startswith('tor:'):
            if (not guard() or not self.public_bridge.active or self.public_bridge.settings.source != source
                    or not self._tor_source_valid(source)):
                raise ConnectionError('Tor contact unavailable')
            peer = source.split(':')[1]
            _, typed = private_text(text, operation)
            scope = self.public_bridge.scope
            epoch = self.public_bridge.epoch
            await self._internet.send_private(peer, self.ble.build_private_packet(0x11, typed, peer),
                guard=lambda: (guard() and self.public_bridge.active and self.public_bridge.epoch == epoch
                    and self.public_bridge.scope == scope
                    and self.public_bridge.settings.direction in ('both', 'chat') and self._tor_source_valid(source)))
            self._receive_chat(peer, 'Meshtastic', text, private=True, outgoing=True, message_id=operation)
            return
        public, ble = self.public_bridge, self.ble
        epoch = public.epoch
        def authorized():
            """Check the radio sender again immediately before any BLE write."""
            return (guard() and public.active and public.epoch == epoch and public.settings.source == source
                    and public.settings.direction in ('both', 'chat') and self.ble is ble)
        if not authorized() or not ble.connected:
            raise ConnectionError('Public Bitchat transport unavailable')
        packet = ble.build_packet(bridge.TYPE_MESSAGE, text.encode(), recipient=bridge.BROADCAST_ID)
        if not await ble._broadcast_packet(packet, guard=authorized):
            raise ConnectionError('Public Bitchat write not accepted')
        self._receive_chat('', 'Meshtastic', text, outgoing=True, message_id=operation)

    def _schedule_supervised_packet(self, packet, mesh, interface):
        """Keep unrelated traffic and excess callbacks off the event loop."""
        from bridge_supervision import SERVICE_PORT
        public_epoch = self.public_bridge.epoch
        if (not self._radio_ready or self.mesh is not mesh or interface is None
                or mesh.interface is not interface or not isinstance(packet, dict)):
            return
        decoded = packet.get('decoded')
        if not isinstance(decoded, dict):
            return
        port = decoded.get('portnum')
        if port not in ('PRIVATE_APP', SERVICE_PORT) and (port not in ('TEXT_MESSAGE_APP', 1)
                or packet.get('to') != bridge.BROADCAST_NUM or not self.public_bridge.active):
            return
        if not self._radio_ingress.acquire(blocking=False):
            return
        try:
            self.loop.call_soon_threadsafe(self._dispatch_supervised_packet, packet, mesh, interface,
                                           public_epoch)
        except RuntimeError:
            self._radio_ingress.release()

    def _dispatch_supervised_packet(self, packet, mesh, interface, public_epoch):
        """Return the SDK ingress slot even when a scheduled packet is rejected."""
        try:
            self._supervised_packet(packet, mesh, interface, public_epoch)
        finally:
            self._radio_ingress.release()

    def _supervised_packet(self, packet, mesh, interface, public_epoch):
        """Consume service probes before ordinary public routing on the protocol loop."""
        if self.mesh is not mesh or mesh.interface is not interface or not self._radio_ready:
            return
        if not self.supervisor.receive(packet) and self.public_bridge.epoch == public_epoch:
            self.public_bridge.radio(packet, self._radio_names.get(packet.get('from'), ''))

    async def _supervision_tick(self):
        """Keep remote probes serialized with existing SDK sends and local recovery."""
        mesh = self.mesh
        if mesh is None:
            return
        mesh.watchdog_enabled = self.supervisor.value['watchdog']
        def run():
            """Own the physical radio lease throughout the service handoff."""
            from radio_ownership import operation
            with operation(mesh.interface):
                self.supervisor.tick(mesh.interface)
                from bridge_supervision import radio_snapshot
                state = radio_snapshot(mesh.interface)
                state['statistics'] = mesh.radio_metrics()
                return state
        from public_bridge import sdk_call
        state = await sdk_call(run)
        if self.mesh is not mesh or not self._radio_ready:
            return
        self._radio_names = {row['id']: row['name'] for row in state['nodes']} if state.get('connected') else {}
        counts = self.counts_event()
        state['private_queued'] = counts.bitchat_to_lora + counts.lora_to_bitchat
        state['public_state'] = self.public_bridge.snapshot()
        state['public_queued'] = state['public_state']['queued']
        self.dashboard_state = state

    async def _persist_resume(self, running, cfg=None, epoch=None):
        """Journal explicit run intent and exact public identities, never infer it from traffic."""
        from bridge_supervision import radio_snapshot
        value = copy.deepcopy(self.supervisor.value)
        value['was_running'] = bool(running)
        if running and cfg is not None:
            state = await asyncio.to_thread(radio_snapshot, self.mesh.interface if self.mesh else None)
            if epoch is not None and epoch != self._relay_epoch:
                return
            if epoch is not None and state.get('connected'):
                self._radio_names = {row['id']: row['name'] for row in state['nodes']}
            peer_id = (cfg.chat_target or {}).get('node', 0)
            peer = next((row for row in state['nodes'] if row['id'] == peer_id), {})
            channel = next((row for row in state['channels'] if row['index'] == cfg.public_settings.get('channel')), {})
            proof = dict(selection=copy.deepcopy(cfg.transport), radio_id=state.get('radio_id'), peer=peer_id,
                peer_key=peer.get('key', ''), channel=cfg.public_settings.get('channel', -1),
                channel_fingerprint=channel.get('fingerprint', ''))
            if not state.get('connected'):
                proof = copy.deepcopy(cfg.radio_expectation)
            record = {name: copy.deepcopy(getattr(cfg, name)) for name in RELAY_PROFILE_FIELDS}
            record['radio_expectation'] = proof
            if proof.get('radio_id'):
                cfg.radio_expectation = copy.deepcopy(proof)
                self.cfg.radio_expectation = copy.deepcopy(proof)
            value['resume_route'] = dict(network='Bitchat', cfg=record)
        if self.cfg.config_path and not self.cfg.privacy_mode:
            config = bridge.load_config(self.cfg.config_path)
            config['autonomy'] = value
            bridge.save_config(self.cfg.config_path, config)
        self.cfg.autonomy = value
        self.supervisor.configure(value)

    async def _restore_relay_loop(self):
        """Recover only the last active configuration; never fail over or replay unknown handoffs."""
        delay = 1
        while self._resume_pending and not self._closing:
            value = self.supervisor.value
            if not value['resume']:
                self._resume_pending = False
                return
            record = copy.deepcopy(value['resume_route'])
            cfg = record.get('cfg', {})
            proof = cfg.get('radio_expectation')
            if record.get('network') != 'Bitchat' or not isinstance(proof, dict) or not proof.get('radio_id'):
                self._resume_pending = False
                self._resume_blocked = True
                return
            try:
                from bridge_supervision import validate_profile
                state = await self.radio_setup(cfg['transport'])
                validate_profile(state, proof, cfg.get('private_enabled', True), bool(cfg.get('public_settings', {}).get('enabled')))
                if cfg.get('private_enabled') and self.ble.bridge_blocked(cfg.get('private_peer', '')):
                    raise ValueError('Saved private source is blocked')
                if not self._resume_pending or self._closing or self.alive:
                    return
                for name in ('transport', 'chat_target', 'channel', 'private_enabled', 'private_peer', 'private_source', 'bridge_kind',
                        'bitchat_peer', 'bitchat_key', 'bitchat_nickname', 'bitchat_fingerprint',
                        'sync_direction', 'sync_mode', 'sync_interval', 'radio_expectation'):
                    setattr(self.cfg, name, cfg.get(name, 'ble') if name == 'private_source' else cfg[name])
                self.cfg.public_settings = dict(cfg['public_settings'], **_presentation_flags(self.cfg.public_settings))
                self._resume_pending = False
                self._relay_requested = True
                await self._begin_relay()
                if self._resume_pending:
                    await asyncio.sleep(delay)
                    delay = min(300, delay * 2)
                    continue
                return
            except asyncio.CancelledError:
                raise
            except (ValueError, KeyError, TypeError):
                self._resume_pending = False
                self._resume_blocked = True
                self._emit(self.event, ev.LogEvent('Saved bridge identity changed; select the configuration again.', ev.Level.ERROR))
                return
            except Exception:
                await asyncio.sleep(delay)
                delay = min(300, delay * 2)

    async def configure_supervision(self, value):
        """Persist explicit supervision settings without changing any routing owner."""
        from bridge_supervision import settings
        value = settings(value)
        value['was_running'] = self.supervisor.value['was_running']
        value['resume_route'] = self.supervisor.value['resume_route']
        if not value['resume']:
            self._resume_pending = False
        if self.cfg.config_path and not self.cfg.privacy_mode:
            config = bridge.load_config(self.cfg.config_path)
            config['autonomy'] = value
            bridge.save_config(self.cfg.config_path, config)
        self.cfg.autonomy = value
        self.supervisor.configure(value)
        if self.ble:
            self.ble.watchdog_enabled = value['watchdog']
        if self.mesh:
            self.mesh.watchdog_enabled = value['watchdog']
        return value

    async def radio_setup(self, selection, action='refresh', radio_id=0, index=-1, fingerprint='', name=''):
        """Inspect a primary or standby endpoint without transferring its message queues."""
        temporary = bridge.MeshtasticHandler(asyncio.get_running_loop(), selection)
        def query():
            """Release exactly the temporary shared-radio lease after its bounded operation."""
            from bridge_supervision import radio_setup
            from radio_ownership import operation
            temporary.watchdog_enabled = False
            try:
                if not temporary._try_connect():
                    raise ConnectionError('Radio unavailable')
                with operation(temporary.interface):
                    return radio_setup(temporary.interface, action, radio_id, index, fingerprint, name)
            finally:
                temporary.stop()
        from public_bridge import sdk_call
        return await sdk_call(query)

    async def public_channels(self, selection, create=None):
        """Refresh channel choices or create a secondary channel only on explicit request."""
        from public_bridge import channel_rows, create_secondary
        temporary = bridge.MeshtasticHandler(asyncio.get_running_loop(), selection)
        def query():
            """Lease the radio for a channel-cache read and always release the temporary lease."""
            try:
                temporary.start()
                interface = temporary.interface
                if interface is None:
                    raise ConnectionError('Radio unavailable')
                if create is not None:
                    if hasattr(interface, 'create_secondary'):
                        interface.create_secondary(create)
                    else:
                        create_secondary(interface, create)
                return channel_rows(interface)
            finally:
                temporary.stop()
        from public_bridge import sdk_call
        return await sdk_call(query)
