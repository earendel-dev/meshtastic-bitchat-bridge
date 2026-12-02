"""Regression checks for advertising recovery."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from windows_peripheral import WindowsPeripheral


class AdvertisingRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepare isolated fixtures for Advertising Recovery Tests."""
        self.handler = SimpleNamespace(loop=asyncio.get_running_loop(), connected={}, my_id=b'identity')
        self.server = WindowsPeripheral(self.handler)
        self.provider = Mock(advertisement_status=2)
        self.server.provider = self.provider
        self.server._advertising_parameters = object()
        self.server._advertising_started = 0

    async def test_idle_started_advertisement_is_refreshed_without_identity_or_service_replacement(self):
        """Regression coverage: idle started advertisement is refreshed without identity or service replacement."""
        with patch('windows_peripheral.monotonic', return_value=61):
            await self.server._check_advertising()
        self.provider.stop_advertising.assert_called_once()
        self.provider.start_advertising.assert_called_once_with(self.server._advertising_parameters)
        self.assertIs(self.server.provider, self.provider)
        self.assertEqual(self.handler.my_id, b'identity')

    async def test_active_links_are_never_restarted_even_after_a_long_idle_period(self):
        """Regression coverage: active links are never restarted even after a long idle period."""
        link = SimpleNamespace(is_connected=True, disconnect=Mock())
        self.handler.connected['phone'] = link
        self.server.links['phone'] = link
        with patch('windows_peripheral.monotonic', return_value=61):
            await self.server._check_advertising()
        self.provider.stop_advertising.assert_not_called()
        with patch('windows_peripheral.monotonic', return_value=301):
            await self.server._check_advertising()
        self.provider.start_advertising.assert_not_called()
        self.provider.stop_advertising.assert_not_called()
        self.provider.update_advertising_parameters.assert_called_once_with(self.server._advertising_parameters)
        self.assertTrue(link.is_connected)
        link.disconnect.assert_not_called()
        self.assertIs(self.server.links['phone'], link)

    async def test_partial_advertisement_is_degraded_and_retried(self):
        """Regression coverage: partial advertisement is degraded and retried."""
        self.provider.advertisement_status = 4
        self.assertFalse(self.server.advertising)
        with patch('windows_peripheral.monotonic', return_value=61):
            await self.server._check_advertising()
        self.provider.start_advertising.assert_called_once()
        self.provider.advertisement_status = 2
        self.assertTrue(self.server.advertising)

    async def test_stop_during_refresh_does_not_restart_advertising(self):
        """Regression coverage: stop during refresh does not restart advertising."""
        self.server._stop.set()
        await self.server._renew_advertising()
        self.provider.stop_advertising.assert_called_once()
        self.provider.start_advertising.assert_not_called()

    async def test_aborted_advertising_requests_full_service_recovery(self):
        """Regression coverage: aborted advertising requests full service recovery."""
        self.provider.advertisement_status = 3
        with self.assertRaises(OSError):
            await self.server._check_advertising()

    async def test_async_advertisement_start_has_a_bounded_grace_period(self):
        """Regression coverage: async advertisement start has a bounded grace period."""
        self.provider.advertisement_status = 0
        with patch('windows_peripheral.monotonic', return_value=2):
            await self.server._check_advertising()
        self.provider.stop_advertising.assert_not_called()
        with patch('windows_peripheral.monotonic', return_value=6):
            with self.assertRaises(OSError):
                await self.server._check_advertising()

    async def test_stopped_advertisement_resumes_without_releasing_active_links(self):
        """Regression coverage: stopped advertisement resumes without releasing active links."""
        self.handler.connected['phone'] = object()
        self.provider.advertisement_status = 1
        with patch('windows_peripheral.monotonic', return_value=61):
            await self.server._check_advertising()
        self.provider.start_advertising.assert_called_once_with(self.server._advertising_parameters)
        self.provider.stop_advertising.assert_not_called()
        self.assertIn('phone', self.handler.connected)

    async def test_older_windows_without_in_place_update_never_stops_a_working_link(self):
        """Regression coverage: older windows without in place update never stops a working link."""
        self.handler.connected['phone'] = object()
        self.provider.update_advertising_parameters = None
        with patch('windows_peripheral.monotonic', return_value=301):
            await self.server._check_advertising()
        self.provider.stop_advertising.assert_not_called()
        self.provider.start_advertising.assert_not_called()

    async def test_in_place_update_failure_never_triggers_destructive_fallback(self):
        """Regression coverage: in place update failure never triggers destructive fallback."""
        self.handler.connected['phone'] = object()
        self.provider.update_advertising_parameters.side_effect = OSError('unavailable')
        with patch('windows_peripheral.monotonic', return_value=301):
            await self.server._check_advertising()
        self.provider.stop_advertising.assert_not_called()
        self.provider.start_advertising.assert_not_called()
