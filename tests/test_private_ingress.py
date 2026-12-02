"""Regression checks for private ingress."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from private_ingress import PrivateIngress


class PrivateIngressTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_peer_cannot_fill_the_global_budget(self):
        """Regression coverage: one peer cannot fill the global budget."""
        ingress = PrivateIngress(AsyncMock())
        accepted = sum(ingress.submit('sender', 0x11, b'x' * 20, 0) for _ in range(256))
        self.assertEqual(accepted, ingress.MAX_PER_PEER)
        self.assertTrue(ingress.submit('other', 0x11, b'x' * 20, 0))
        self.assertLessEqual(ingress.pending, ingress.MAX_PACKETS)

    async def test_sybil_and_byte_budgets_remain_bounded(self):
        """Regression coverage: sybil and byte budgets remain bounded."""
        ingress = PrivateIngress(AsyncMock())
        for index in range(256):
            ingress.submit(str(index), 0x11, b'x' * 16404, 0)
        self.assertLessEqual(ingress.pending, ingress.MAX_PACKETS)
        self.assertLessEqual(ingress.bytes_pending, ingress.MAX_BYTES)
        self.assertGreater(ingress.dropped, 0)

    async def test_blocked_peer_does_not_block_other_peers_and_each_peer_stays_ordered(self):
        """Regression coverage: blocked peer does not block other peers and each peer stays ordered."""
        blocked = asyncio.Event()
        first_started = asyncio.Event()
        other_completed = asyncio.Event()
        received = []
        async def receive(peer, kind, payload, generation):
            """Receive the current state for test blocked peer does not block other peers and each peer stays ordered."""
            if peer == 'first':
                first_started.set()
                await blocked.wait()
            received.append((peer, payload[-1]))
            if peer == 'other':
                other_completed.set()
        ingress = PrivateIngress(receive)
        for number in range(8):
            ingress.submit('first', 0x11, b'x' * 20 + bytes([number]), 0)
        ingress.submit('other', 0x11, b'x' * 20, 0)
        task = asyncio.create_task(ingress.run())
        try:
            await asyncio.wait_for(first_started.wait(), 1)
            await asyncio.wait_for(other_completed.wait(), 1)
            self.assertEqual(received, [('other', ord('x'))])
            blocked.set()
            await asyncio.wait_for(ingress._ready.join(), 1)
            self.assertEqual([number for peer, number in received if peer == 'first'], list(range(8)))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.assertEqual((ingress.pending, ingress.bytes_pending), (0, 0))
        self.assertFalse(ingress.submit('late', 0x11, b'x' * 20, 0))

    async def test_malformed_frames_never_reach_crypto_and_overload_logs_are_throttled(self):
        """Regression coverage: malformed frames never reach crypto and overload logs are throttled."""
        receive = AsyncMock()
        ingress = PrivateIngress(receive)
        with patch('private_ingress.monotonic', return_value=1), patch('private_ingress.log.warning') as warning:
            for _ in range(1000):
                self.assertFalse(ingress.submit('sender', 0x11, b'x', 0))
            warning.assert_called_once()
        receive.assert_not_awaited()
        self.assertEqual(ingress.pending, 0)

    async def test_handler_failure_does_not_stop_remaining_work(self):
        """Regression coverage: handler failure does not stop remaining work."""
        receive = AsyncMock(side_effect=[ValueError('synthetic'), None])
        ingress = PrivateIngress(receive)
        for _ in range(2):
            ingress.submit('sender', 0x11, b'x' * 20, 0)
        task = asyncio.create_task(ingress.run())
        try:
            await asyncio.wait_for(ingress._ready.join(), 1)
            self.assertEqual(receive.await_count, 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
