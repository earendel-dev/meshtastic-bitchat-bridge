"""Actual modal dialogs and engine startup, with all hardware boundaries replaced."""
import asyncio
from contextlib import ExitStack
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

import bridge
from gui.core.search import Finder
from gui.core.session import EngineConfig
from gui.window import MainWindow
from gui.widgets.dialogs import confirm_once
from i18n import tr

from qt_test_app import APP
from route_card_fixture import apply_radio_card
from gui.widgets.common import LiveDot


class IndicatorAnimationTests(unittest.TestCase):
    def test_message_flash_uses_registered_qt_property(self):
        """Regression coverage: message flash uses registered qt property."""
        dot = LiveDot()
        self.addCleanup(dot.deleteLater)
        self.assertGreaterEqual(dot.metaObject().indexOfProperty('pulse'), 0)
        dot.flash()
        # Drive Qt's real animation clock deterministically. A fixed wall-time
        # sleep can miss the shared timer after the chaotic GUI workload.
        dot._anim.setCurrentTime(80)
        self.assertGreater(dot.pulse, 0)
        self.assertLess(dot.pulse, 1)
        dot._anim.setCurrentTime(dot._anim.duration())
        self.assertEqual(dot.pulse, 0)


class ModalResponses:
    """Drive real QMessageBoxes; do not replace the application's dialog function."""
    def __init__(self, answers):
        """Initialize Modal Responses state and its owned resources."""
        self.answers = list(answers)
        self.seen = []
        self.timer = QTimer()
        self.timer.setInterval(5)
        self.timer.timeout.connect(self._answer)

    def _answer(self):
        """Answer the current state for Modal Responses."""
        box = APP.activeModalWidget()
        if not isinstance(box, QMessageBox):
            return
        self.seen.append((box.windowTitle(), box.text(), box.textFormat()))
        accept = self.answers.pop(0) if self.answers else False
        button = QMessageBox.StandardButton.Ok if accept else QMessageBox.StandardButton.Cancel
        QTest.mouseClick(box.button(button), Qt.MouseButton.LeftButton)

    def __enter__(self):
        """Acquire the scoped resource and return its context handle."""
        self.timer.start()
        return self

    def __exit__(self, *_exc):
        """Release the scoped resource when the context exits."""
        self.timer.stop()


def until(predicate, timeout=4):
    """Return the current until used by test startup ui."""
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        APP.processEvents()
        QTest.qWait(5)
    APP.processEvents()
    return predicate()


class StartupInteractionTests(unittest.TestCase):
    def setUp(self):
        """Prepare isolated fixtures for Startup Interaction Tests."""
        self.directory = tempfile.TemporaryDirectory()
        self.window = MainWindow(EngineConfig(config_path=str(Path(self.directory.name) / 'config.json')),
                                 autostart=False, finder=Finder())
        self.window.show()
        self.page = self.window.radio
        self.page.on_radios([{'kind': 'tcp', 'target': '192.0.2.1', 'label': 'test radio'}])
        self.page.radio_list.item(0).setCheckState(Qt.CheckState.Checked)
        apply_radio_card(self.page, peer=123)
        self.phones = [{'peer': value * 16, 'nickname': 'same nickname', 'signing_pub': value.encode() * 32,
                        'fingerprint': value * 64, 'target': 'fake-' + value}
                       for value in ('a', 'b')]
        self.page.on_phones(self.phones)

    def tearDown(self):
        """Release fixtures and restore process state after the test."""
        self.window._quitting = True
        self.window.close()
        self.assertTrue(until(lambda: not self.window.isVisible()), 'Window did not finish closing')
        self.window.deleteLater()
        APP.processEvents()
        self.directory.cleanup()

    def select(self, row):
        """Select the current state for Startup Interaction Tests."""
        self.page.phone_list.item(row).setCheckState(Qt.CheckState.Checked)

    def hardware_free_engine(self):
        """Return the current hardware free engine used by Startup Interaction Tests."""
        stack = ExitStack()
        async def idle(*_args):
            """Return the current idle used by hardware free engine."""
            await asyncio.Event().wait()
        for name in ('_keep_dumps_off_memory', 'truncate_logs'):
            stack.enter_context(patch.object(bridge, name, return_value=None))
        stack.enter_context(patch.object(bridge, 'log_truncate_loop', idle))
        for name in ('scanner', 'announce_loop', 'maintenance_loop'):
            stack.enter_context(patch.object(bridge.BitchatBLEHandler, name, idle))
        stack.enter_context(patch.object(bridge.MeshtasticHandler, 'start',
                                        lambda mesh: setattr(mesh, 'interface', Mock(nodes={},
                                            metadata=Mock(firmware_version='2.7.0'),
                                            myInfo=Mock(my_node_num=10), localNode=Mock(channels=[]),
                                            isConnected=Mock(is_set=lambda: True), _wantExit=False,
                                            nodesByNum={123: {'user': {'publicKey': b'k' * 32}}}))))
        return stack

    def test_single_dialog_renders_identity_as_plain_text(self):
        """Regression coverage: single dialog renders identity as plain text."""
        with ModalResponses([True]) as responses:
            self.select(0)
        self.assertEqual(len(responses.seen), 1)
        _, text, format_ = responses.seen[0]
        self.assertIn('a' * 16, text)
        self.assertIn('a' * 64, text.replace('-', ''))
        self.assertEqual(format_, Qt.TextFormat.PlainText)
        self.assertTrue(self.page._phone_confirmed)

    def test_cancel_clears_a_new_choice(self):
        """Regression coverage: cancel clears a new choice."""
        with ModalResponses([False]) as responses:
            self.select(0)
        self.assertEqual(len(responses.seen), 1)
        self.assertIsNone(self.page.phone)
        self.assertEqual(self.page.phone_list.chosen_row(), -1)

    def test_homonymous_phone_is_a_different_identity_and_cancel_preserves_previous(self):
        """Regression coverage: homonymous phone is a different identity and cancel preserves previous."""
        with ModalResponses([True, False]) as responses:
            self.select(0)
            self.select(1)
        self.assertEqual(len(responses.seen), 2)
        self.assertIn('b' * 16, responses.seen[1][1])
        self.assertEqual(self.page.phone['peer'], 'a' * 16)
        self.assertEqual(self.page.phone_list.chosen_row(), 0)
        self.assertTrue(self.page._phone_confirmed)

    def test_confirmation_survives_refresh_and_language_rebuild(self):
        """Regression coverage: confirmation survives refresh and language rebuild."""
        with ModalResponses([True]) as responses:
            self.select(0)
        self.page.on_phones(self.phones)
        self.assertTrue(self.page._phone_confirmed)
        self.window._relabel()
        self.assertTrue(self.window.radio._phone_confirmed)
        self.assertTrue(self.window.btn_start.isEnabled())
        self.assertEqual(self.window.radio.dashboard.nodes['primary'].peer.currentData(), 123)
        with ModalResponses([]) as repeated:
            self.assertTrue(self.window.radio.confirm_phone_before_start())
        self.assertEqual(repeated.seen, [])

    def test_switching_back_to_an_accepted_identity_does_not_ask_again(self):
        """Regression coverage: switching back to an accepted identity does not ask again."""
        with ModalResponses([True, True]) as responses:
            self.select(0)
            self.select(1)
            self.select(0)
        self.assertEqual(len(responses.seen), 2)
        self.assertEqual(self.page.phone['peer'], 'a' * 16)
        self.assertTrue(self.page._phone_confirmed)

    def test_language_rebuild_does_not_revive_cleared_recipient(self):
        """A cleared visible choice remains cleared despite the previous applied snapshot."""
        with ModalResponses([True]):
            self.select(0)
        self.assertTrue(self.window.btn_start.isEnabled())
        card = self.page.dashboard.nodes['primary']
        card.peer.setCurrentIndex(-1)
        card.peer.activated.emit(-1)
        self.assertFalse(self.window.btn_start.isEnabled())
        self.window._relabel()
        self.assertIsNone(self.window.radio.dashboard.nodes['primary'].peer.currentData())
        self.assertFalse(self.window.btn_start.isEnabled())

    def test_changed_key_for_the_same_peer_requires_one_new_decision(self):
        """Regression coverage: changed key for the same peer requires one new decision."""
        with ModalResponses([True, True]) as responses:
            self.select(0)
            replacement = dict(self.phones[0], signing_pub=b'c' * 32, fingerprint='c' * 64)
            self.page.on_phones([replacement, self.phones[1]])
            self.select(0)
        self.assertEqual(len(responses.seen), 2)
        self.assertIn('c' * 64, responses.seen[1][1].replace('-', ''))
        self.assertEqual(self.page.phone['signing_pub'], b'c' * 32)

    def test_encrypted_settings_restore_devices_and_prior_identity_acceptance(self):
        """Regression coverage: encrypted settings restore devices and prior identity acceptance."""
        with ModalResponses([True]):
            self.select(0)
        self.window._save_choices()
        values = bridge.load_config(self.page.config_path)
        restored = MainWindow(EngineConfig(config_path=self.page.config_path, saved_choices=values['gui_session']),
                              autostart=False, finder=Finder())
        try:
            self.assertEqual(restored.radio.transport['target'], '192.0.2.1')
            self.assertEqual(restored.radio.phone['peer'], 'a' * 16)
            self.assertTrue(restored.radio._phone_confirmed)
            self.assertFalse(restored.btn_start.isEnabled())
            apply_radio_card(restored.radio, peer=123)
            self.assertFalse(restored.btn_start.isEnabled())
            self.assertEqual(restored.radio.phone_list.count(), 0)
            restored.radio.on_phones([dict(self.phones[0], state='online')])
            self.assertTrue(restored.btn_start.isEnabled())
            with ModalResponses([]) as responses:
                self.assertTrue(restored.radio.confirm_phone_before_start())
            self.assertEqual(responses.seen, [])
        finally:
            restored.close()
            restored.deleteLater()

    def test_header_starts_and_restarts_actual_engine_without_reconfirming_phone(self):
        """Regression coverage: header starts and restarts actual engine without reconfirming phone."""
        self.page.sync.direction.setCurrentIndex(self.page.sync.direction.findData('bitchat'))
        with ModalResponses([True]) as initial:
            self.select(0)
        self.assertEqual(len(initial.seen), 1)
        self.assertTrue(self.window.btn_start.isEnabled())
        with self.hardware_free_engine(), ModalResponses([]) as repeated:
            for _attempt in range(2):
                QTest.mouseClick(self.window.btn_start, Qt.MouseButton.LeftButton)
                self.assertTrue(until(lambda: self.window.core_state == 'running' and self.window._bridge.ble is not None))
                self.assertEqual(self.window._bridge.ble.bound_peer, 'a' * 16)
                self.assertEqual(self.window._bridge.ble.peer_keys['a' * 16], b'a' * 32)
                self.assertEqual(len(self.window._own_choices['known_phones']), 2)
                self.window.stop_bridge()
                self.assertTrue(until(lambda: self.window.core_state == 'stopped' and not self.window._bridge.alive))
        self.assertEqual(repeated.seen, [])

    def test_two_way_start_has_one_warning_after_identity_acceptance(self):
        """Regression coverage: two way start has one warning after identity acceptance."""
        with ModalResponses([True]):
            self.select(0)
        with self.hardware_free_engine(), ModalResponses([True]) as warnings:
            QTest.mouseClick(self.window.btn_start, Qt.MouseButton.LeftButton)
            self.assertTrue(until(lambda: self.window.core_state == 'running'))
            self.assertEqual(len(warnings.seen), 1)
            self.assertEqual(warnings.seen[0][0], tr('Both directions'))
            self.window.stop_bridge()
            self.assertTrue(until(lambda: not self.window._bridge.alive))

    def test_cancelled_two_way_warning_does_not_start_engine_or_forget_phone(self):
        """Regression coverage: cancelled two way warning does not start engine or forget phone."""
        with ModalResponses([True]):
            self.select(0)
        with ModalResponses([False]) as warnings:
            QTest.mouseClick(self.window.btn_start, Qt.MouseButton.LeftButton)
        self.assertEqual(len(warnings.seen), 1)
        self.assertFalse(self.window._bridge.alive)
        self.assertTrue(self.page._phone_confirmed)

    def test_only_header_has_start_button_and_transports_share_one_row(self):
        """Regression coverage: only header has start button and transports share one row."""
        starts = [button for button in self.window.findChildren(QPushButton)
                  if button.text().replace('\n', ' ') == tr('Start bridge')]
        self.assertEqual(starts, [self.window.btn_start])
        from PySide6.QtWidgets import QHBoxLayout
        for node in self.page.dashboard.nodes.values():
            expected = [node.bt, node.usb, node.wifi]
            rows = node.findChildren(QHBoxLayout)
            self.assertTrue(any([row.itemAt(i).widget() for i in range(min(3, row.count()))] == expected for row in rows))
