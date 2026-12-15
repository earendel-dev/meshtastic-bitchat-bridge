"""Password entry stays out of logs; slow KDF work never blocks Qt painting."""
from concurrent.futures import ThreadPoolExecutor
import threading

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout)

import secure_config
from i18n import tr


def password_field():
    """Create a password input that does not display its contents."""
    field = QLineEdit()
    field.setEchoMode(QLineEdit.EchoMode.Password)
    field.setMaxLength(1024)
    field.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
    field.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText)
    return field


class SessionChoiceDialog(QDialog):
    def __init__(self, parent=None):
        """Initialize Session Choice Dialog state and its owned resources."""
        super().__init__(parent)
        self.setWindowTitle(tr('Local data'))
        self.choice = None
        layout = QVBoxLayout(self)
        label = QLabel(tr('Choose whether this session may save an encrypted profile.'))
        label.setWordWrap(True)
        layout.addWidget(label)
        for title, choice in [('Do not save data to disk', 'memory'), ('Use a saved profile', 'saved')]:
            button = QPushButton(tr(title))
            button.clicked.connect(lambda _checked=False, value=choice: self._choose(value))
            layout.addWidget(button)
        cancel = QPushButton(tr('Cancel'))
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)

    def _choose(self, value):
        """Choose the current state for Session Choice Dialog."""
        self.choice = value
        self.accept()


class UnlockDialog(QDialog):
    releaseProfileLock = Signal()

    def __init__(self, path, parent=None):
        """Initialize Unlock Dialog state and its owned resources."""
        super().__init__(parent)
        self.setWindowTitle(tr('Unlock client'))
        self.path, self.temporary = path, False
        self._wiping = False
        self._future = None
        self._cancelled = threading.Event()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='profile-unlock')
        self._failures = 0
        layout = QVBoxLayout(self)
        self.password = password_field()
        self.password.setPlaceholderText(tr('Profile password'))
        self.password.returnPressed.connect(self._unlock)
        layout.addWidget(self.password)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.open_button = QPushButton(tr('Unlock'))
        self.open_button.clicked.connect(self._unlock)
        layout.addWidget(self.open_button)
        temporary = QPushButton(tr('Start without saved data'))
        temporary.clicked.connect(self._temporary)
        layout.addWidget(temporary)
        cancel = QPushButton(tr('Cancel'))
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)
        wipe = QPushButton(tr('Wipe'))
        wipe.clicked.connect(self._wipe)
        layout.addWidget(wipe)
        self.finished.connect(self._finished)

    def _temporary(self):
        """Choose a fresh in-memory identity without unlocking the saved profile."""
        self.temporary = True
        self.reject()

    def _unlock(self):
        """Unlock the current state for Unlock Dialog."""
        if self._future is not None or not self.open_button.isEnabled():
            return
        value = self.password.text()
        self.password.clear()
        self.open_button.setEnabled(False)
        self.status.setText('···')
        def work(secret):
            """Complete the unlock worker step on its owning execution context."""
            try:
                secure_config.unlock(self.path, secret)
            finally:
                if self._cancelled.is_set():
                    secure_config.forget(self.path)
        self._future = self._executor.submit(work, value)
        QTimer.singleShot(50, self._poll)

    def _poll(self):
        """Poll the current state for Unlock Dialog."""
        if self._wiping or self._cancelled.is_set():
            return
        if not self._future.done():
            QTimer.singleShot(50, self._poll)
            return
        future, self._future = self._future, None
        if future.exception() is None:
            self.accept()
            return
        self._failures += 1
        self.status.setText(tr('Incorrect password or unavailable profile.'))
        QTimer.singleShot(min(15000, 1000 * 2 ** min(4, self._failures - 1)),
                          lambda: self.open_button.setEnabled(True))

    def _wipe(self):
        """Wipe the current state for Unlock Dialog."""
        from .dialogs import confirm_once
        if not confirm_once(self, tr('Wipe'), tr('Delete the saved profile and close without unlocking it?')):
            return
        import diagnostics
        import privacy_cleanup
        import contextlib
        from desktop_integration import set_login_start
        self._wiping = True
        self._cancelled.set()
        diagnostics.set_disk_enabled(False)
        secure_config.block_writes(self.path)
        secure_config.forget(self.path)
        with contextlib.suppress(OSError):
            set_login_start(False)
        result = privacy_cleanup.erase(self.path, preserve_profile_lock=True)
        self.releaseProfileLock.emit()
        diagnostics.clear_memory()
        if result.failed:
            from .dialogs import inform
            inform(self, tr('Wipe'), tr('Some application files could not be deleted. Connections are stopped.'))
        self.reject()

    def _finished(self, result):
        """Handle unlock-worker completion on the Qt thread."""
        self.password.clear()
        if result != QDialog.DialogCode.Accepted:
            self._cancelled.set()
            secure_config.forget(self.path)
        self._executor.shutdown(wait=False, cancel_futures=True)


class PasswordChangeDialog(QDialog):
    def __init__(self, protected, remove=False, parent=None):
        """Initialize Password Change Dialog state and its owned resources."""
        super().__init__(parent)
        self.setWindowTitle(tr('Profile password'))
        self.protected, self.remove = protected, remove
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.current, self.new, self.confirm = password_field(), password_field(), password_field()
        if protected:
            form.addRow(tr('Current password'), self.current)
        if not remove:
            form.addRow(tr('New password'), self.new)
            form.addRow(tr('Repeat password'), self.confirm)
        layout.addLayout(form)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept(self):
        """Accept the current state for Password Change Dialog."""
        if not self.remove and (len(self.new.text().strip()) < 12 or self.new.text() != self.confirm.text()
                                or len(self.new.text().encode('utf-8')) > 1024):
            self.status.setText(tr('Use matching passwords with at least 12 characters.'))
            return
        self.accept()

    def clear(self):
        """Discard retained Password Change Dialog state for this lifecycle."""
        for field in (self.current, self.new, self.confirm):
            field.clear()
