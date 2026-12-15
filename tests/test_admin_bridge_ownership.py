"""Verify the actual Bitchat radio handler can share an administrator connection."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import bridge
from meshtastic_admin import RadioChat
from test_meshtastic_admin import InterfaceFixture
from radio_ownership import active_selections, endpoint


class BridgeOwnershipTests(unittest.TestCase):
    def test_private_reconnect_rejects_replaced_radio_and_preserves_pending_work(self):
        original, replacement, recovered = InterfaceFixture(), InterfaceFixture(40), InterfaceFixture()
        loop = asyncio.new_event_loop()
        mesh = bridge.MeshtasticHandler(loop, dict(kind='tcp', target='fixture-reconnect'))
        mesh.private_required = True
        pending = dict(sealed=bridge.seal_text('retained'))
        try:
            with patch.object(mesh, '_open_interface', side_effect=(original, replacement, recovered)), \
                    patch.object(mesh, 'flush_texts', new_callable=AsyncMock):
                self.assertTrue(mesh._try_connect())
                mesh._cleanup_interface()
                mesh.pending_texts.append(pending)
                self.assertFalse(mesh._try_connect())
                self.assertIsNone(mesh.interface)
                self.assertEqual(replacement.closed, 1)
                self.assertFalse(replacement.sent)
                self.assertTrue(mesh._try_connect())
                loop.run_until_complete(asyncio.sleep(0))
                self.assertIs(mesh.interface, recovered)
                self.assertEqual(list(mesh.pending_texts), [pending])
        finally:
            mesh.stop()
            loop.close()

    def test_bridge_stop_preserves_admin_and_admin_text_does_not_enter_bridge_buffer(self):
        """The actual private handler leases one SDK connection without sharing message queues."""
        interface = InterfaceFixture()
        selection = dict(kind='tcp', target='fixture-shared-bridge')
        loop = asyncio.new_event_loop()
        chat = RadioChat()
        mesh = bridge.MeshtasticHandler(loop, selection)
        mesh.private_required = True
        mesh.set_chat_target(dict(kind='dm', node=20))
        try:
            with patch('meshtastic_admin.open_radio', return_value=interface), \
                    patch('bridge._try_meshtastic_tcp', side_effect=AssertionError('Second connection')):
                chat.connect(selection)
                self.assertTrue(mesh._try_connect())
                self.assertIs(mesh.interface, chat.interface)
                chat.send(dict(kind='channel', index=0), 'administrator public text', 10)
                self.assertEqual(list(mesh.pending_texts), [])
                self.assertEqual(list(mesh.history_lora), [])
                mesh.stop()
                self.assertTrue(chat.snapshot()['connected'])
                self.assertEqual(interface.closed, 0)
        finally:
            mesh.stop()
            chat.close()
            loop.close()
        self.assertEqual(interface.closed, 1)
        self.assertNotIn(endpoint(selection), {endpoint(row) for row in active_selections()})


if __name__ == '__main__':
    unittest.main()
