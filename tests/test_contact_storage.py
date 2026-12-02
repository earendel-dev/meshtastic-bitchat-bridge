"""Verify Bitchat contact persistence, migration and explicit removal without starting transports."""
import asyncio
from pathlib import Path
import tempfile
import unittest

import bridge
from gui.core.desktop import DesktopSession
from gui.core.session import EngineConfig
from gui.pages.contacts import ContactsPage, contact_rows
from qt_test_app import APP


class ContactStorageTests(unittest.TestCase):
    """Exercise the actual saved-profile and protocol-owner boundaries."""
    def contact(self, peer='a' * 16):
        """Return a known signed identity with no invented device model or add date."""
        return dict(peer=peer, nickname='same <b>name</b>', signing_pub=b'a' * 32,
                    verified=True, target='AA:BB:CC:DD:EE:FF')

    def test_legacy_unknown_dates_and_protected_notes(self):
        """Old contacts retain unknown dates; local notes survive a protected profile round-trip."""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'test.config')
            cfg = EngineConfig(config_path=path, saved_choices=dict(known_phones=[self.contact()]))
            runtime = DesktopSession(cfg)
            row = contact_rows(cfg.contact_book)[0]
            self.assertIsNone(row['added_at'])
            page = ContactsPage(None, runtime, lambda: cfg.saved_choices)
            page._save_note(row, 'private note <tag> \u042f')
            saved = bridge.load_config(path)
            self.assertEqual(saved['contact_book'][row['key']]['note'], 'private note <tag> \u042f')
            self.assertNotIn(b'private note', Path(path).read_bytes())
            page.deleteLater()
            APP.processEvents()

    def test_deleted_contact_is_not_saved_again_by_discovery_or_old_choices(self):
        """An explicitly empty persisted book differs from a legacy profile requiring migration."""
        first, second = self.contact(), self.contact('b' * 16)
        cfg = EngineConfig(saved_choices=dict(known_phones=[first, second]),
                           internet_contacts={'a' * 16: first})
        runtime = DesktopSession(cfg)
        async def remove():
            """Reject stale keys and delete only the displayed identity on its owner loop."""
            with self.assertRaises(ValueError):
                await runtime.forget_contact('a' * 16, 'wrong-key')
            self.assertEqual(len(cfg.contact_book), 2)
            await runtime.forget_contact('a' * 16, (b'a' * 32).hex())
        asyncio.run(remove())
        self.assertNotIn('a' * 16, cfg.contact_book)
        self.assertNotIn('a' * 16, cfg.internet_contacts)
        self.assertIn('b' * 16, cfg.contact_book)
        restarted = DesktopSession(EngineConfig(contact_book={}, saved_choices=dict(known_phones=[first])))
        self.assertEqual(restarted.cfg.contact_book, {})
        observed, = contact_rows({}, live=[first])
        self.assertEqual(observed['key'], first['peer'])
        self.assertFalse(observed['saved'])
        self.assertTrue(observed['blockable'])
        self.assertEqual(restarted.cfg.contact_book, {})

    def test_blocking_observed_identity_survives_restart_without_saving_contact(self):
        """Keep a persisted relay exclusion separate from explicit contact storage."""
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'test.config')
            cfg = EngineConfig(config_path=path, contact_book={})
            runtime = DesktopSession(cfg)
            observed = self.contact()
            runtime.update_relay_blocks([observed])
            saved = bridge.load_config(path)
            restored = DesktopSession(EngineConfig(contact_book=saved['contact_book'],
                                                   relay_blocklist=saved['relay_blocklist']))
            self.assertEqual(restored.cfg.contact_book, {})
            self.assertTrue(restored._public_author_blocked(observed['peer']))
            row, = contact_rows(restored.cfg.contact_book, blocked=restored.cfg.relay_blocklist)
            self.assertFalse(row['saved'])

    def test_local_contact_removal_works_without_a_client_or_phone(self):
        """Remove saved and cached offline identities without opening Bluetooth."""
        old = dict(self.contact(), added_at=100)
        recent = dict(self.contact('b' * 16), added_at=200)
        cached = dict(self.contact('c' * 16), state='offline')
        runtime = DesktopSession(EngineConfig(contact_book={old['peer']: old, recent['peer']: recent},
                                              saved_choices=dict(known_phones=[cached])))
        showing = contact_rows(runtime.cfg.contact_book, [cached])
        reviewed = [row for row in showing if row['saved']]
        self.assertEqual(runtime.forget_contacts_offline(reviewed, 150),
                         dict(deleted=[old['peer']], failed=1))
        self.assertIn(recent['peer'], runtime.cfg.contact_book)
        observed = next(row for row in showing if row['key'] == cached['peer'])
        self.assertTrue(observed['deletable'])
        self.assertEqual(runtime.forget_contacts_offline([dict(observed, discovered=True)])['deleted'],
                         [cached['peer']])
        self.assertEqual(runtime.cfg.saved_choices['known_phones'], [])

    def test_memory_only_note_does_not_write_profile(self):
        """A saved note in a temporary session lives only in the current runtime book."""
        cfg = EngineConfig(privacy_mode=True, contact_book={'a' * 16: self.contact()})
        runtime = DesktopSession(cfg)
        page = ContactsPage(None, runtime, lambda: {})
        row = contact_rows(cfg.contact_book)[0]
        page._save_note(row, 'RAM-only note')
        self.assertEqual(cfg.contact_book[row['key']]['note'], 'RAM-only note')
        self.assertIsNone(cfg.config_path)
        page.deleteLater()
        APP.processEvents()
