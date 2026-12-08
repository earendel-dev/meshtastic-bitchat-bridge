"""Offline release documentation; opening it never starts a browser."""
from pathlib import Path
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout
from i18n import tr


def show_privacy(parent=None):
    """Show the bundled README and navigate to its privacy section."""
    root = Path(sys._MEIPASS) if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2]
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr('Privacy documentation'))
    dialog.resize(620, 560)
    layout = QVBoxLayout(dialog)
    browser = QTextBrowser()
    browser.setOpenLinks(False)
    browser.setOpenExternalLinks(False)
    browser.setMarkdown((root / 'README.md').read_text(encoding='utf-8'))
    layout.addWidget(browser)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    # Markdown anchors differ between Qt versions; find the actual section.
    QTimer.singleShot(0, lambda: browser.find('Privacy modes and emergency cleanup'))
    dialog.exec()
    dialog.deleteLater()
