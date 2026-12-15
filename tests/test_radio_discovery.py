"""Verify passive discovery and fallback coverage without probing real devices."""
import asyncio
import ipaddress
import os
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import bridge
import radio_discovery
from zeroconf import ServiceStateChange


NETWORKS = [dict(ip='192.168.42.2', network=ipaddress.ip_network('192.168.42.0/24'))]


class PassiveDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_progressive_record_and_cancellation_close_browser_and_socket(self):
        """One service can be offered before browse expiry; cancellation frees resources."""
        zeroconf = Mock(zeroconf=object(), async_close=AsyncMock())
        browser = Mock(async_cancel=AsyncMock())
        info = Mock(port=4404)
        info.get_name.return_value = 'Radio'
        info.parsed_addresses.return_value = ['192.168.42.63']
        info.async_request = AsyncMock(return_value=True)
        ready, found = asyncio.Event(), []
        def start_browser(zc, service, handlers):
            """Deliver a DNS-SD event through the real resolver task boundary."""
            handlers[0](zc, service, 'Radio.' + service, ServiceStateChange.Added)
            return browser
        def offered(record):
            """Observe results before the long-running browse is cancelled."""
            found.append(record)
            ready.set()
        with patch.object(radio_discovery, 'AsyncZeroconf', return_value=zeroconf), \
                patch.object(radio_discovery, 'AsyncServiceBrowser', side_effect=start_browser), \
                patch.object(radio_discovery, 'AsyncServiceInfo', return_value=info):
            task = asyncio.create_task(radio_discovery.discover(NETWORKS, seconds=60, on_found=offered))
            await asyncio.wait_for(ready.wait(), 1)
            self.assertFalse(task.done())
            self.assertEqual(found, [dict(host='192.168.42.63', port=4404, name='Radio')])
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        browser.async_cancel.assert_awaited_once()
        zeroconf.async_close.assert_awaited_once()

    async def test_empty_interfaces_do_not_open_mdns(self):
        """Disconnected hosts must not bind discovery to every network adapter."""
        with patch.object(radio_discovery, 'AsyncZeroconf') as create:
            self.assertEqual(await radio_discovery.discover([]), [])
            create.assert_not_called()


class FallbackDiscoveryTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt', 'Windows system directory')
    def test_adapter_description_uses_system_powershell(self):
        """Keep executable resolution independent of writable search paths."""
        reply = SimpleNamespace(stdout=b'Fixture|Fixture adapter\n')
        with patch.dict(os.environ, {'PATH': r'C:\fixture', 'SystemRoot': r'C:\fixture'}), \
                patch.object(bridge.subprocess, 'run', return_value=reply) as run:
            self.assertEqual(bridge._iface_descriptions(), {'Fixture': 'Fixture adapter'})
        executable = Path(run.call_args.args[0][0])
        self.assertTrue(executable.is_absolute() and executable.is_file())
        self.assertEqual(executable.parts[-3:], ('WindowsPowerShell', 'v1.0', 'powershell.exe'))

    def test_mdns_owner_name_replaces_service_label_and_second_lan_wave_runs(self):
        """Owner identity replaces generic advertisements without losing slow LAN radios."""
        partial = []
        async def mdns(networks, excluded, on_found):
            """Advertise a radio on a custom port without opening a TCP socket."""
            on_found(dict(host='192.168.42.63', port=4404, name='Radio'))
            return [('192.168.42.63', 4404)]
        sweep = AsyncMock(side_effect=[['192.168.42.61'], ['192.168.42.64']])
        def verify(hosts, port):
            """Return protocol identities only for the hosts explicitly probed."""
            return [(host, 'Verified radio') for host in hosts]
        with patch('bridge.connected_networks', return_value=NETWORKS), \
                patch('radio_discovery.discover', side_effect=mdns), \
                patch('bridge._scan_lan', sweep), patch('bridge._verify_hosts', side_effect=verify) as probes:
            rows = bridge.scan_wifi_devices_quiet(exclude_hosts=['192.168.42.60'], on_found=partial.append)
        self.assertEqual({row['target'] for row in rows}, {'192.168.42.61', '192.168.42.63', '192.168.42.64'})
        self.assertEqual(len(partial), 2)
        self.assertEqual(partial[0][0]['port'], 4404)
        self.assertTrue(partial[1][0]['label'].startswith('Verified radio —'))
        self.assertEqual(sweep.await_count, 2)
        for call in sweep.call_args_list:
            self.assertIn('192.168.42.63', call.kwargs['skip'])
            self.assertIn('192.168.42.60', call.kwargs['skip'])
        self.assertEqual({host for call in probes.call_args_list for host in call.args[0]}, {'192.168.42.61', '192.168.42.63', '192.168.42.64'})
        self.assertIn((['192.168.42.63'], 4404), [call.args for call in probes.call_args_list])

    def test_busy_advertised_radio_retains_passive_hint(self):
        """A radio already owned by another client can still appear in discovery."""
        async def mdns(networks, excluded, on_found):
            """Return a live service hint and its progressive row."""
            on_found(dict(host='192.168.42.63', port=4403, name='Radio'))
            return [('192.168.42.63', 4403)]
        with patch('bridge.connected_networks', return_value=NETWORKS), \
                patch('radio_discovery.discover', side_effect=mdns), \
                patch('bridge._scan_lan', new=AsyncMock(return_value=[])), \
                patch('bridge._verify_hosts', return_value=[]) as probes:
            rows = bridge.scan_wifi_devices_quiet()
        probes.assert_called_once_with(['192.168.42.63'], 4403)
        self.assertEqual(rows[0]['discovery'], 'mdns')
