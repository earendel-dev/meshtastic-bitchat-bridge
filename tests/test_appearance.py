"""Appearance changes persist locally and never replace the live Bitchat client."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtGui import QPalette
from qt_test_app import APP
import bridge
from gui.main import window_for_ui_test
from gui.core.session import EngineConfig
from gui.themes import THEMES


class AppearanceTests(unittest.TestCase):
    """Exercise profile persistence, temporary sessions, failure and current widget identity."""

    def setUp(self):
        """Restore the application-wide native palette after each appearance check."""
        self.addCleanup(APP.setPalette, QPalette(APP.palette()))

    def test_live_themes_persist_without_rebuilding_or_losing_draft(self):
        """Each theme selection reuses the same client and updates its protected profile."""
        with tempfile.TemporaryDirectory() as directory:
            path=str(Path(directory)/'profile.config')
            bridge.save_config(path,{})
            window=window_for_ui_test(EngineConfig(config_path=path, ui_theme='dark'))
            self.addCleanup(window.close)
            owner=window._bridge
            book=window.contacts_page.book
            book.set_rows([dict(key='a'*16,name='fixture',note='saved')])
            book.list.setCurrentRow(0)
            book.notes.setPlainText('unfinished local note')
            contacts=window.pages.index(window.contacts_page)
            self.assertEqual(window.tabs.tabText(contacts+1),'Status')
            for theme in ('light','bitchat','dark'):
                window.settings.theme.setCurrentIndex(window.settings.theme.findData(theme))
                APP.processEvents()
                self.assertEqual(window.property('uiTheme'),theme)
                self.assertEqual(bridge.load_config(path)['ui_theme'],theme)
                self.assertIs(window._bridge,owner)
                self.assertIs(window.contacts_page.book,book)
                self.assertEqual(book.notes.toPlainText(),'unfinished local note')
                self.assertEqual(book.selected()['key'],'a'*16)
            bridge.secure_config.forget(path)

    def test_temporary_theme_never_writes_a_profile(self):
        """Temporary mode remembers appearance only in this live session."""
        window=window_for_ui_test(EngineConfig(privacy_mode=True))
        self.addCleanup(window.close)
        with patch.object(bridge,'save_config') as save:
            window.settings.theme.setCurrentIndex(window.settings.theme.findData('bitchat'))
        self.assertEqual(window.property('uiTheme'),'bitchat')
        save.assert_not_called()

    def test_failed_save_keeps_previous_theme_and_selector(self):
        """A protected-write failure must not claim the new theme was saved."""
        with tempfile.TemporaryDirectory() as directory:
            path=str(Path(directory)/'profile.config')
            bridge.save_config(path,{})
            window=window_for_ui_test(EngineConfig(config_path=path, ui_theme='dark'))
            self.addCleanup(window.close)
            with patch.object(bridge,'save_config',side_effect=bridge.secure_config.ConfigError('fixture')):
                window.settings.theme.setCurrentIndex(window.settings.theme.findData('light'))
            self.assertEqual(window.property('uiTheme'),'dark')
            self.assertEqual(window.settings.theme.currentData(),'dark')
            self.assertEqual(window._bridge.cfg.ui_theme,'dark')
            bridge.secure_config.forget(path)

    def test_palettes_keep_readable_text_and_state_contrast(self):
        """Light and dark foregrounds must stay readable, including readiness colors."""
        def luminance(hex_color):
            """Compute relative sRGB luminance for a readable status foreground."""
            values=[int(hex_color[i:i+2],16)/255 for i in (1,3,5)]
            values=[v/12.92 if v<=0.04045 else ((v+0.055)/1.055)**2.4 for v in values]
            return sum(a*b for a,b in zip(values,(0.2126,0.7152,0.0722)))
        for name,colors in THEMES.items():
            for foreground in ('TEXT','MUTED','OK','ERROR','WARN'):
                a,b=sorted((luminance(colors[foreground]),luminance(colors['BG'])))
                self.assertGreaterEqual((b+0.05)/(a+0.05),4.5,(name,foreground))

    def test_binary_source_inputs_are_not_newline_normalized(self):
        """A source archive must preserve font bytes containing CRLF sequences."""
        import importlib.util
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('appearance_source_manifest',root/'tools/source_manifest.py')
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'font.ttf'
            payload=b'\x00\x01font\r\ndata'
            path.write_bytes(payload)
            self.assertEqual(module.source_bytes(path),payload)
            text=Path(directory)/'source.py'
            text.write_bytes(b'pass\r\n')
            self.assertEqual(module.source_bytes(text),b'pass\n')
