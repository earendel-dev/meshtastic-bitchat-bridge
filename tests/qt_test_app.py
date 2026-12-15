"""Own the test QApplication and dispose its widgets before Python finalizes Qt."""
import atexit

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
import shiboken6

APP = QApplication.instance() or QApplication([])


def close_test_widgets():
    """Close test widgets for qt test app."""
    if not shiboken6.isValid(APP):
        return
    # processEvents alone does not drain DeferredDelete outside an exec loop.
    # Leaving windows pending until module teardown can crash the Qt platform
    # plugin after unittest has already printed a successful result.
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    APP.processEvents()
    shiboken6.delete(APP)


atexit.register(close_test_widgets)
