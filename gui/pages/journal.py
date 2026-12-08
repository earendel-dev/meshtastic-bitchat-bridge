"""Live, read-only anonymous diagnostics and explicit TXT export."""
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QPushButton

import diagnostics
from i18n import tr
from ..widgets.dialogs import inform
from .base import Page
from ..journal_view import JournalView


class JournalPage(Page):
    title = 'Journal'

    def __init__(self, session, storage_allowed=True):
        """Initialize Journal Page state and its owned resources."""
        super().__init__(session)
        self.storage_allowed = storage_allowed
        self.export_button = QPushButton(tr('Export TXT'))
        self.export_button.clicked.connect(self._export)
        self.export_button.setEnabled(storage_allowed)
        self.body.addWidget(self.export_button)
        self.journal_view = JournalView(diagnostics.JOURNAL.journal_snapshot, tr, storage_allowed,
                                        header=diagnostics.JOURNAL.header)
        self.text = self.journal_view.text
        self.text.setMinimumHeight(300)
        self.body.addWidget(self.journal_view)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def refresh(self):
        """Refresh the current state for Journal Page."""
        self.journal_view.refresh()

    def _export(self):
        """Export the current state for Journal Page."""
        if not self.storage_allowed:
            return
        displayed = self.text.toPlainText()
        path, _ = QFileDialog.getSaveFileName(self, tr('Export TXT'), 'MeshBridge-diagnostics.txt', 'Text (*.txt)')
        if path:
            try:
                Path(path).write_text(displayed, encoding='utf-8')
            except OSError:
                inform(self, tr('Journal'), tr('Unable to export diagnostics.'))
