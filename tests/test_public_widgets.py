"""Actual Bridge-page switches retain independent policies and private defaults."""
import unittest
from base64 import b64encode
from PySide6.QtCore import Qt
from gui.core.session import EngineConfig
from gui.pages.radio import RadioPage
from qt_test_app import APP
from route_card_fixture import apply_radio_card


class PublicModeWidgetTests(unittest.TestCase):
    def test_radio_labels_keep_literal_text_format(self):
        """Remote labels and diagnostics remain plain text in status and readiness views."""
        page = RadioPage(None)
        self.addCleanup(page.close)
        status = 'Radio <Workshop>'
        page.show_check(status)
        page.line_radio.done(status)
        self.assertEqual(page.check_value.text(), status)
        self.assertEqual(page.line_radio.text, status)
        for widget in (page.check_value, page.line_radio.value, page.ready_value, page.status):
            self.assertEqual(widget.textFormat(), Qt.TextFormat.PlainText)

    def test_public_open_channel_dialog_cancels_and_confirms_exact_selection(self):
        """Cancel grants no permission and a different channel key prompts again."""
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        from gui.public_controls import PublicControls
        public = PublicControls('Bitchat')
        self.addCleanup(public.deleteLater)
        radio = dict(radio_id=10, channels=[dict(index=0, name='Open', shared_secret=False,
                                                 fingerprint='fixture')])
        public.update_choices(radio['channels'])
        public.restore(dict(enabled=True, source='public', channel=0))
        with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Cancel) as choose:
            self.assertFalse(public.approve_channel(radio))
            choose.assert_called_once()
        self.assertEqual(public.settings()['channel_consent'], '')
        with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(public.approve_channel(radio))
        with patch.object(QMessageBox, 'exec') as choose:
            self.assertTrue(public.approve_channel(radio))
            choose.assert_not_called()
        radio['channels'][0]['fingerprint'] = 'another-key'
        with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(public.approve_channel(radio))

    def test_public_queue_dialog_requests_selected_actions(self):
        """Exercise on-demand review, duplicate confirmation and stale item error feedback."""
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        from gui.public_queue import PublicQueueDialog
        called = []

        def request(command, *args, done):
            """Return a deterministic worker reply and record the selected reference."""
            called.append((command, args))
            row = dict(reference='one', state='uncertain', direction='radio', size=8, preview='<plain>',
                       retry=True, discard=True)
            done([row], False) if command == 'public_queue_review' else done(None, True)

        dialog = PublicQueueDialog(None, str, request)
        dialog.open()
        self.addCleanup(dialog.close)
        dialog.load()
        dialog.roster.setCurrentRow(0)
        self.assertEqual(dialog.preview.toPlainText(), '<plain>')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Cancel):
            dialog.retry.click()
        self.assertEqual(len(called), 1)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            dialog.retry.click()
        self.assertEqual(called[-1], ('public_queue_action', ('one', 'retry')))
        self.assertIn('Refresh', dialog.status.text())

    def test_auto_start_checkbox_dispatches_the_saved_setting(self):
        """The Bridge tab exposes an actual checkbox connected to protected supervision settings."""
        page = RadioPage(None)
        self.addCleanup(page.close)
        changes = []
        page.dashboard.changed.connect(changes.append)
        checkbox = page.dashboard.resume
        self.assertEqual(checkbox.text(), 'Auto-start saved bridge')
        checkbox.click()
        self.assertFalse(checkbox.isChecked())
        self.assertFalse(changes[-1]['resume'])

    def test_radio_card_unlocks_routes_and_phone_updates_preserve_channel_warning(self):
        page = RadioPage(None)
        self.addCleanup(page.close)
        page.show()
        card = page.dashboard.nodes['primary']
        selection = dict(kind='tcp', target='fixture')
        card.add_devices([selection])
        card.endpoint.setCurrentIndex(card.endpoint_index(selection))
        card.endpoint.activated.emit(card.endpoint.currentIndex())
        card.result(dict(connected=True, radio_id=10,
            channels=[dict(index=0, name='Primary', fingerprint='fixture', shared_secret=False)],
            nodes=[dict(id=20, name='Remote', key='fixture')]))
        self.assertIn('Select a Meshtastic recipient', page.readiness_requirements())
        self.assertTrue(card.peer.isVisible() and card.peer.isEnabled())
        self.assertTrue(card.channel.isVisible() and card.channel.isEnabled())
        self.assertIn('Open or preset key', card.channel.itemText(0))
        self.assertFalse(page.sync.mode.isEnabled())
        card.peer.setCurrentIndex(card.peer.findData(20))
        card.channel.setCurrentIndex(card.channel.findData(0))
        card.use.click()
        self.assertTrue(page.sync.private_switch.isChecked())
        self.assertTrue(page.sync.mode.isEnabled())
        self.assertTrue(page.sync.public.enabled.isEnabled())
        public = page.sync.public
        for _ in range(2):
            page.on_phones([])
            self.assertEqual(public.channel.currentData(), 0)
            self.assertEqual(public.channel.currentText(), card.channel.currentText())

    def test_public_only_readiness_does_not_require_private_contact(self):
        """Public-only startup uses its own channel selection and no private endpoint."""
        page = RadioPage(None)
        try:
            page.set_transport(dict(kind='serial', target='fixture'))
            page.sync.private_switch.setChecked(False)
            self.assertFalse(page.sync.public.enabled.isEnabled())
            self.assertFalse(page.sync.private_switch.isEnabled())
            page.sync.public.enabled.set_requested(True)
            page.sync.public.update_choices([dict(index=1, name='MeshChat')])
            page.sync.public.channel.setCurrentIndex(0)
            self.assertFalse(page.can_start())
            apply_radio_card(page, channel=1)
            self.assertIsNone(page.sync.public.source.currentData())
            self.assertFalse(page.can_start())
            page.sync.public.source.setCurrentIndex(page.sync.public.source.findData('public'))
            self.assertTrue(page.can_start())
            page.sync.private_switch.setChecked(True)
            self.assertTrue(page.can_start())
            self.assertEqual(page.route_readiness()[1:], (False, True))
            page.sync.private_switch.setChecked(False)
            self.assertFalse(page.private_fields.isEnabled())
            self.assertFalse(page.phone_list.isEnabled())
            page.sync.public.enabled.setChecked(False)
            self.assertFalse(page.can_start())
        finally:
            page.close(); page.deleteLater(); APP.processEvents()

    def test_saved_primary_zero_does_not_start_without_visible_card(self):
        """Restore old hidden settings and check exact manual selection, clearing and reapplication."""
        page = RadioPage(None)
        self.addCleanup(page.close)
        page.set_transport(dict(kind='tcp', target='192.0.2.1'))
        public = page.sync.public
        public.restore(dict(enabled=True, source='public', channel=0))
        public.update_choices([dict(index=0, name='PRIMARY')])
        self.assertEqual(public.channel.currentData(), 0)
        self.assertFalse(page.can_start())
        card = apply_radio_card(page, channel=0)
        self.assertTrue(page.can_start())
        card.channel.setCurrentIndex(-1)
        card.channel.activated.emit(-1)
        self.assertFalse(page.can_start())
        card.channel.setCurrentIndex(card.channel.findData(0))
        card.use.click()
        self.assertTrue(page.can_start())

    def test_verified_resume_renders_both_routes_and_checked_phone(self):
        """Apply authenticated resume state without relying on hidden saved widget choices."""
        page = RadioPage(None)
        self.addCleanup(page.close)
        transport = dict(kind='tcp', target='192.0.2.1', label='Verified radio')
        key = b64encode(b'k' * 32).decode()
        proof = dict(selection=transport, radio_id=10, peer=20, peer_key=key,
            channel=0, channel_fingerprint='fixture')
        state = dict(connected=True, radio_id=10, nodes=[dict(id=20, name='Recipient', key=key)],
            channels=[dict(index=0, name='PRIMARY', fingerprint='fixture')])
        self.assertTrue(page.dashboard.sync_active_profile(proof, state, True))
        cfg = EngineConfig(transport=transport, chat_target=dict(kind='dm', node=20),
            bitchat_peer='a' * 16, bitchat_nickname='Verified phone', bitchat_key=b'a' * 32,
            public_settings=dict(enabled=True, source='public', channel=0))
        page.show_applied_route(cfg, state)
        self.assertEqual(page.phone_list.chosen_row(), -1)
        self.assertEqual(page.phone['peer'], cfg.bitchat_peer)
        page.on_phones([dict(peer=cfg.bitchat_peer, nickname=cfg.bitchat_nickname,
                            signing_pub=cfg.bitchat_key, verified=True, state='online')])
        self.assertEqual(page.phone_list.chosen_row(), 0)
        self.assertEqual(page.sync.public.source.currentData(), 'public')
        self.assertEqual(page.route_readiness()[1:], (True, True))

    def test_preview_applies_both_switches_without_configuring_the_route(self):
        """Changing prefixes emits presentation updates independently of route edits."""
        page = RadioPage(None)
        try:
            public = page.sync.public
            events = []
            public.presentationChanged.connect(lambda: events.append(public.preview.text()))
            public.changed.connect(lambda: self.fail('Prefix change reconfigured the route'))
            public.show_tag.setChecked(True)
            public.show_nickname.setChecked(False)
            self.assertIn('[bitchat] Sender: Message', events[0])
            self.assertIn('[bitchat] Message', events[1])
        finally:
            page.close(); page.deleteLater(); APP.processEvents()

    def test_mode_switches_preserve_values_and_versioned_settings(self):
        """Disabling one mode never overwrites the other mode's policy or saved values."""
        page = RadioPage(None)
        try:
            sync = page.sync
            sync.public.enabled.setChecked(True)
            sync.public.direction.setCurrentIndex(sync.public.direction.findData('radio'))
            sync.public.interval.setValue(123)
            sync.private_switch.setChecked(False)
            sync.public.enabled.setChecked(False)
            settings = sync.settings()
            self.assertEqual(settings['public']['interval'], 123)
            self.assertEqual(settings['direction'], 'both')
            sync.restore_settings(settings)
            sync.public.enabled.setChecked(True)
            self.assertEqual(sync.public.direction.currentData(), 'radio')
            self.assertEqual(sync.public.interval.value(), 123)
            self.assertFalse(sync.private_switch.isChecked())
        finally:
            page.close(); page.deleteLater(); APP.processEvents()
