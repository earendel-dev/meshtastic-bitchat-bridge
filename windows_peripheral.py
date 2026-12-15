"""Windows Bitchat GATT server, sharing identity/codec with outgoing links.

Native callbacks only capture requests and deferrals; the handler's asyncio
loop owns every link and packet. Windows APIs are imported lazily so offline
tests and non-Windows protocol tooling never touch an adapter.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import sys
from threading import Lock
from time import monotonic
from uuid import UUID

log = logging.getLogger(__name__)
MAX_CLIENTS = 8
MAX_REQUESTS = 64
ADVERTISE_IDLE_REFRESH = 60
ADVERTISE_ACTIVE_REFRESH = 300


def _buffer(value):
    """Wrap packet bytes in the Windows Runtime buffer representation."""
    from winrt.windows.storage.streams import DataWriter
    writer = DataWriter()
    try:
        writer.write_bytes(value)
        return writer.detach_buffer()
    finally:
        writer.close()


class IncomingLink:
    def __init__(self, server, subscriber):
        """Initialize Incoming Link state and its owned resources."""
        self.server = server
        self.subscriber = subscriber
        self.address = 'incoming:' + subscriber.session.device_id.id
        self.is_connected = True
        self._lock = asyncio.Lock()

    @property
    def mtu_size(self):
        """Expose the negotiated incoming-link MTU to the shared packet writer."""
        return max(23, self.subscriber.max_notification_size + 3)

    async def write_gatt_char(self, _char, value, response=True):
        """Adapt incoming Windows GATT delivery to the common client writer API."""
        async with self._lock:
            if not self.is_connected or self.server.closed:
                raise OSError('Incoming Bluetooth link is closed')
            maximum = max(1, self.subscriber.max_notification_size)
            # The system silently truncates a notification exceeding this size.
            for offset in range(0, len(value), maximum):
                result = await asyncio.wait_for(self.server.characteristic.notify_value_async(
                    _buffer(value[offset:offset + maximum]), self.subscriber), 8)
                if int(result.status) != 0:
                    raise OSError('Bluetooth notification failed')

    async def disconnect(self):
        """Release this incoming-link adapter without stopping unrelated subscribers."""
        self.is_connected = False
        self.server.detach(self.address)


class WindowsPeripheral:
    def __init__(self, handler):
        """Initialize Windows Peripheral state and its owned resources."""
        self.handler = handler
        self.loop = handler.loop
        self.provider = None
        self.characteristic = None
        self.closed = False
        self.links = {}
        self._tokens = []
        self._tasks = set()
        self._stop = asyncio.Event()
        self._request_lock = Lock()
        self._queued_requests = {}
        self._accept_requests = True
        self._reserved = 0
        self.error_callback = None
        self._advertising_parameters = None
        self._advertising_started = 0.0
        self._partial_reported = False

    @property
    def advertising(self):
        """Report whether the owned native Bluetooth advertisement is active."""
        return bool(not self.closed and self.provider and int(self.provider.advertisement_status) == 2)

    async def _check_advertising(self):
        """Inspect native advertisement state without replacing healthy links."""
        status = int(self.provider.advertisement_status)
        active = bool(self.handler.connected or self.links)
        elapsed = monotonic() - self._advertising_started
        if status not in (2, 4):
            if status in (0, 1) and elapsed < 5:
                return
            if active:
                # Like CoreBluetooth's resume path, start a stopped advert
                # without removing its service or disconnecting subscribers.
                if elapsed >= 5:
                    try:
                        self.provider.start_advertising(self._advertising_parameters)
                        log.info('Resumed Windows Bluetooth advertisement on the existing service')
                    except Exception as error:
                        log.warning('Bluetooth advertisement resume deferred: %s', error)
                    self._advertising_started = monotonic()
                return
            raise OSError('Incoming Bluetooth advertising stopped')
        if status == 4 and not self._partial_reported:
            log.warning('Bluetooth advertisement is incomplete; scheduling recovery')
            self._partial_reported = True
        elif status == 2:
            self._partial_reported = False
        if active:
            interval = ADVERTISE_IDLE_REFRESH if status == 4 else ADVERTISE_ACTIVE_REFRESH
            if elapsed >= interval:
                self._update_active_advertising()
        elif elapsed >= ADVERTISE_IDLE_REFRESH:
            await self._renew_advertising()

    def _update_active_advertising(self):
        # Feature-detect for older Windows versions/projections. Never fall
        # back to StopAdvertising while a link is active.
        """Refresh native advertisement parameters while retaining subscribers."""
        update = getattr(self.provider, 'update_advertising_parameters', None)
        try:
            if callable(update):
                update(self._advertising_parameters)
                log.info('Updated Windows Bluetooth advertisement without stopping the service')
        except Exception as error:
            log.warning('In-place Bluetooth advertisement update unavailable: %s', error)
        self._advertising_started = monotonic()

    async def _renew_advertising(self):
        """Recover discoverability without restarting established phone sessions."""
        provider = self.provider
        if self.closed or provider is None or self._advertising_parameters is None:
            return
        if self.handler.connected or self.links:
            return
        log.info('Refreshing Windows Bluetooth advertisement')
        provider.stop_advertising()
        try:
            await asyncio.wait_for(self._stop.wait(), .25)
            return
        except asyncio.TimeoutError:
            pass
        if self.closed or self.provider is not provider:
            return
        provider.start_advertising(self._advertising_parameters)
        self._advertising_started = monotonic()

    async def run(self):
        """Run the owned Windows incoming Bluetooth connections operation within this lifecycle."""
        if sys.platform != 'win32':
            return
        delay = 5
        while not self.closed:
            try:
                if await asyncio.wait_for(self.start(), 12) is False:
                    return
                while not self.closed:
                    try:
                        await asyncio.wait_for(self._stop.wait(), 2)
                    except asyncio.TimeoutError:
                        await self._check_advertising()
            except asyncio.CancelledError:
                raise
            except Exception as error:
                if self.error_callback:
                    self.error_callback('BLE server: ' + str(error))
                log.warning('Incoming Bluetooth service unavailable: %s', type(error).__name__)
            finally:
                await self._release()
            if not self.closed:
                try:
                    await asyncio.wait_for(self._stop.wait(), delay)
                except asyncio.TimeoutError:
                    pass
                delay = min(30, delay * 2)

    async def start(self):
        """Run the owned Windows incoming Bluetooth connections operation within this lifecycle."""
        from winrt.windows.devices.bluetooth import BluetoothAdapter
        from winrt.windows.devices.bluetooth import genericattributeprofile as gatt
        import bridge
        adapter = await BluetoothAdapter.get_default_async()
        if adapter is None:
            raise OSError('No Bluetooth adapter is available')
        if not adapter.is_peripheral_role_supported:
            log.info('Bluetooth incoming role unsupported; outgoing links remain enabled')
            return False
        result = await gatt.GattServiceProvider.create_async(UUID(bridge.BITCHAT_SERVICE_UUID))
        if int(result.error) != 0:
            raise OSError('Cannot create incoming Bluetooth service')
        self.provider = result.service_provider
        parameters = gatt.GattLocalCharacteristicParameters()
        properties = gatt.GattCharacteristicProperties
        parameters.characteristic_properties = properties.READ | properties.WRITE | properties.WRITE_WITHOUT_RESPONSE | properties.NOTIFY
        parameters.read_protection_level = parameters.write_protection_level = gatt.GattProtectionLevel.PLAIN
        result = await self.provider.service.create_characteristic_async(UUID(bridge.BITCHAT_CHAR_UUID), parameters)
        if int(result.error) != 0:
            raise OSError('Cannot create Bitchat Bluetooth characteristic')
        self.characteristic = result.characteristic
        with self._request_lock:
            self._accept_requests = not self.closed
        self._tokens = [
            ('remove_read_requested', self.characteristic.add_read_requested(self._on_read)),
            ('remove_write_requested', self.characteristic.add_write_requested(self._on_write)),
            ('remove_subscribed_clients_changed', self.characteristic.add_subscribed_clients_changed(self._on_subscribers))]
        parameters = gatt.GattServiceProviderAdvertisingParameters()
        parameters.is_connectable = parameters.is_discoverable = True
        # Keep the 128-bit service UUID visible in the legacy advertising budget.
        # Duplicating it in ServiceData exceeds Windows' 31-byte advertisement.
        self._advertising_parameters = parameters
        self.provider.start_advertising(parameters)
        self._advertising_started = monotonic()
        self._partial_reported = False
        return True

    def _post(self, factory, deferral=None):
        """Reserve native work before submitting a callback to the asyncio loop."""
        request = object()

        def enqueue():
            """Transfer an admitted callback to its owned asyncio task."""
            with self._request_lock:
                if self._queued_requests.pop(request, None) is None:
                    return

            async def execute():
                """Limit the lifetime of native request processing."""
                try:
                    await asyncio.wait_for(factory(), 10)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.debug('Incoming Bluetooth request failed', exc_info=True)

            def finished(task):
                """Release the slot even if the task was cancelled before it started."""
                self._tasks.discard(task)
                with self._request_lock:
                    self._reserved -= 1
                self._complete_deferral(deferral)

            task = asyncio.create_task(execute())
            self._tasks.add(task)
            task.add_done_callback(finished)

        with self._request_lock:
            if self._accept_requests and not self.closed and self._reserved < MAX_REQUESTS:
                try:
                    handle = self.loop.call_soon_threadsafe(enqueue)
                except RuntimeError:
                    pass
                else:
                    self._reserved += 1
                    self._queued_requests[request] = (handle, deferral)
                    return
        self._complete_deferral(deferral)

    @staticmethod
    def _complete_deferral(deferral):
        """Complete one native deferral even during provider teardown."""
        if deferral is not None:
            with contextlib.suppress(Exception):
                deferral.complete()

    def _on_subscribers(self, sender, _args):
        """Marshal a native subscription change into the client event loop."""
        subscribers = list(sender.subscribed_clients)
        self._post(lambda: self._subscribers(subscribers))

    def _on_write(self, _sender, args):
        """Marshal a native GATT write into bounded application handling."""
        self._post(lambda: self._write(args), args.get_deferral())

    def _on_read(self, _sender, args):
        """Complete the native GATT read using the current characteristic value."""
        self._post(lambda: self._read(args), args.get_deferral())

    async def _subscribers(self, subscribers):
        """Synchronize incoming clients with the current native subscriber set."""
        current = {'incoming:' + item.session.device_id.id: item for item in subscribers}
        for address in list(self.links):
            if address not in current:
                self.detach(address)
        for address, subscriber in current.items():
            if address in self.links or len(self.links) >= MAX_CLIENTS:
                continue
            link = self.links[address] = IncomingLink(self, subscriber)
            with contextlib.suppress(Exception):
                if subscriber.session.can_maintain_connection:
                    subscriber.session.maintain_connection = True
            addresses = re.findall(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', address)
            self.handler.endpoint_info[address] = {'address': addresses[-1].upper() if addresses else '',
                                                   'endpoint': address, 'direction': 'incoming'}
            self.handler._active_clients[address] = link
            self.handler._chars[address] = self.characteristic
            await self.handler._write_raw(link, self.handler.build_announce())

    async def _write(self, args):
        """Write the current state for Windows incoming Bluetooth connections."""
        from winrt.windows.devices.bluetooth.genericattributeprofile import GattWriteOption
        request = await args.get_request_async()
        if request is None:
            return
        if request.offset:
            request.respond_with_protocol_error(7)
            return
        data = bytes(request.value)
        if request.option == GattWriteOption.WRITE_WITH_RESPONSE:
            request.respond()
        if len(data) > 65536:
            return
        address = 'incoming:' + args.session.device_id.id
        if address not in self.links:
            await self._subscribers(list(self.characteristic.subscribed_clients))
        link = self.links.get(address)
        if not link:
            return
        self.handler._notification(link, None, bytearray(data))
        peer = self.handler.peer_ids.get(address)
        if peer and peer in self.handler.peer_keys:
            # Subsequent relayed announces must not rename the physical endpoint.
            self.handler.advertised_peers.setdefault(address, peer)
            self.handler.connected[address] = link
            # A peer can connect in either BLE role. Keep one logical route
            # per identity so duplicate transports cannot race its Noise state.
            for other, client in list(self.handler.connected.items()):
                if other != address and self.handler.peer_ids.get(other) == peer:
                    await self.handler._drop_link(other, force=True, expected=client)

    async def _read(self, args):
        """Read the current state for Windows incoming Bluetooth connections."""
        request = await args.get_request_async()
        if request is not None:
            packet = self.handler.build_announce()
            if request.offset > len(packet):
                request.respond_with_protocol_error(7)
            else:
                request.respond_with_value(_buffer(packet[request.offset:]))

    def detach(self, address):
        """Detach the current state for Windows incoming Bluetooth connections."""
        link = self.links.pop(address, None)
        if link:
            link.is_connected = False
            with contextlib.suppress(Exception):
                link.subscriber.session.maintain_connection = False
                link.subscriber.session.close()
            self.handler._disconnected(link)
            self.handler.advertised_peers.pop(address, None)
            self.handler.peer_ids.pop(address, None)

    async def _release(self):
        """Release owned native GATT resources and callback registrations."""
        with self._request_lock:
            self._accept_requests = False
            queued = tuple(self._queued_requests.values())
            self._queued_requests.clear()
            self._reserved -= len(queued)
        for handle, deferral in queued:
            handle.cancel()
            self._complete_deferral(deferral)
        if self.provider:
            with contextlib.suppress(Exception):
                self.provider.stop_advertising()
        if self.characteristic:
            for method, token in self._tokens:
                with contextlib.suppress(Exception):
                    getattr(self.characteristic, method)(token)
        self._tokens.clear()
        for address in list(self.links):
            self.detach(address)
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*list(self._tasks), return_exceptions=True)
        self._tasks.clear()
        self.characteristic = self.provider = None
        self._advertising_parameters = None

    async def stop(self):
        """Stop owned Windows incoming Bluetooth connections work and release its resources."""
        self.closed = True
        self._stop.set()
        await self._release()
