"""Plain-text, single-step confirmation dialogs."""

from __future__ import annotations

from i18n import tr

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QWidget


def _plain(box: QMessageBox, text: str) -> None:
    """Text that may carry a phone's own name, never rendered as markup."""
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)


def confirm_once(parent: Optional[QWidget], title: str, warning: str) -> bool:
    """One explicit decision, with device-provided text rendered literally."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Icon.Question)
    _plain(box, warning)
    box.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok)
    box.setDefaultButton(QMessageBox.StandardButton.Cancel)
    box.button(QMessageBox.StandardButton.Ok).setText(tr('Confirm'))
    box.button(QMessageBox.StandardButton.Cancel).setText(tr('Cancel'))
    return box.exec() == QMessageBox.StandardButton.Ok


def confirm_twice(parent: Optional[QWidget], title: str, warning: str,
                  first: str = '', second: str = '', ask_second: bool = True) -> bool:
    """Compatibility entry point for legacy pages; always asks only once."""
    return confirm_once(parent, title, warning)


def inform(parent: Optional[QWidget], title: str, text: str) -> None:
    """Inform the current state for dialogs."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Icon.Information)
    _plain(box, text)
    box.exec()
