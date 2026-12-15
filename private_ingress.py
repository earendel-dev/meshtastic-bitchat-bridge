"""Bounded, fair per-peer scheduling for private protocol frames."""
import asyncio
from collections import deque
import logging
from time import monotonic

from bitchat_wire import PRIVATE_PAYLOAD_BOUNDS

log = logging.getLogger(__name__)


class PrivateIngress:
    MAX_PACKETS = 64
    MAX_PER_PEER = 8
    MAX_BYTES = 256 * 1024
    WORKERS = 4

    def __init__(self, receive):
        """Initialize Private Ingress state and its owned resources."""
        self.receive = receive
        self._ready = asyncio.Queue(maxsize=self.MAX_PACKETS)
        self._queues = {}
        self._counts = {}
        self._scheduled = set()
        self.pending = self.bytes_pending = self.dropped = 0
        self.closed = False
        self._last_drop_log = float('-inf')

    def submit(self, peer, kind, payload, generation):
        """Queue a private frame only within global, per-peer and byte limits."""
        if self.closed:
            return False
        size = len(payload)
        bounds = PRIVATE_PAYLOAD_BOUNDS.get(kind)
        valid = bounds is not None and bounds[0] <= size <= bounds[1]
        if (not valid or self.pending >= self.MAX_PACKETS
                or self._counts.get(peer, 0) >= self.MAX_PER_PEER
                or self.bytes_pending + size > self.MAX_BYTES):
            self.dropped += 1
            now = monotonic()
            if now - self._last_drop_log >= 5:
                log.warning('Private ingress rejected malformed or excess traffic; total drops: %d', self.dropped)
                self._last_drop_log = now
            return False
        self._queues.setdefault(peer, deque()).append((kind, bytes(payload), generation))
        self._counts[peer] = self._counts.get(peer, 0) + 1
        self.pending += 1
        self.bytes_pending += size
        if peer not in self._scheduled:
            self._scheduled.add(peer)
            self._ready.put_nowait(peer)
        return True

    async def _worker(self):
        """Process private frames fairly without blocking the scanner."""
        while True:
            peer = await self._ready.get()
            kind, payload, generation = self._queues[peer].popleft()
            try:
                await self.receive(peer, kind, payload, generation)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception('Private receive operation failed')
            finally:
                self.pending -= 1
                self.bytes_pending -= len(payload)
                self._counts[peer] -= 1
                if self._queues[peer]:
                    self._ready.put_nowait(peer)
                else:
                    self._queues.pop(peer)
                    self._counts.pop(peer)
                    self._scheduled.discard(peer)
                self._ready.task_done()

    async def run(self):
        """Own the bounded private-ingress workers until cancellation."""
        workers = [asyncio.create_task(self._worker()) for _ in range(self.WORKERS)]
        try:
            await asyncio.gather(*workers)
        finally:
            self.closed = True
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            self._queues.clear()
            self._counts.clear()
            self._scheduled.clear()
            while not self._ready.empty():
                self._ready.get_nowait()
                self._ready.task_done()
            self.pending = self.bytes_pending = 0

    def close(self):
        """Reject new frames and clear queued private work."""
        self.closed = True
