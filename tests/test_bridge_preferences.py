"""Verify that obsolete public configuration cannot revive a broadcast bridge."""
from pathlib import Path
import tempfile
import unittest

import bridge
import secure_config
from bridge_preferences import normalize_config, private_choices


class PrivateBridgePreferencesTests(unittest.TestCase):
    def test_public_fields_and_endpoint_drafts_are_discarded(self):
        """Migration preserves administrator data while requiring new private endpoint choices."""
        values = dict(client_identity={'marker': 'keep'}, internet_contacts={'trusted': {}},
                      bitchat_forward='all', full_sync=True, chat=dict(kind='dm', node=123),
                      gui_session=dict(phone=dict(peer='a' * 16), chat=dict(kind='all'),
                          sync=dict(bridge_kind='public', public=dict(sources='all'))))
        result = normalize_config(values)
        self.assertNotIn('bitchat_forward', result)
        self.assertNotIn('full_sync', result)
        self.assertIsNone(result['chat'])
        self.assertNotIn('phone', result['gui_session'])
        self.assertNotIn('public', result['gui_session']['sync'])
        self.assertEqual(result['client_identity'], values['client_identity'])
        self.assertEqual(result['internet_contacts'], values['internet_contacts'])

    def test_private_choices_keep_endpoint_ids_and_timing(self):
        """Compatible private sessions survive normalization without a public policy branch."""
        result = private_choices(dict(phone=dict(peer='a' * 16), chat=dict(kind='dm', node=123),
            sync=dict(bridge_kind='private', private=dict(mode='once', interval=90))))
        self.assertEqual(result['chat'], dict(kind='dm', node=123))
        self.assertEqual(result['phone']['peer'], 'a' * 16)
        self.assertEqual(result['sync']['mode'], 'once')

    def test_saved_protected_file_contains_no_public_forwarding_settings(self):
        """Normal saving removes stale fields from the actual encrypted configuration."""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'settings.config')
            bridge.save_config(path, dict(bitchat_forward='all', full_sync=True, chat=dict(kind='all')))
            document, protected = secure_config.read(path)
            self.assertTrue(protected)
            self.assertNotIn('bitchat_forward', document)
            self.assertNotIn('full_sync', document)
            self.assertIsNone(document['chat'])
            secure_config.forget(path)

    def test_loading_retires_old_policy_fields_in_the_protected_file(self):
        """An existing protected profile is cleaned without requiring a new identity or Wipe."""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'settings.config')
            secure_config.write(path, dict(name='MeshBridge1234', bitchat_forward='all',
                chat=dict(kind='all'), client_identity={'marker': 'keep'}))
            bridge.load_config(path)
            document, protected = secure_config.read(path)
            self.assertTrue(protected)
            self.assertNotIn('bitchat_forward', document)
            self.assertEqual(document['client_identity'], {'marker': 'keep'})
            self.assertEqual(document['name'], 'MeshBridge1234')
            secure_config.forget(path)
