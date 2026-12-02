"""Explicit, single-device choice independent of keyboard row focus."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QListWidget, QListWidgetItem


class DeviceList(QListWidget):
    choiceChanged = Signal(int)

    def __init__(self, parent=None):
        """Initialize Device List state and its owned resources."""
        super().__init__(parent)
        self.itemChanged.connect(self._changed)
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setSpacing(0)

    def add_device(self, text, tooltip=""):
        """Add device for Device List."""
        item = QListWidgetItem(text)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Unchecked)
        item.setToolTip(tooltip)
        self.addItem(item)
        return item

    def chosen_row(self):
        """Return the checked device index, or no selection."""
        return next((i for i in range(self.count())
                     if self.item(i).checkState() == Qt.CheckState.Checked), -1)

    def choose(self, row):
        """Choose the current state for Device List."""
        was_blocked = self.blockSignals(True)
        try:
            for i in range(self.count()):
                self.item(i).setCheckState(Qt.CheckState.Checked if i == row
                                          else Qt.CheckState.Unchecked)
        finally:
            self.blockSignals(was_blocked)

    def _changed(self, item):
        """Publish the edited selection and update dependent controls."""
        row = self.row(item) if item.checkState() == Qt.CheckState.Checked else -1
        self.choose(row)
        self.choiceChanged.emit(row)
