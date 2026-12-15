"""Relay exclusions must not become chat exclusions or trust nicknames."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from PySide6.QtCore import Qt

import bridge
from relay_blocklist import RelayBlocklist
from gui.core.events import ClientStateEvent
from gui.core.session import EngineConfig
from gui.window import MainWindow
from gui.core.search import Finder
from qt_test_app import APP


PHONE = dict(peer='a' * 16, signing_pub=b'k' * 32, nickname='Owner',
             address='AA:BB:CC:DD:EE:01', verified=True)


class RelayBlocklistTests(unittest.TestCase):
    def test_rename_and_address_rotation_do_not_remove_identity_block(self):
        """Regression coverage: rename and address rotation do not remove identity block."""
        policy = RelayBlocklist([PHONE])
        self.assertTrue(policy.blocked(PHONE['peer'], b'k' * 32, ['11:22:33:44:55:66']))
        self.assertTrue(policy.blocked('b' * 16, b'k' * 32))
        self.assertFalse(policy.blocked('b' * 16, b'x' * 32))

    def test_mac_alias_catches_changed_identity_at_same_address(self):
        """Regression coverage: mac alias catches changed identity at same address."""
        policy = RelayBlocklist([PHONE])
        self.assertTrue(policy.blocked('b' * 16, b'x' * 32, ['aa-bb-cc-dd-ee-01']))
        self.assertFalse(policy.blocked('b' * 16, b'x' * 32, ['00:00:00:00:00:00']))

    def test_missing_key_is_rejected_and_returned_entries_are_copies(self):
        """Regression coverage: missing key is rejected and returned entries are copies."""
        with self.assertRaises(ValueError):
            RelayBlocklist([dict(peer='a' * 16)])
        policy = RelayBlocklist([PHONE])
        policy.entries()[0]['addresses'].clear()
        self.assertTrue(policy.blocked('b' * 16, addresses=[PHONE['address']]))

    def test_all_and_manual_forwarding_cannot_override_block(self):
        """Regression coverage: all and manual forwarding cannot override block."""
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        ble = bridge.BitchatBLEHandler(loop, 'test', client_mode=True)
        ble.relay_blocklist = RelayBlocklist([PHONE])
        ble.set_forward_mode('all')
        self.assertFalse(ble.may_forward(PHONE['peer']))
        ble._on_bitchat_text('hello', 'new nickname', PHONE['peer'])
        self.assertFalse(ble.history_bitchat)
        ble._on_bitchat_text('allowed', 'Owner', 'b' * 16)
        self.assertEqual(len(ble.history_bitchat), 1)
        mesh = bridge.MeshtasticHandler(loop, {})
        mesh.set_ble_handler(ble)
        mesh.interface = Mock()
        entry = dict(history=dict(peer=PHONE['peer']), sealed=bridge.seal_text('previously queued'), channel=0)
        self.assertFalse(mesh._send_entry(entry))
        mesh.interface.sendText.assert_not_called()

    def test_gui_persists_encrypted_block_and_keeps_chat_rosters(self):
        """Regression coverage: gui persists encrypted block and keeps chat rosters."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'MeshBridge.config'
            cfg = EngineConfig(config_path=str(path))
            window = MainWindow(cfg, autostart=False, finder=Finder())
            try:
                event = ClientStateEvent('Admin', 'c' * 16, True, (PHONE,), neighbors=(PHONE,))
                window.receive(event)
                item = window.blocklist.list.item(0)
                item.setCheckState(Qt.CheckState.Checked)
                self.assertTrue(RelayBlocklist(bridge.load_config(str(path))['relay_blocklist']).blocked(PHONE['peer']))
                self.assertNotIn(PHONE['peer'].encode(), path.read_bytes())
                self.assertNotIn(PHONE['address'].encode(), path.read_bytes())
                from gui.main import build_config
                restored = build_config(['--config', str(path)])
                self.assertTrue(RelayBlocklist(restored.relay_blocklist).blocked(PHONE['peer']))
                self.assertEqual(window.public_chat.roster.list.count(), 1)
                self.assertEqual(window.chat.roster.list.count(), 1)
                window._relabel()
                self.assertEqual(window.blocklist.list.item(0).checkState(), Qt.CheckState.Checked)
                window.blocklist.list.item(0).setCheckState(Qt.CheckState.Unchecked)
                self.assertEqual(bridge.load_config(str(path))['relay_blocklist'], [])
            finally:
                window.close()
