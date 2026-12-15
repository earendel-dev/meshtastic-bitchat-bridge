"""Continuous BLE discovery with bounded candidates and independent attachment.

Inspired by Witchat's maintained scan and per-device retry policy. Advertisements
are routing hints; only the handler's signed announce exposes a named phone.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import contextlib
import logging
import re
import time

log = logging.getLogger(__name__)


def radio_address(value):
    """Remote MAC from a scan address or a Windows BluetoothLE device ID.

    Used only to avoid a second link to an already authenticated endpoint.
    Authentication still uses the signed Noise identity, never the MAC.
    """
    matches = re.findall(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}', str(value).lower())
    return matches[-1] if matches else None


class AttachBackoff:
    def __init__(self, limit=256):
        """Initialize Attach Backoff state and its owned resources."""
        self.limit = limit
        self.entries = OrderedDict()

    def ready(self, address, now):
        """Report whether an observed endpoint is eligible for another attach attempt."""
        return now >= self.entries.get(address, (0, 0))[0]

    def failed(self, address, now):
        """Increase bounded per-endpoint retry delay after a failed connection."""
        failures = min(7, self.entries.get(address, (0, 0))[1] + 1)
        delay = min(300, 6 * 2 ** (failures - 1))
        self.entries[address] = (now + delay, failures)
        self.entries.move_to_end(address)
        while len(self.entries) > self.limit:
            self.entries.popitem(last=False)
        return delay

    def succeeded(self, address):
        """Reset endpoint retry state after a successful authenticated connection."""
        self.entries.pop(address, None)


class PhoneDiscovery:
    MAX_CANDIDATES = 256
    CANDIDATE_SECONDS = 45
    DEAF_SECONDS = 60
    STARTUP_RETRY_SECONDS = 12

    def __init__(self, handler, scanner_factory, clock=time.monotonic):
        """Initialize Phone Discovery state and its owned resources."""
        self.handler = handler
        self.scanner_factory = scanner_factory
        self.clock = clock
        self.candidates = OrderedDict()
        self.backoff = AttachBackoff()
        self.attempted = getattr(handler, '_recovery_attempted', OrderedDict())
        handler._recovery_attempted = self.attempted
        self.changed = asyncio.Event()
        self.last_advertisement = clock()
        self._stopped = False

    def observed(self, device, adv):
        """Merge a current advertisement into bounded endpoint observations."""
        if self._stopped or self.handler._stopping:
            return
        self.last_advertisement = self.clock()
        if not self.handler._is_bitchat(device, adv):
            return
        hint = self.handler._advertised_peer(adv)
        if hint == self.handler.my_id.hex():
            return
        address = device.address
        self.candidates[address] = (device, adv, self.clock())
        self.candidates.move_to_end(address)
        while len(self.candidates) > self.MAX_CANDIDATES:
            self.candidates.popitem(last=False)
        self.handler.advertised_peers[address] = hint
        # Keep auxiliary native endpoint hints bounded too.
        self.handler.endpoint_info[address] = {'address': address, 'rssi': getattr(adv, 'rssi', None)}
        for mapping in (self.handler.advertised_peers, self.handler.endpoint_info):
            while len(mapping) > self.MAX_CANDIDATES:
                mapping.pop(next(iter(mapping)))
        self.changed.set()

    def snapshot(self):
        """Return current candidates without treating stale names as live advertisements."""
        now = self.clock()
        for address, (_, _, seen) in list(self.candidates.items()):
            if now - seen > self.CANDIDATE_SECONDS:
                del self.candidates[address]
        return [dict(self.handler.endpoint_info.get(device.address, {}),
                     target=device.address, peer=self.handler._advertised_peer(adv),
                     last_seen=seen, verified=False)
                for device, adv, seen in self.candidates.values()]

    async def attach(self):
        """Connect eligible endpoints without stopping continuous discovery."""
        while not self.handler._stopping:
            self.changed.clear()
            self.snapshot()
            connected = self.handler.connected
            active_addresses = {radio_address(address) for address in connected} - {None}
            peers = {self.handler.peer_ids.get(address) for address in connected}
            options = [(device, adv) for device, adv, _ in self.candidates.values()
                       if device.address not in connected and device.address not in self.handler.connecting
                       and radio_address(device.address) not in active_addresses
                       and (getattr(self.handler, 'watchdog_enabled', True) or
                            (self.handler._advertised_peer(adv) or device.address) not in self.attempted)
                       and self.backoff.ready(device.address, self.clock())
                       and not (self.handler._advertised_peer(adv)
                                and self.handler._advertised_peer(adv) in peers)]
            options.sort(key=lambda pair: (
                self.handler._advertised_peer(pair[1]) != self.handler.bound_peer,
                -getattr(pair[1], 'rssi', -999)))
            if options and len(connected) < 8:
                device, advertisement = options[0]
                token = self.handler._advertised_peer(advertisement) or device.address
                self.attempted[token] = None
                self.attempted.move_to_end(token)
                while len(self.attempted) > self.MAX_CANDIDATES:
                    self.attempted.popitem(last=False)
                # Attachment is serialized; the native scanner keeps receiving
                # advertisements while a slow phone opens its GATT service.
                await self.handler.connect(device)
                if device.address in connected:
                    self.backoff.succeeded(device.address)
                else:
                    self.backoff.failed(device.address, self.clock())
                continue
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.changed.wait(), timeout=0.5)

    async def run(self):
        """Keep the scanner active while independently supervising connection attempts."""
        worker = asyncio.create_task(self.attach())
        startup_retry = True
        try:
            while not self.handler._stopping:
                scanner = self.scanner_factory(detection_callback=self.observed, scanning_mode='active')
                try:
                    await asyncio.wait_for(scanner.start(), timeout=10)
                    self.last_advertisement = started = self.clock()
                    while not self.handler._stopping and not worker.done():
                        if self.handler.neighbor_callback:
                            self.handler.neighbor_callback(self.snapshot())
                        if startup_retry and self.clock() - started >= self.STARTUP_RETRY_SECONDS:
                            startup_retry = False
                            if (getattr(self.handler, 'watchdog_enabled', True)
                                    and not self.candidates and not self.handler.connected):
                                break
                        # A radio hearing nothing at all gets a scan restart,
                        # without touching existing GATT links or advertising.
                        if getattr(self.handler, 'watchdog_enabled', True) and self.clock() - self.last_advertisement > self.DEAF_SECONDS:
                            log.warning('BLE scanner heard no advertisements; restarting scan')
                            break
                        await asyncio.sleep(0.5)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.warning('Continuous Bluetooth scan failed; retry scheduled', exc_info=True)
                finally:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(scanner.stop(), timeout=10)
                if worker.done():
                    await worker
                    return
                while not self.handler._stopping and not getattr(self.handler, 'watchdog_enabled', True):
                    await asyncio.sleep(1)
                await asyncio.sleep(2)
        finally:
            self._stopped = True
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
