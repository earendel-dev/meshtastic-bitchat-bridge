"""One GUI process per protected profile; later launches activate its window."""
import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, QLockFile, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class ProfileInstance(QObject):
    activated = Signal()

    def __init__(self, profile, parent=None, memory_only=False):
        """Initialize Profile Instance state and its owned resources."""
        super().__init__(parent)
        path = Path(profile).resolve()
        if not memory_only:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.name = 'MeshBridge-' + hashlib.sha256(str(path).casefold().encode()).hexdigest()[:32]
        self.path = path
        self.lock = None
        if not memory_only:
            self.acquire_storage_lock(create_only=True)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._activate)

    def acquire(self):
        """Acquire the current state for Profile Instance."""
        client = QLocalSocket()
        client.connectToServer(self.name)
        if client.waitForConnected(150):
            client.disconnectFromServer()
            return False
        if self.lock is None:
            if self.server.listen(self.name):
                return True
            raise OSError('This profile is already in use')
        if self.lock.tryLock(0):
            QLocalServer.removeServer(self.name)
            if not self.server.listen(self.name):
                self.lock.unlock()
                raise OSError('Unable to create the application activation endpoint')
            return True
        client = QLocalSocket()
        client.connectToServer(self.name)
        if client.waitForConnected(1000):
            client.disconnectFromServer()
            return False
        raise OSError('This profile is already in use by another application instance')

    def acquire_storage_lock(self, create_only=False):
        """Acquire storage lock for Profile Instance."""
        if self.lock is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = QLockFile(str(self.path) + '.lock')
        self.lock.setStaleLockTime(0)
        if not create_only and not self.lock.tryLock(0):
            self.lock = None
            raise OSError('Profile lock unavailable')

    def release_storage_lock(self):
        """Release storage lock for Profile Instance."""
        if self.lock is not None:
            self.lock.unlock()
            self.lock = None

    def _activate(self):
        """Notify the existing profile instance that its window should be raised."""
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.disconnectFromServer()
            socket.deleteLater()
            self.activated.emit()

    def close(self):
        """Stop owned Profile Instance work and release its resources."""
        self.server.close()
        self.release_storage_lock()
