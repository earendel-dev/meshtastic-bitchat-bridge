"""Small reusable widgets: the live dot, counters, links, colours.

Every metric that the window uses lives here, so the look is changed in one
file.  Sizes are expressed in font units (``em``) rather than pixels, so the
window keeps its proportions when Windows uses a different text scale.
"""

from __future__ import annotations

from i18n import tr

# Any text passed in may come from a radio or a phone.
import safe_text

import math
import time
from typing import Optional

from PySide6.QtCore import (Property, QEasingCurve, QPropertyAnimation, QSize, Qt,
                            QTimer)
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

BG = "#101620"
PANEL = "#172130"
PANEL_ALT = "#1d2a3b"
BORDER = "#304156"
TEXT = "#edf3fc"
MUTED = "#a2b1c4"
ACCENT = "#69adff"
OK = "#59cf8b"
WARN = "#edbb66"
ERROR = "#ff858d"
IDLE_GREY = "#64748b"


from gui.themes import style_sheet, set_tone, theme_color


class LiveDot(QWidget):
    """A dot that says three things at once:

    * colour — what is connected (green) or not (grey);
    * a slow breathing pulse — the bridge is alive and this link is up;
    * a short flash — a message just went through this link.
    """

    def __init__(self, parent: Optional[QWidget] = None, size: int = 12):
        """Initialize Live Dot state and its owned resources."""
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self._color = QColor(IDLE_GREY)
        self._phase = 0.0
        self._pulse = 0.0
        self._alive = True
        self._anim = QPropertyAnimation(self, b"pulse", self)
        self._anim.setDuration(700)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._step)
        self._timer.start()

    # QPropertyAnimation needs a real property to drive.
    def _get_pulse(self) -> float:
        """Return the indicator property used by the Qt animation."""
        return self._pulse

    def _set_pulse(self, value: float) -> None:
        """Update the indicator property and schedule a repaint."""
        self._pulse = float(value)
        self.update()

    pulse = Property(float, _get_pulse, _set_pulse)

    @property
    def color(self) -> QColor:
        """Read or update the live indicator color and schedule its repaint."""
        return QColor(theme_color(self, self._color.name()))

    def set_state(self, color: str, alive: bool = True) -> None:
        """Update state and synchronize dependent Live Dot state."""
        self._color = QColor(color)
        self._alive = alive
        self.update()

    def flash(self) -> None:
        """Show a temporary activity highlight without changing connection ownership."""
        self._anim.stop()
        self._anim.start()

    def _step(self) -> None:
        """Step the current state for Live Dot."""
        self._phase = (self._phase + 0.06) % 1.0
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Draw the indicator using the current state and animation value."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = self._size
        painter.setPen(Qt.PenStyle.NoPen)
        if self._alive:
            breath = 0.5 + 0.5 * math.sin(self._phase * 2 * math.pi)
            halo = QColor(theme_color(self, self._color.name()))
            halo.setAlphaF(0.10 + 0.22 * breath)
            painter.setBrush(halo)
            painter.drawEllipse(0, 0, size, size)
        if self._pulse > 0:
            ring = QColor(theme_color(self, self._color.name()))
            ring.setAlphaF(0.55 * self._pulse)
            painter.setBrush(ring)
            grow = int(size * 0.45 * self._pulse)
            painter.drawEllipse(-grow, -grow, size + 2 * grow, size + 2 * grow)
        core = int(size * 0.55)
        off = (size - core) / 2
        painter.setBrush(self.color)
        painter.drawEllipse(int(off), int(off), core, core)


class Counter(QFrame):
    """One number with a caption; flashes when the number grows."""

    def __init__(self, caption: str, parent: Optional[QWidget] = None):
        """Initialize Counter state and its owned resources."""
        super().__init__(parent)
        self.setObjectName("Counter")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(2)
        self.value = QLabel("0")
        self.value.setObjectName("Value")
        self.caption = QLabel(caption)
        self.caption.setObjectName("Muted")
        self.caption.setWordWrap(True)
        self.caption.setSizePolicy(QSizePolicy.Policy.Ignored,
                                   QSizePolicy.Policy.Preferred)
        layout.addWidget(self.value)
        layout.addWidget(self.caption)
        self._flash_until = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._restore)
        self._timer.start()

    def set_value(self, number: int, tooltip: str = "") -> None:
        """Update value and synchronize dependent Counter state."""
        text = str(number)
        if self.value.text() != text:
            self.value.setText(text)
            if number:
                self.flash()
        if tooltip:
            # A tooltip may repeat a radio or node name: one clean line.
            self.setToolTip(safe_text.plain(tooltip, limit=safe_text.TEXT_LIMIT))

    def flash(self) -> None:
        """Show a temporary activity highlight without changing connection ownership."""
        self._flash_until = time.monotonic() + 1.2
        set_tone(self.value, ACCENT)

    def _restore(self) -> None:
        """Restore the current state for Counter."""
        if self._flash_until and time.monotonic() > self._flash_until:
            self._flash_until = 0.0
            set_tone(self.value, TEXT)


class Switch(QCheckBox):
    """A checkbox used as the on/off switch of one function."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        """Initialize Switch state and its owned resources."""
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class ChoiceRow(QFrame):
    """One radio button and the line that says what it does.

    The name sits to the right of the switch, the way settings screens do
    it: the switch is something to press, the text is what it means.  The
    selected row is tinted, so a glance is enough to see which mode is on.
    """

    def __init__(self, text: str, hint: str = "",
                 parent: Optional[QWidget] = None):
        """Initialize Choice Row state and its owned resources."""
        super().__init__(parent)
        from PySide6.QtWidgets import QRadioButton
        self.setObjectName("Choice")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(10)
        self.button = QRadioButton()
        self.button.setMinimumWidth(0)
        outer.addWidget(self.button, 0, Qt.AlignmentFlag.AlignTop)
        text_box = QWidget()
        text_box.setStyleSheet("background: transparent;")
        column = QVBoxLayout(text_box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.title = QLabel(text)
        self.title.setWordWrap(True)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored,
                                 QSizePolicy.Policy.Preferred)
        column.addWidget(self.title)
        self.hint = QLabel(hint)
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored,
                                QSizePolicy.Policy.Preferred)
        self.hint.setVisible(bool(hint))
        column.addWidget(self.hint)
        outer.addWidget(text_box, 1)
        self.button.toggled.connect(self._paint)

    def _paint(self, on: bool) -> None:
        # The tint goes on the frame itself: an unscoped «QWidget» rule here
        # would be inherited by every label inside and add its padding and
        # border to each of them, which made the page wider than the window.
        """Paint the current state for Choice Row."""
        self.setProperty("on", "yes" if on else "no")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def paint_now(self) -> None:
        """Redraw the row after a click that the group did not undo."""
        self._paint(self.button.isChecked())

    def setChecked(self, on: bool) -> None:
        """Set the selection indicator and refresh the choice-row appearance."""
        self.button.setChecked(on)

    def isChecked(self) -> bool:
        """Return the explicit choice-row selection state."""
        return self.button.isChecked()


class Fold(QWidget):
    """A named block that opens and closes with one press on its title.

    The step «Sync» carries four separate things; all of them
    open at once would be a wall of switches.  One pattern for every block
    — a small arrow, a bold name and one muted line about what is inside —
    so the page reads as a list of equal items, not as buttons and frames
    of different kinds.  A closed block shows its state in that line, so a
    beginner can tell «off» from «open» without opening it.
    """

    def __init__(self, title: str, hint: str = "",
                 parent: Optional[QWidget] = None):
        """Initialize Fold state and its owned resources."""
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.head = QToolButton()
        self.head.setCheckable(True)
        self.head.setChecked(False)
        self.head.setText(title)
        self.head.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setArrowType(Qt.ArrowType.RightArrow)
        self.head.setSizePolicy(QSizePolicy.Policy.Ignored,
                                QSizePolicy.Policy.Fixed)
        self.head.setStyleSheet(
            f"QToolButton {{ background: transparent; border: none;"
            f" font-weight: 600; padding: 2px 0;"
            f" min-height: 1.6em; }}"
            )
        self.head.toggled.connect(self._toggle)
        layout.addWidget(self.head)
        self.hint = QLabel(hint)
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored,
                                QSizePolicy.Policy.Preferred)
        self.hint.setContentsMargins(22, 0, 0, 0)
        layout.addWidget(self.hint)
        self.content = QWidget()
        self.content.setStyleSheet("QWidget { background: transparent; }")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(22, 2, 0, 4)
        self.content_layout.setSpacing(6)
        self.content.hide()          # closed until the owner asks
        layout.addWidget(self.content)

    def add(self, widget: QWidget) -> QWidget:
        """Add the current state for Fold."""
        self.content_layout.addWidget(widget)
        return widget

    def add_layout(self, layout) -> None:
        """Add layout for Fold."""
        self.content_layout.addLayout(layout)

    @property
    def open(self) -> bool:
        """Report the current open condition for Fold."""
        return self.head.isChecked()

    def set_open(self, on: bool) -> None:
        """Update open and synchronize dependent Fold state."""
        self.head.setChecked(bool(on))

    def set_hint(self, text: str) -> None:
        """Update hint and synchronize dependent Fold state."""
        self.hint.setText(text or "")

    def _toggle(self, on: bool) -> None:
        """Toggle the current state for Fold."""
        self.head.setArrowType(
            Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.content.setVisible(on)


class LinkRow(QWidget):
    """Name of a link, a live dot and one line of detail."""

    def __init__(self, title: str, parent: Optional[QWidget] = None):
        """Initialize Link Row state and its owned resources."""
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.dot = LiveDot()
        self.title = QLabel(title)
        self.title.setMinimumWidth(0)
        self.detail = QLabel("—")
        self.detail.setObjectName("Muted")
        self.detail.setWordWrap(True)
        self.detail.setSizePolicy(QSizePolicy.Policy.Ignored,
                                  QSizePolicy.Policy.Preferred)
        layout.addWidget(self.dot)
        layout.addWidget(self.title)
        layout.addWidget(self.detail, 1)

    def set_state(self, connected: bool, detail: str) -> None:
        """Update state and synchronize dependent Link Row state."""
        self.dot.set_state(OK if connected else IDLE_GREY, alive=connected)
        # The detail names a radio or a chat, both written elsewhere.
        self.detail.setText(safe_text.plain(detail, limit=safe_text.TEXT_LIMIT)
                            or "—")

    def flash(self) -> None:
        """Show a temporary activity highlight without changing connection ownership."""
        self.dot.flash()
