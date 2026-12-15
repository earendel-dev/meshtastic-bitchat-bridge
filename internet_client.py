"""Optional Nostr transport. No Meshtastic handler is visible to this service."""
from __future__ import annotations

import asyncio
from collections import deque
import contextlib
import time
import base64

import nostr_sdk as ns
from internet_settings import InternetSettings, BUILTIN_RELAYS
from location_channels import valid_cell, nearest_relays, build_message
from location_channels import keys_for
import nostr_envelope
from tor_bridge import unique_contact_key


class InternetClient:
    PRIVATE_EVENT_LIMIT = 64
    PRIVATE_RECEIPT_LIMIT = 16

    def __init__(self, identity, nickname, emit, private_receive=None, contacts=None, tor_client=None,
                 *, private_receipt_allowed=None):
        """Initialize Internet Client state and its owned resources."""
        self.identity, self.nickname, self.emit = identity, nickname, emit
        self.settings = InternetSettings()
        self.tor_client = tor_client
        self.client = None
        self._relay_revoked = False
        self.cell = None
        self._tasks = []
        self._receipt_tasks = set()
        self._seen = deque(maxlen=1000)
        self._lock = asyncio.Lock()
        self._sending = False
        self.keys = keys_for(identity)
        self.private_receive = private_receive
        self._private_receipt_allowed = private_receipt_allowed
        self.contacts = contacts if contacts is not None else {}
        self._geo = dict(sent=0, received=0, failed=0, last_activity=None, last_error='',
                         connected=0, total=0, status='disabled')

    def _geo_state(self):
        """Emit session geochat counters without message text or identities."""
        self.emit('stats', dict(self._geo, cell=self.cell or ''))

    async def configure(self, values):
        """Replace relay connections under the applied direct or SOCKS-only policy."""
        settings = InternetSettings.from_config(values)
        async with self._lock:
            await self._close()
            self.settings = settings
            if not settings.enabled:
                self._geo.update(status='disabled', connected=0, total=0)
                self.emit('state', dict(status='disabled', connected=0, total=0))
                self._geo_state()
                return
            builder = ns.ClientBuilder().max_relays(16).notification_channel_size(512)
            if settings.tor:
                # Proxy.all applies even to clearnet hosts, never Direct fallback.
                proxy = settings.proxy
                if settings.embedded_tor:
                    proxy = self.tor_client.proxy if self.tor_client else None
                    if not proxy or self.tor_client.snapshot()['status'] != 'ready':
                        self._geo.update(status='waiting_tor', connected=0, total=0)
                        self.emit('state', dict(status='waiting_tor', connected=0, total=0))
                        self._geo_state()
                        return
                builder = builder.proxy(ns.Proxy.all(proxy))
            self.client = builder.build()
            urls = list(BUILTIN_RELAYS) + list(settings.custom_relays)
            if self.cell:
                urls += nearest_relays(self.cell)
            try:
                for url in dict.fromkeys(urls):
                    await self.client.add_relay(ns.RelayUrl.parse(url))
                stream = self.client.notifications()
                await self.client.connect()
                await self._subscribe_private()
                if self.cell:
                    await self._subscribe_cell()
            except (Exception, asyncio.CancelledError):
                await self._close()
                raise
            self._relay_revoked = False
            private_events = asyncio.Queue(maxsize=self.PRIVATE_EVENT_LIMIT)
            self._tasks = [asyncio.create_task(self._receive(stream, private_events)),
                           asyncio.create_task(self._receive_private_events(private_events)),
                           asyncio.create_task(self._health())]

    async def join(self, cell):
        """Subscribe to one location cell using its independently derived identity."""
        cell = valid_cell(cell)
        async with self._lock:
            if not self.client or self._relay_revoked or not self.settings.enabled:
                raise ValueError('Enable internet channels in Settings')
            if self.cell:
                await self.client.unsubscribe('geo-channel')
            previous = set(nearest_relays(self.cell)) if self.cell else set()
            self.cell = cell
            wanted = set(nearest_relays(cell))
            keep = set(BUILTIN_RELAYS) | set(self.settings.custom_relays)
            await self._remove_location_relays(previous - wanted - keep)
            for url in wanted:
                await self.client.add_relay(ns.RelayUrl.parse(url), and_connect=True)
            self._seen.clear()
            await self._subscribe_cell()
            self.emit('cell', dict(cell=cell))
            self._geo.update(connected=0, total=len(nearest_relays(cell)), status='connecting')
            self._geo_state()

    async def _remove_location_relays(self, urls):
        """Remove only still registered location relays, tolerating concurrent disappearance."""
        if not urls:
            return
        client = self.client
        registered = {str(url) for url in await client.relays()}
        for url in urls:
            relay = ns.RelayUrl.parse(url)
            if str(relay) not in registered:
                continue
            try:
                await client.remove_relay(relay, force=True)
            except ns.NostrSdkError:
                if any(str(key) == str(relay) for key in await client.relays()):
                    raise

    def _private_relays(self):
        """Use default and explicitly configured relays for private contact traffic."""
        urls = dict.fromkeys((*BUILTIN_RELAYS, *self.settings.custom_relays))
        return [ns.RelayUrl.parse(url) for url in urls]

    async def _subscribe_private(self):
        """Subscribe to bounded recent gift wraps addressed to this client."""
        filter_ = ns.Filter().kind(ns.Kind(1059)).pubkey(self.keys.public_key())
        filter_ = filter_.since(ns.Timestamp.from_secs(int(time.time()) - 87300)).limit(200)
        target = ns.ReqTarget.manual({url: [filter_] for url in self._private_relays()})
        await self.client.subscribe(target, id='private-inbox')

    def can_send_private(self, peer):
        """Require an active internet client and a verified recipient Nostr key."""
        return bool(self._private_recipient(peer))

    def _private_recipient(self, peer):
        """Resolve only an unambiguous contact on the active relay client."""
        return (unique_contact_key(self.contacts, peer)
                if self.client and not self._relay_revoked and self.settings.enabled else '')

    async def send_private(self, peer, packet, guard=None, *, on_submit=None):
        """Wrap an authenticated private packet and publish it to configured relays."""
        recipient_key = self._private_recipient(peer)
        if not recipient_key:
            raise ValueError('No verified internet contact')
        if guard is not None and not guard():
            raise ConnectionError('Private route unavailable')
        client, settings = self.client, self.settings
        recipient = ns.PublicKey.parse(recipient_key)
        content = 'bitchat1:' + base64.urlsafe_b64encode(packet).decode().rstrip('=')
        event = await asyncio.to_thread(nostr_envelope.wrap, content, self.keys, recipient)
        if (self.client is not client or self.settings != settings
                or self._private_recipient(peer) != recipient_key
                or guard is not None and not guard()):
            raise ConnectionError('Private route changed before submission')
        target = ns.SendEventTarget.to(self._private_relays())
        if on_submit is not None:
            on_submit(recipient_key)
        async with asyncio.timeout(20):
            result = await client.send_event(event, target=target)
        if not result.success:
            raise OSError('No relay accepted the private message')
        return True

    async def _private_message(self, event):
        """Verify an internet envelope and route its bound private packet locally."""
        client = self.client
        sender, content, timestamp = await asyncio.to_thread(nostr_envelope.unwrap, event, self.keys)
        if (self.client is not client or self._relay_revoked
                or not content.startswith('bitchat1:') or len(content) > 24000):
            return
        encoded = content[9:]
        packet = base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True)
        import bridge
        parsed = bridge.BitchatBLEHandler._parse_packet(packet)
        if not parsed or parsed[1] != 0x11:
            return
        peer = parsed[0].hex()
        if unique_contact_key(self.contacts, peer) != sender:
            return
        layout = bridge._packet_layout(packet)
        header = layout[0]
        if not packet[11] & bridge.FLAG_HAS_RECIPIENT or packet[header + 8:header + 16].hex() != self.identity.peer:
            return
        if self.private_receive:
            receipt = await self.private_receive(peer, parsed[4], sent_at=timestamp)
            if receipt:
                self._queue_private_receipt(peer, sender, receipt, client)

    def _queue_private_receipt(self, peer, sender, receipt, client):
        """Return receipts independently of ordered inbound message handling."""
        def authorized():
            return (self.client is client and not self._relay_revoked
                    and (self._private_receipt_allowed is None or self._private_receipt_allowed())
                    and unique_contact_key(self.contacts, peer) == sender)

        if not client or not authorized() or len(self._receipt_tasks) >= self.PRIVATE_RECEIPT_LIMIT:
            return

        async def publish():
            try:
                async with asyncio.timeout(25):
                    await self.send_private(peer, receipt, guard=authorized)
            except Exception:
                if authorized():
                    self.emit('error', dict(status='private_receipt_failed'))

        task = asyncio.create_task(publish())
        self._receipt_tasks.add(task)
        task.add_done_callback(self._receipt_tasks.discard)

    async def _subscribe_cell(self):
        """Subscribe to recent events tagged for the selected location cell."""
        filter_ = ns.Filter().kind(ns.Kind(20000)).custom_tag(ns.SingleLetterTag.from_byte(ord('g')), self.cell)
        filter_ = filter_.since(ns.Timestamp.from_secs(int(time.time()) - 86400)).limit(200)
        await self.client.subscribe(ns.ReqTarget.auto([filter_]), id='geo-channel')

    async def leave(self):
        """Unsubscribe from the location cell while retaining private internet transport."""
        async with self._lock:
            if self.client:
                await self.client.unsubscribe('geo-channel')
                keep = set(BUILTIN_RELAYS) | set(self.settings.custom_relays)
                if self.cell:
                    await self._remove_location_relays(set(nearest_relays(self.cell)) - keep)
            self.cell = None
            self.emit('cell', dict(cell=''))
            self._geo.update(connected=0, total=0, status='not_joined' if self.settings.enabled else 'disabled')
            self._geo_state()

    async def send(self, text, *, expected_cell=None):
        """Publish a signed public location event and track relay acceptance."""
        if self._sending:
            raise ValueError('A location message is already being sent')
        self._sending = True
        try:
            async with self._lock:
                if not self.client or self._relay_revoked or not self.cell:
                    raise ValueError('No location channel is joined')
                cell = self.cell
                if expected_cell is not None and expected_cell != cell:
                    raise ValueError('The selected location channel changed')
                event = await asyncio.to_thread(build_message, self.identity, cell, self.nickname, text)
                result = await asyncio.wait_for(self.client.send_event(event), 20)
                if not result.success:
                    raise OSError('No relay accepted the location message')
                self._message(event)
        except Exception:
            self._geo['failed'] += 1
            self._geo['last_error'] = 'send_failed'
            self._geo_state()
            raise
        finally:
            self._sending = False

    def _message(self, event):
        """Authenticate and deduplicate a location event before emitting chat text."""
        if event.kind().as_u16() != 20000 or not self.cell or not event.verify():
            return
        rows = [tag.to_vec() for tag in event.tags()]
        cells = [row[1] for row in rows if len(row) == 2 and row[0] == 'g']
        if cells != [self.cell] or not -120 <= time.time() - event.created_at().as_secs() <= 86400:
            return
        message_id = event.id().to_hex()
        if message_id in self._seen or len(event.content().encode('utf-8')) > 4096:
            return
        self._seen.append(message_id)
        own = event.author().to_hex() == keys_for(self.identity, self.cell).public_key().to_hex()
        self._geo['sent' if own else 'received'] += 1
        self._geo['last_activity'] = time.time()
        self._geo['last_error'] = ''
        self._geo_state()
        nickname = next((row[1] for row in rows if len(row) == 2 and row[0] == 'n'), '')
        self.emit('message', dict(cell=self.cell, id=message_id, author=nickname[:64],
                  public_key=event.author().to_hex(), text=event.content(), timestamp=event.created_at().as_secs()))

    async def _receive(self, stream, private_events):
        """Consume relay notifications while isolating invalid remote payloads."""
        while True:
            item = await stream.next()
            if item is None or item.is_shutdown():
                return
            if item.is_new_event():
                try:
                    if item.event.kind().as_u16() == 1059:
                        if len(item.event.content()) <= nostr_envelope.LIMIT:
                            with contextlib.suppress(asyncio.QueueFull):
                                private_events.put_nowait(item.event)
                    else:
                        self._message(item.event)
                except Exception:
                    # Untrusted relay payloads cannot terminate reception.
                    self.emit('error', dict(status='invalid_event'))

    async def _receive_private_events(self, private_events):
        """Process authenticated private events in order outside the notification reader."""
        while True:
            event = await private_events.get()
            try:
                await self._private_message(event)
            except Exception:
                self.emit('error', dict(status='invalid_event'))
            finally:
                private_events.task_done()

    async def _health(self):
        """Publish separate overall-relay and current-geochat connection statistics."""
        while True:
            relays = await self.client.relays()
            connected = sum(relay.status() == ns.RelayStatus.CONNECTED for relay in relays.values())
            wanted = set(nearest_relays(self.cell)) if self.cell else set()
            geo_relays = [relay for url, relay in relays.items() if str(url) in wanted]
            geo_connected = sum(relay.status() == ns.RelayStatus.CONNECTED for relay in geo_relays)
            self._geo.update(status=('online' if geo_connected else 'connecting') if self.cell else 'not_joined',
                             connected=geo_connected,
                             total=len(geo_relays))
            self._geo_state()
            self.emit('state', dict(status='online' if connected else 'connecting',
                                   connected=connected, total=len(relays)))
            await asyncio.sleep(5)

    async def _close(self):
        """Cancel owned relay tasks and release the Nostr client."""
        self._relay_revoked = True
        tasks = [*self._tasks, *self._receipt_tasks]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        if self.client:
            await self.client.shutdown()
            self.client = None
        self._geo.update(status='disabled', connected=0, total=0)
        self.emit('state', dict(status='disabled', connected=0, total=0))
        self._geo_state()

    async def close(self):
        """Serialize shutdown against concurrent relay reconfiguration."""
        async with self._lock:
            await self._close()
