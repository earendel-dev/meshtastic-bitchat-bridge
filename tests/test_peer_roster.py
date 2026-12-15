"""Discovery hints, identity selection and shared desktop participant lists."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest
from PySide6.QtCore import QPoint, Qt

from qt_test_app import APP
from gui.core.events import ClientStateEvent
from gui.pages.chat import ChatPage
from gui.pages.radio import RadioPage
from gui.widgets.peer_roster import PeerRoster, peer_tooltip
from peer_snapshot import neighbors


class NeighborSnapshotTests(unittest.TestCase):
    def test_advertisement_updates_address_without_replacing_verified_identity(self):
        """Regression coverage: advertisement updates address without replacing verified identity."""
        record = dict(peer='a' * 16, nickname='Owner', signing_pub=b'k' * 32,
                      target='old', last_seen=0)
        snapshot = neighbors({record['peer']: record}, [dict(peer=record['peer'],
            nickname='Spoofed', target='new', address='new', last_seen=100)], set(), {'new'}, 100)
        self.assertEqual(len(snapshot), 1)
        self.assertEqual(snapshot[0]['nickname'], 'Owner')
        self.assertEqual(snapshot[0]['signing_pub'], b'k' * 32)
        self.assertEqual(snapshot[0]['target'], 'new')
        self.assertEqual(snapshot[0]['state'], 'connecting')
        self.assertTrue(snapshot[0]['verified'])
        self.assertEqual(record['target'], 'old')

    def test_unnamed_hints_stay_hidden_known_offline_contacts_remain(self):
        """Regression coverage: unnamed hints stay hidden known offline contacts remain."""
        known = dict(peer='known', nickname='Owner', target='old', last_seen=0)
        candidates = [dict(peer='expired', target='gone', last_seen=1),
                      dict(peer='pending', target='pending', last_seen=1)]
        snapshot = neighbors({'known': known}, candidates, set(), {'pending'}, 200)
        self.assertEqual({item['peer'] for item in snapshot}, {'known'})
        self.assertEqual(snapshot[0]['state'], 'offline')

    def test_device_appears_once_only_after_its_real_nickname_arrives(self):
        """Regression coverage: device appears once only after its real nickname arrives."""
        peer = 'a' * 16
        candidates = [dict(peer=peer, target='old', last_seen=100),
                      dict(target='rotated', last_seen=100)]
        self.assertEqual(neighbors({}, candidates, set(), {'old'}, 100), ())
        fallback = {peer: dict(peer=peer, nickname='@' + peer[:8], target='old')}
        self.assertEqual(neighbors(fallback, candidates, {peer}, set(), 100), ())
        known = {peer: dict(peer=peer, nickname='anon7592', target='old', nickname_known=True)}
        snapshot = neighbors(known, candidates, {peer}, set(), 100)
        self.assertEqual(len(snapshot), 1)
        self.assertEqual(snapshot[0]['nickname'], 'anon7592')


class RosterViewTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Roster View Tests."""
        self.records = [dict(peer='a' * 16, nickname='Same name', address='11:22:33:44:55:66',
                             verified=True, state='online', signing_pub=b'k' * 32),
                        dict(peer='b' * 16, nickname='Same name', address='22:33:44:55:66:77',
                             verified=True, state='offline', signing_pub=b'l' * 32),
                        dict(peer='c' * 16, address='33:44:55:66:77:88', verified=False, state='connecting')]
        self.public = ChatPage(None, mode='public')
        self.private = ChatPage(None, mode='private')
        self.bridge = RadioPage(None)

    def tearDown(self):
        """Release fixtures and restore process state after the test."""
        for widget in (self.public, self.private, self.bridge):
            widget.close()
            widget.deleteLater()
        APP.processEvents()

    def populate(self):
        """Return the current populate used by Roster View Tests."""
        state = ClientStateEvent('Admin', 'd' * 16, True,
                                 peers=tuple(self.records[:2]), neighbors=tuple(self.records))
        self.public.on_event(state)
        self.private.on_event(state)
        self.bridge.on_phones(list(state.neighbors))

    def test_bridge_filters_offline_peers_without_filtering_administrator_chats(self):
        """Keep offline peers in chat rosters while listing only active bridge candidates."""
        self.populate()
        for roster in (self.public.roster, self.private.roster):
            self.assertEqual(roster.records, self.records[:2])
        self.assertEqual(self.bridge.phone_roster.records, self.records[:1])
        for row in range(self.public.roster.list.count()):
            self.assertFalse(self.public.roster.list.item(row).flags() & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertIsNone(self.public.recipient.currentData())
        self.assertFalse(hasattr(self.bridge, 'btn_phone'))

    def test_private_checkbox_uses_full_identity_and_keeps_selection_on_refresh(self):
        """Regression coverage: private checkbox uses full identity and keeps selection on refresh."""
        self.populate()
        roster = self.private.roster
        roster.list.item(1).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.private.recipient.currentData(), 'b' * 16)
        self.assertEqual(roster.list.chosen_row(), 1)
        self.populate()
        self.assertEqual(self.private.recipient.currentData(), 'b' * 16)
        self.assertEqual(roster.list.chosen_row(), 1)
        self.assertEqual(roster.list.count(), 2)
        roster.list.item(0).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.private.recipient.currentData(), 'a' * 16)
        self.assertEqual(roster.list.chosen_row(), 0)

    def test_filters_match_mac_and_wipe_erases_roster_state(self):
        """Regression coverage: filters match mac and wipe erases roster state."""
        self.populate()
        roster = self.public.roster
        roster.filter.setText('22:33:44:55:66:77')
        self.assertTrue(roster.list.isRowHidden(0))
        self.assertFalse(roster.list.isRowHidden(1))
        self.assertEqual(roster.list.count(), 2)
        self.public.clear_profile()
        self.assertEqual(roster.list.count(), 0)
        self.assertEqual(roster.records, [])
        self.assertEqual(roster.filter.text(), '')

    def test_unverified_phone_cannot_be_bound_even_by_direct_call(self):
        """Regression coverage: unverified phone cannot be bound even by direct call."""
        self.assertFalse(self.bridge.confirm_phone(self.records[2]))
        self.assertIsNone(self.bridge.phone)

    def test_tooltip_has_mac_full_identity_and_escapes_remote_markup(self):
        """Regression coverage: tooltip has mac full identity and escapes remote markup."""
        tooltip = peer_tooltip(dict(self.records[0], nickname='<img src=x>'))
        self.assertIn('11:22:33:44:55:66', tooltip)
        self.assertIn('a' * 16, tooltip)
        self.assertNotIn('<img', tooltip)
        self.assertIn('&lt;img', tooltip)

    def test_compact_chat_aligns_frames_and_composer_spans_both_columns(self):
        """Regression coverage: compact chat aligns frames and composer spans both columns."""
        self.populate()
        for page in (self.public, self.private):
            page.resize(466, 440)
            page.show()
            APP.processEvents()
            list_origin = page.roster.list.mapTo(page, QPoint())
            chat_origin = page.messages.mapTo(page, QPoint())
            composer_origin = page.composer.mapTo(page, QPoint())
            self.assertEqual(list_origin.y(), chat_origin.y())
            self.assertEqual(list_origin.y() + page.roster.list.height(),
                             chat_origin.y() + page.messages.height())
            self.assertEqual(composer_origin.x(), list_origin.x())
            self.assertEqual(composer_origin.x() + page.composer.width(),
                             chat_origin.x() + page.messages.width())
            self.assertFalse(hasattr(page, 'btn_nickname'))
            page.hide()

    def test_counter_distinguishes_characters_from_wire_bytes_and_clears_on_wipe(self):
        """Regression coverage: counter distinguishes characters from wire bytes and clears on wipe."""
        self.private.composer.setPlainText('\u041f\u0440\u0438\u0432\u0435\u0442 👋')
        self.assertIn('8', self.private.counter.text())
        self.assertIn('17/255', self.private.counter.text())
        self.private.clear_profile()
        self.assertIn('0/255', self.private.counter.text())
        self.assertEqual(self.private.conversation_title.text(), '')
