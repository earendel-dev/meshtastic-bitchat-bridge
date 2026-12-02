"""Regression checks for diagnostics."""
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import diagnostics
from diagnostic_catalog import TEMPLATES


class AnonymousDiagnosticTests(unittest.TestCase):
    def test_raw_messages_exceptions_and_dynamic_values_are_not_exported(self):
        """Regression coverage: raw messages exceptions and dynamic values are not exported."""
        journal = diagnostics.AnonymousJournal()
        secrets = ['fixture-user', 'AA:BB:CC:DD:EE:FF', '192.168.42.63', 'private-message-text', 'a' * 64]
        for secret in secrets:
            record = logging.LogRecord('bleak', logging.DEBUG, 'untrusted.py', 1, secret, (), None)
            journal.emit(record)
        filename, line, message = next(item for item in TEMPLATES if item[2].count('%s') == 1 and '%d' not in item[2])
        for secret in secrets:
            record = logging.LogRecord('bridge', logging.ERROR, filename, line, message, (secret,),
                (ValueError, ValueError(secret), None))
            journal.emit(record)
        text = journal.snapshot()[1]
        for secret in secrets:
            self.assertNotIn(secret, text)
        self.assertIn('ValueError', text)
        self.assertIn('<value:', text)

    def test_ring_limits_and_export_match_visible_anonymous_snapshot(self):
        """Regression coverage: ring limits and export match visible anonymous snapshot."""
        journal = diagnostics.AnonymousJournal(max_events=10, max_bytes=1000)
        for number in range(100):
            journal.note('INFO', 'operation ' + str(number))
        self.assertLessEqual(len(journal._lines), 10)
        self.assertLessEqual(journal._size, 1000)
        self.assertGreater(journal.dropped, 0)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'diagnostics.txt'
            journal.export(path)
            self.assertEqual(path.read_text('utf8'), journal.snapshot()[1])

    def test_unhandled_error_writes_only_anonymous_trace_without_message(self):
        """Regression coverage: unhandled error writes only anonymous trace without message."""
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(diagnostics, '_disk_enabled', True), \
             patch.object(diagnostics, '_crash_directory', Path(directory)), \
             patch.object(diagnostics, 'JOURNAL', diagnostics.AnonymousJournal()):
            try:
                raise ValueError('secret nickname and private text')
            except ValueError as error:
                diagnostics.report_exception(type(error), error, error.__traceback__)
            text = (Path(directory) / 'last-error.txt').read_text('utf8')
            self.assertIn('ValueError', text)
            self.assertNotIn('secret nickname', text)
            self.assertNotIn(str(Path(__file__).parent), text)

    def test_journal_export_button_saves_the_displayed_snapshot(self):
        """Regression coverage: journal export button saves the displayed snapshot."""
        from qt_test_app import APP
        from gui.pages.journal import JournalPage
        with tempfile.TemporaryDirectory() as directory, patch.object(diagnostics, 'JOURNAL', diagnostics.AnonymousJournal()):
            diagnostics.JOURNAL.note('INFO', 'application.start')
            page = JournalPage(None)
            try:
                page.show()
                APP.processEvents()
                path = Path(directory) / 'export.txt'
                with patch('gui.pages.journal.QFileDialog.getSaveFileName', return_value=(str(path), 'Text (*.txt)')):
                    page.export_button.click()
                self.assertEqual(path.read_text('utf8'), page.text.toPlainText())
            finally:
                page.close()
                page.deleteLater()

    def test_watchdog_writes_a_snapshot_for_a_stall_without_periodic_checkpoints(self):
        """Regression coverage: watchdog writes a snapshot for a stall without periodic checkpoints."""
        import importlib.util
        import time
        spec = importlib.util.spec_from_file_location('isolated_diagnostic_watchdog', diagnostics.__file__)
        isolated = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(isolated)
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(isolated, '_disk_enabled', True), \
             patch.object(isolated, '_crash_directory', Path(directory)), \
             patch.object(isolated, '_gui_watchdog_enabled', True), \
             patch.object(isolated, '_gui_seen', time.monotonic() - 30), \
             patch.object(isolated._stop, 'wait', side_effect=[False, True]):
            isolated._watchdog()
            self.assertIn('GUI unresponsive', (Path(directory) / 'last-error.txt').read_text('utf8'))
            self.assertEqual([path.name for path in Path(directory).iterdir()], ['last-error.txt'])
