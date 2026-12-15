"""Deterministic random GUI actions with every hardware boundary replaced."""
from contextlib import ExitStack
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch, PropertyMock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox

import i18n
from gui.core.events import ClientStateEvent
from gui.core.search import Finder
from gui.core.session import BridgeSession, EngineConfig
from gui.window import MainWindow
from qt_test_app import APP


class SyntheticFinder(Finder):
    def find_radios(self, kind, name_prefix=''):
        """Return the current find radios used by Synthetic Finder."""
        self.radios.emit([dict(kind='tcp', target='192.0.2.1', label='test radio')], '')

    def find_chats(self, transport):
        """Return the current find chats used by Synthetic Finder."""
        self.chats.emit([dict(kind='channel', index=0, label='test channel')], [])


class ChaoticInteractionTests(unittest.TestCase):
    def test_random_clicks_rebuilds_resets_and_pairwise_controls(self):
        """Regression coverage: random clicks rebuilds resets and pairwise controls."""
        old_language = i18n.language()
        self.addCleanup(i18n.set_language, old_language)
        self.addCleanup(APP.setLayoutDirection, APP.layoutDirection())
        failures = []
        running = [False]
        rng = random.Random(15982070)
        def start(session):
            """Run the owned test random clicks rebuilds resets and pairwise controls operation within this lifecycle."""
            running[0] = True
            session.started.emit()
        def stop(session):
            """Stop owned test random clicks rebuilds resets and pairwise controls work and release its resources."""
            running[0] = False
            session.stopped.emit('')
        def shutdown(session, timeout=12):
            """Stop owned test random clicks rebuilds resets and pairwise controls work and release its resources."""
            stop(session)
            return True
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            stack.enter_context(patch('gui.window.set_login_start'))
            from gui.core.desktop import DesktopSession
            stack.enter_context(patch.object(DesktopSession, 'alive', new_callable=PropertyMock, side_effect=lambda: running[0]))
            stack.enter_context(patch.object(DesktopSession, 'start', start))
            stack.enter_context(patch.object(DesktopSession, 'request_stop', stop))
            stack.enter_context(patch.object(DesktopSession, 'shutdown', shutdown))
            stack.enter_context(patch.object(sys, 'excepthook', lambda *args: failures.append(args)))
            for target in ('gui.window.confirm_once', 'gui.pages.radio.confirm_once', 'gui.pages.bridge_settings.confirm_once'):
                stack.enter_context(patch(target, side_effect=lambda *_args, **_kwargs: bool(rng.getrandbits(1))))
            window = MainWindow(EngineConfig(config_path=str(Path(directory) / 'test.config')), autostart=False, finder=SyntheticFinder())
            window.show()
            phones = [dict(peer=letter * 16, nickname='same name', signing_pub=letter.encode() * 32,
                           fingerprint=letter * 64, verified=True) for letter in ('a', 'b')]
            def discover():
                """Discover the current state for test random clicks rebuilds resets and pairwise controls."""
                window.receive(ClientStateEvent('Admin', 'c' * 16, True, tuple(phones), neighbors=tuple(phones)))
                window.radio.on_phones(phones)
            def check_radio():
                """Check radio for test random clicks rebuilds resets and pairwise controls."""
                if window.radio.radio_list.count():
                    window.radio.radio_list.item(0).setCheckState(Qt.CheckState.Checked)
                    window.radio.set_chat(dict(kind='dm', node=123))
            def check_phone():
                """Check phone for test random clicks rebuilds resets and pairwise controls."""
                if window.radio.phone_list.count():
                    item = window.radio.phone_list.item(rng.randrange(window.radio.phone_list.count()))
                    item.setCheckState(Qt.CheckState.Checked)
            def setting():
                """Return the current setting used by test random clicks rebuilds resets and pairwise controls."""
                combo = rng.choice([window.radio.sync.direction, window.radio.sync.mode])
                combo.setCurrentIndex(rng.randrange(combo.count()))
            def block():
                """Return the current block used by test random clicks rebuilds resets and pairwise controls."""
                if window.blocklist.list.count():
                    item = window.blocklist.list.item(rng.randrange(window.blocklist.list.count()))
                    item.setCheckState(Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked else Qt.CheckState.Checked)
            def cancelled_wipe():
                # Accepted Wipe is now terminal and has its own lifecycle tests.
                """Return the current cancelled wipe used by test random clicks rebuilds resets and pairwise controls."""
                with patch('gui.privacy_lifecycle.confirm_once', return_value=False):
                    window.btn_wipe.click()
            actions = [lambda: window.radio.btn_wifi.click(), check_radio, discover, check_phone,
                       setting, lambda: window.btn_start.click(), lambda: window.btn_stop.click(),
                       cancelled_wipe, block,
                       lambda: window.tabs.setCurrentIndex(rng.randrange(window.tabs.count())),
                       lambda: window.blocklist.filter.setText(rng.choice(['', 'name', '<script>', 'AA:BB'])),
                       lambda: window.radio.sync.interval.setValue(rng.randrange(10, 3600))]
            try:
                # Exercise every ordered pair of primary controls, then longer random sequences.
                for left in actions:
                    for right in actions:
                        left()
                        right()
                        APP.processEvents()
                for step in range(1600):
                    rng.choice(actions)()
                    if step % 80 == 0:
                        window.btn_language.setCurrentIndex(rng.randrange(window.btn_language.count()))
                    APP.processEvents()
                    if getattr(window, '_reset_pending', False):
                        QTest.qWait(5)
                    self.assertEqual(window.tabs.count(), 9)
                    self.assertEqual(window.radio.sync.bridge_kind, 'private')
                    self.assertIn(window.radio.sync.direction.currentData(), ('both', 'bitchat', 'meshtastic'))
                    self.assertIn(window.radio.sync.mode.currentData(), ('automatic', 'manual', 'once'))
                    self.assertFalse(failures, [(kind.__name__, str(error)) for kind, error, _ in failures])
                QTest.qWait(180)
                self.assertFalse(getattr(window, '_reset_pending', False))
            finally:
                window.close()
                window.deleteLater()
                APP.processEvents()
