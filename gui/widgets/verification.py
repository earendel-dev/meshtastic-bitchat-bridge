"""QR rendering and bounded camera decoding; never log scanned identity data."""
from concurrent.futures import ThreadPoolExecutor
import time

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QImage, QPainter, QColor, QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from i18n import tr


def qr_image(value):
    """Encode a verification link as a QR image with a quiet margin."""
    import qrcode
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(value)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    scale, size = 3, len(matrix)
    image = QImage(size * scale, size * scale, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                painter.fillRect(x * scale, y * scale, scale, scale, QColor('black'))
    painter.end()
    return image


def decode_qr(image):
    """Decode a QR image and return its verification-link text."""
    import zxingcpp
    if image.isNull() or image.width() * image.height() > 25_000_000:
        raise ValueError('Invalid QR image size')
    barcode = zxingcpp.read_barcode(image, formats=zxingcpp.BarcodeFormat.QRCode)
    if not barcode or len(barcode.text.encode('utf-8')) > 4096:
        raise ValueError('Verification QR was not found')
    return barcode.text


class CameraDialog(QDialog):
    def __init__(self, parent=None):
        """Initialize Camera Dialog state and its owned resources."""
        super().__init__(parent)
        from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices
        from PySide6.QtMultimediaWidgets import QVideoWidget
        self.setWindowTitle(tr('Scan verification QR'))
        self.resize(480, 360)
        self.value = None
        self._last_frame = 0
        self._future = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='qr-camera')
        layout = QVBoxLayout(self)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.video = QVideoWidget()
        layout.addWidget(self.video)
        self.camera = None
        devices = QMediaDevices.videoInputs()
        if devices:
            self.camera = QCamera(devices[0], self)
            self.capture = QMediaCaptureSession(self)
            self.capture.setCamera(self.camera)
            self.capture.setVideoOutput(self.video)
            self.video.videoSink().videoFrameChanged.connect(self._frame)
            self.camera.errorOccurred.connect(lambda *_: self.status.setText(tr('Camera unavailable')))
            self.camera.start()
        else:
            self.status.setText(tr('Camera unavailable'))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._timer.start(100)
        self.finished.connect(self._stop)

    def _frame(self, frame):
        """Decode a camera frame without blocking the GUI event loop."""
        if self._future is not None or time.monotonic() - self._last_frame < .5:
            return
        self._last_frame = time.monotonic()
        self._future = self._executor.submit(decode_qr, frame.toImage().copy())

    def _poll(self):
        """Poll the current state for Camera Dialog."""
        if self._future is None or not self._future.done():
            return
        future, self._future = self._future, None
        try:
            self.value = future.result()
        except ValueError:
            return
        except Exception:
            self.status.setText(tr('Unable to decode QR'))
            return
        self.accept()

    def _stop(self, *_):
        """Stop the current state for Camera Dialog."""
        self._timer.stop()
        if self.camera:
            self.camera.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
