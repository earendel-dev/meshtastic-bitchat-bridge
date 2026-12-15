"""Interaction tests for explicit devices and the simplified settings."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGroupBox
from PySide6.QtTest import QTest

from gui.core import events as ev
from gui.core.search import Finder
from gui.core.session import EngineConfig
from gui.pages.radio import RadioPage
from gui.pages.bridge_settings import BridgeSettingsPage
from gui.widgets import Fold
from gui.window import MainWindow

from qt_test_app import APP


class DeviceChoiceTests(unittest.TestCase):
    def test_new_window_requires_one_private_source_and_recipient(self):
        """The single policy form defaults to automatic while leaving both endpoints unselected."""
        self.assertEqual(self.page.sync.direction.currentData(), 'both')
        self.assertEqual(self.page.sync.mode.currentData(), 'automatic')
        self.assertEqual(self.page.sync.bridge_kind, 'private')
        self.assertFalse(self.page.can_start())

    def test_connection_reset_restores_requested_defaults(self):
        """Regression coverage: connection reset restores requested defaults."""
        self.page.sync.restore_settings(dict(direction='meshtastic', mode='manual', sources='bound', interval=120))
        self.page.clear_connections()
        settings = self.page.sync.settings()
        self.assertEqual((settings['direction'], settings['mode'], settings['bridge_kind']),
                         ('both', 'automatic', 'private'))

    def setUp(self):
        """Prepare isolated fixtures for Device Choice Tests."""
        self.directory = tempfile.TemporaryDirectory()
        self.page = RadioPage(None)
        self.page.config_path = str(Path(self.directory.name) / 'config.json')
        self.phone_dialog = self.enterContext(patch('gui.pages.radio.confirm_once', return_value=True))

    def tearDown(self):
        """Release fixtures and restore process state after the test."""
        self.page.close()
        self.page.deleteLater()
        APP.processEvents()
        self.directory.cleanup()

    def radios(self):
        """Return the current radios used by Device Choice Tests."""
        return [{'kind': 'tcp', 'target': host, 'label': host}
                for host in ('192.0.2.1', '192.0.2.2')]

    def phones(self):
        """Return the current phones used by Device Choice Tests."""
        return [{'peer': char * 16, 'nickname': char, 'signing_pub': char.encode() * 32}
                for char in ('a', 'b')]

    def test_discovery_and_keyboard_focus_do_not_select_radio(self):
        """Regression coverage: discovery and keyboard focus do not select radio."""
        self.page.on_radios(self.radios())
        self.page.radio_list.setCurrentRow(0)
        self.assertIsNone(self.page.transport)
        self.assertEqual(self.page.radio_list.chosen_row(), -1)

    def test_radio_check_is_exclusive_and_can_be_cleared(self):
        """Regression coverage: radio check is exclusive and can be cleared."""
        self.page.on_radios(self.radios())
        items = self.page.radio_list
        items.item(0).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.page.transport['target'], '192.0.2.1')
        items.item(1).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(items.item(0).checkState(), Qt.CheckState.Unchecked)
        self.assertEqual(self.page.transport['target'], '192.0.2.2')
        items.item(1).setCheckState(Qt.CheckState.Unchecked)
        self.assertIsNone(self.page.transport)
        self.assertIsNone(self.page.chat)
        self.assertFalse(self.page.can_start())

    def test_phone_discovery_does_not_choose_or_confirm(self):
        """Regression coverage: phone discovery does not choose or confirm."""
        self.page.on_phones(self.phones())
        self.page.phone_list.setCurrentRow(0)
        self.assertIsNone(self.page.phone)
        self.assertFalse(self.page._phone_confirmed)
        with patch('gui.pages.radio.confirm_once') as confirm:
            # No identity can be accepted until a phone is explicitly chosen.
            self.assertFalse(self.page.confirm_phone_before_start())
        confirm.assert_not_called()

    def test_phone_check_replaces_choice_and_uncheck_revokes_confirmation(self):
        """Regression coverage: phone check replaces choice and uncheck revokes confirmation."""
        self.page.on_phones(self.phones())
        items = self.page.phone_list
        items.item(0).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.page.phone['peer'], 'a' * 16)
        self.page._phone_confirmed = True
        items.item(1).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(items.item(0).checkState(), Qt.CheckState.Unchecked)
        self.assertTrue(self.page._phone_confirmed)
        self.assertEqual(self.phone_dialog.call_count, 2)
        self.page._phone_confirmed = True
        items.item(1).setCheckState(Qt.CheckState.Unchecked)
        self.assertIsNone(self.page.phone)
        self.assertFalse(self.page._phone_confirmed)

    def test_repeated_search_preserves_only_a_deliberate_phone_choice(self):
        """Regression coverage: repeated search preserves only a deliberate phone choice."""
        phones = self.phones()
        self.page.on_phones(phones)
        self.page.phone_list.item(1).setCheckState(Qt.CheckState.Checked)
        self.page.on_phones(list(reversed(phones)))
        self.assertEqual(self.page.phone['peer'], 'b' * 16)
        self.assertEqual(self.page.phone_list.chosen_row(), 0)

    def test_private_settings_are_visible_without_nested_folds(self):
        """The Briar-style form has no hidden public column or expandable submenu."""
        self.assertFalse(hasattr(self.page, 'sync_fold'))
        self.assertEqual(self.page.sync.findChildren(Fold), [])
        self.assertEqual(len(self.page.sync.findChildren(QGroupBox)), 0)
        self.assertFalse(hasattr(self.page.sync, 'public_selector'))

    def test_recipient_field_opens_a_filtered_dropdown_without_changing_selection(self):
        """Clicking the compact field opens candidates while search preserves the chosen ID."""
        nodes = [dict(label='Same name — !0000002a', target=dict(kind='dm', node=42)),
                 dict(label='Same name — !0000002b', target=dict(kind='dm', node=43))]
        self.page.on_chats([], nodes)
        self.page.show()
        APP.processEvents()
        self.assertIsNone(self.page.node_picker.currentData())
        QTest.mouseClick(self.page.node_picker, Qt.MouseButton.LeftButton)
        APP.processEvents()
        self.assertTrue(self.page.node_picker.view().isVisible())
        self.page.node_picker.hidePopup()
        self.page.set_chat(dict(kind='dm', node=42))
        self.page.chat_filter.setText('2b')
        self.assertTrue(self.page.node_picker.view().isRowHidden(0))
        self.assertFalse(self.page.node_picker.view().isRowHidden(1))
        self.assertEqual(self.page.node_picker.currentData(), dict(kind='dm', node=42))
        self.page.on_chats([], list(reversed(nodes)))
        self.assertEqual(self.page.node_picker.currentData(), dict(kind='dm', node=42))


class SyncSettingsTests(unittest.TestCase):
    def setUp(self):
        """Build the real private form without any protocol side effects."""
        self.engine = Mock()
        self.page = BridgeSettingsPage(self.engine)
        self.page.select_peer(dict(peer='a' * 16))
        self.page.select_node(dict(kind='dm', node=123))

    def tearDown(self):
        """Drain widget cleanup after each isolated form interaction."""
        self.page.close()
        self.page.deleteLater()
        APP.processEvents()

    def test_settings_can_be_prepared_without_a_running_bridge(self):
        """The staged form uses the same policy values as the worker."""
        self.page.direction.setCurrentIndex(self.page.direction.findData('bitchat'))
        self.page.mode.setCurrentIndex(self.page.mode.findData('manual'))
        self.page.interval.setValue(120)
        cfg = EngineConfig()
        self.page.configure(cfg)
        self.assertEqual((cfg.sync_direction, cfg.sync_mode, cfg.sync_interval), ('bitchat', 'manual', 120))
        self.assertEqual(cfg.forward_sources, ('a' * 16,))
        self.engine.configure_sync.assert_not_called()

    def test_form_has_only_private_route_policy_controls(self):
        """There is no public selector or multi-author forwarding option."""
        self.assertFalse(hasattr(self.page, 'public_selector'))
        self.assertNotIn('sources', self.page.settings())
        self.page.direction.setCurrentIndex(self.page.direction.findData('meshtastic'))
        self.assertEqual(self.page.direction.currentData(), 'meshtastic')

    def test_interval_is_enabled_only_for_interval_mode(self):
        """Automatic and one-shot modes do not expose an editable interval."""
        self.assertFalse(self.page.interval.isEnabled())
        self.page.mode.setCurrentIndex(self.page.mode.findData('manual'))
        self.assertTrue(self.page.interval.isEnabled())
        self.page.mode.setCurrentIndex(self.page.mode.findData('once'))
        self.assertFalse(self.page.interval.isEnabled())

    def test_endpoint_selection_is_exact(self):
        """A public radio target cannot satisfy private-route readiness."""
        self.page.select_node(dict(kind='all'))
        self.assertFalse(self.page.valid())
        self.page.select_node(dict(kind='dm', node=456))
        cfg = EngineConfig()
        self.page.configure(cfg)
        self.assertEqual(cfg.chat_target, dict(kind='dm', node=456))
        self.assertEqual(cfg.private_peer, 'a' * 16)

    def test_applied_form_is_locked_while_running(self):
        """Active forwarding cannot be changed by scrolling a policy selector."""
        self.page.on_core_state('running')
        self.assertFalse(self.page.direction.isEnabled())
        self.assertFalse(self.page.mode.isEnabled())
        self.page.on_core_state('stopped')
        self.assertTrue(self.page.direction.isEnabled())

    def test_one_time_requires_explicit_button_and_both_links(self):
        """One-shot work remains gated by an explicit action and usable transports."""
        self.page.mode.setCurrentIndex(self.page.mode.findData('once'))
        self.page.on_core_state('running')
        self.engine.sync_now.assert_not_called()
        self.assertFalse(self.page.btn_send.isEnabled())
        self.page.on_event(ev.LinkEvent('radio', True))
        self.page.on_event(ev.LinkEvent('phone', True))
        self.page.btn_send.click()
        self.engine.sync_now.assert_called_once()

    def test_language_rebuild_preserves_unstarted_choices(self):
        """Language changes preserve direction and timing while requiring explicit endpoints."""
        window = MainWindow(EngineConfig(), autostart=False, finder=Finder())
        try:
            window.radio.sync.mode.setCurrentIndex(window.radio.sync.mode.findData('manual'))
            window.radio.sync.interval.setValue(180)
            window._relabel()
            self.assertEqual((window.radio.sync.mode.currentData(), window.radio.sync.interval.value()), ('manual', 180))
        finally:
            window.close()
            window.deleteLater()
            APP.processEvents()
