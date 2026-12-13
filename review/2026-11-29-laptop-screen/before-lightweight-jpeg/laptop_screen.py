"""Brief, locally approved screen sharing in the laptop phone service."""
from concurrent.futures import Future
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import secrets
from threading import Lock
import time

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QImage
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


HEARTBEAT = 12
APPROVAL_TIME = 40
SHARING_TIME = 300
TARGET_FRAME_BYTES = 256 * 1024


class MouseInput(ctypes.Structure):
    _fields_ = [('x', wintypes.LONG), ('y', wintypes.LONG), ('data', wintypes.DWORD),
                ('flags', wintypes.DWORD), ('time', wintypes.DWORD), ('extra', ctypes.c_size_t)]


class KeyInput(ctypes.Structure):
    _fields_ = [('key', wintypes.WORD), ('scan', wintypes.WORD), ('flags', wintypes.DWORD),
                ('time', wintypes.DWORD), ('extra', ctypes.c_size_t)]


class InputData(ctypes.Union):
    _fields_ = [('mouse', MouseInput), ('key', KeyInput)]


class Input(ctypes.Structure):
    _fields_ = [('kind', wintypes.DWORD), ('data', InputData)]


class WindowsDesktop:
    def __init__(self):
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.user.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.user.OpenInputDesktop.restype = wintypes.HANDLE
        self.user.CloseDesktop.argtypes = [wintypes.HANDLE]
        self.user.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        self.user.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
        self.user.SendInput.restype = wintypes.UINT
        self.kernel = ctypes.windll.kernel32
        self.session = wintypes.DWORD()
        if not self.kernel.ProcessIdToSessionId(self.kernel.GetCurrentProcessId(), ctypes.byref(self.session)):
            raise OSError('Could not identify the laptop desktop session.')

    def ready(self):
        if self.kernel.WTSGetActiveConsoleSessionId() != self.session.value:
            return False
        desktop = self.user.OpenInputDesktop(0, False, 0x0001)  # DESKTOP_READOBJECTS
        if not desktop:
            return False
        try:
            name = ctypes.create_unicode_buffer(64)
            size = wintypes.DWORD()
            return bool(self.user.GetUserObjectInformationW(
                desktop, 2, name, ctypes.sizeof(name), ctypes.byref(size))) and name.value == 'Default'
        finally:
            self.user.CloseDesktop(desktop)

    def _send(self, events):
        items = (Input * len(events))(*events)
        return self.user.SendInput(len(items), items, ctypes.sizeof(Input)) == len(items)

    def click(self, point):
        QCursor.setPos(point)
        if QCursor.pos() != point:
            return False
        return self._send([Input(0, InputData(mouse=MouseInput(flags=flag))) for flag in (0x0002, 0x0004)])

    def type_text(self, text):
        payload = text.encode('utf-16-le')
        units = [int.from_bytes(payload[i:i+2], 'little') for i in range(0, len(payload), 2)]
        return self._send([Input(1, InputData(key=KeyInput(0, unit, flag)))
                           for unit in units for flag in (0x0004, 0x0006)])


@dataclass
class Share:
    id: str
    token: str
    session_end: float
    deadline: float
    heartbeat: float
    active: bool = False
    frame: bytes | None = None
    frame_type: str = 'image/jpeg'
    frame_revision: int = 0
    source: QImage | None = None
    changed_at: float = 0
    tried_sharp: bool = False
    geometry: object = None
    command: tuple | None = None


def encode_frame(image, size, codec, quality):
    if image.width() > size.width() or image.height() > size.height():
        image = image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, codec, quality):
        raise OSError('Screen encoding failed.')
    return bytes(buffer.data())


class LaptopScreen:
    """HTTP workers update bounded state. Only the Qt thread accesses Windows."""
    def __init__(self, qt, desktop, *, clock=time.monotonic):
        self.qt, self.desktop, self.clock = qt, desktop, clock
        self.lock = Lock()
        self.share = None
        self.last_end = None
        self.displayed = None
        self.window = QDialog(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                              | Qt.WindowType.WindowCloseButtonHint)
        self.window.setWindowTitle('LYA laptop access')
        layout = QVBoxLayout(self.window)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(300)
        layout.addWidget(self.label)
        self.approve = QPushButton('Share screen and allow control')
        self.approve.setAutoDefault(False)
        self.approve.clicked.connect(self._approve)
        layout.addWidget(self.approve)
        self.cancel = QPushButton('Decline')
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.window.reject)
        layout.addWidget(self.cancel)
        self.window.rejected.connect(self._decline)
        self.timer = QTimer(self.window)
        self.timer.timeout.connect(self._tick)
        self.timer.start(165)

    def _live(self, now):
        share = self.share
        if share:
            if now >= share.session_end:
                self._end('signed-out')
            elif now >= share.deadline:
                self._end('timeout' if share.active else 'approval-timeout')
            elif now >= share.heartbeat + HEARTBEAT:
                self._end('connection-lost')
        return self.share

    def _end(self, reason):
        if self.share:
            self.last_end = (self.share.token, self.share.id, reason)
            if self.share.command:
                _, reply = self.share.command
                if reply.set_running_or_notify_cancel():
                    reply.set_result({'phase': 'ended', 'reason': reason})
            self.share = None

    def request(self, token, remaining):
        with self.lock:
            now = self.clock()
            if remaining <= 0 or self._live(now):
                raise PermissionError('Finish the current laptop sharing request first.')
            self.last_end = None
            self.share = Share(secrets.token_urlsafe(24), token, now + remaining, now + APPROVAL_TIME, now)
            return self.share.id

    def stop(self, token=None):
        with self.lock:
            if self.share and (token is None or self.share.token == token):
                self._end('stopped')

    def phone(self, path, token, data):
        share_id = data.get('share')
        if type(share_id) is not str or (path == '/screen/stop' and set(data) != {'share'}):
            raise ValueError('Invalid sharing request.')
        if path == '/screen/frame':
            after = data.get('after', 0)
            if set(data) - {'share', 'after'} or type(after) is not int or not 0 <= after <= 10000:
                raise ValueError('Invalid frame revision.')
        with self.lock:
            now = self.clock()
            share = self._live(now)
            if not share or (share.token, share.id) != (token, share_id):
                if self.last_end and self.last_end[:2] == (token, share_id):
                    return {'phase': 'ended', 'reason': self.last_end[2]}
                return {'phase': 'ended'}
            if path == '/screen/stop':
                self._end('stopped')
                return {'phase': 'ended'}
            if path == '/screen/frame':
                share.heartbeat = now
                if share.frame is None:
                    return {'phase': 'active' if share.active else 'pending'}
                if after == share.frame_revision:
                    return {'phase': 'live'}
                return share.frame, share.frame_revision, share.frame_type
            if not share.active or not share.frame or share.command is not None:
                raise InterruptedError('Screen input is unavailable.')
            if set(data) == {'share', 'x', 'y'} and all(type(data[k]) is int and 0 <= data[k] < 10000 for k in ('x', 'y')):
                command = ('click', data['x'], data['y'])
            elif (set(data) == {'share', 'text'} and type(data['text']) is str
                  and 1 <= len(data['text']) <= 120 and data['text'].isprintable()):
                command = ('text', data['text'])
            else:
                raise ValueError('Invalid screen input.')
            reply = Future()
            share.command = command, reply
            return reply

    def _approve(self):
        with self.lock:
            now = self.clock()
            share = self._live(now)
            if (not share or share.id != self.displayed or share.active
                    or not self.window.isVisible() or not self.desktop.ready()):
                return
            self.approve.hide()
            self.cancel.setText('Stop sharing')
            self.label.setText('LYA is sharing this screen. Your iPhone can click and type.')
            share.active = True
            share.deadline = now + SHARING_TIME

    def _decline(self):
        with self.lock:
            if self.share and self.share.id == self.displayed:
                self._end('stopped' if self.share.active else 'declined')
            self.displayed = None

    def _tick(self):
        with self.lock:
            try:
                capture = self._update()
            except Exception:
                self._end('capture-unavailable')
                self.window.hide()
                return
        if capture:
            share, screen = capture
            try:
                self._capture(share, screen)
            except Exception:
                with self.lock:
                    if self.share is share:
                        self._end('capture-unavailable')
                        self.window.hide()

    def _update(self):
        share = self._live(self.clock())
        if not share or not self.desktop.ready():
            self._end('desktop-unavailable')
            self.displayed = None
            self.window.hide()
            return
        if not share.active:
            if self.displayed != share.id:
                self.window.hide()
                self.label.setText('Your verified iPhone is asking to see and control this screen. '
                                   'Approve only if you expect this request.')
                self.approve.show()
                self.cancel.setText('Decline')
                self.window.adjustSize()
                self.window.move(self.qt.primaryScreen().availableGeometry().topLeft() + QPoint(24, 24))
                self.window.showNormal()
                self.window.raise_()
                self.cancel.setFocus()
                self.displayed = share.id
            return
        if not self.window.isVisible() or not self.window.windowHandle().isExposed():
            self._end('notice-unavailable')
            return
        screen = self.qt.primaryScreen()
        geometry = screen.geometry()
        if share.geometry is not None and share.geometry != geometry:
            self._end('display-changed')
            self.window.hide()
            return
        share.geometry = geometry
        if share.command:
            (command, reply), share.command = share.command, None
            if reply.set_running_or_notify_cancel():
                applied = False
                try:
                    if command[0] == 'click':
                        point = geometry.topLeft() + QPoint(command[1] * geometry.width() // 10000,
                                                            command[2] * geometry.height() // 10000)
                        if not self.window.frameGeometry().contains(point):
                            applied = self.desktop.click(point)
                    elif not self.window.isActiveWindow():
                        applied = self.desktop.type_text(command[1])
                except OSError:
                    applied = False
                reply.set_result({'phase': 'active', 'applied': bool(applied)})
        return share, screen

    def _capture(self, share, screen):
        geometry = share.geometry
        image = screen.grabWindow(0, 0, 0, geometry.width(), geometry.height()).toImage()
        if image.isNull():
            raise OSError('Screen unavailable.')
        sharp_size = QSize(1920, 1080)
        if image.width() > sharp_size.width() or image.height() > sharp_size.height():
            image = image.scaled(sharp_size, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        now = self.clock()
        changed = image != share.source
        if changed:
            frame_type = 'image/jpeg'
            frame = encode_frame(image, QSize(1600, 1000), 'JPEG', 70)
            if len(frame) > TARGET_FRAME_BYTES:
                frame = encode_frame(image, QSize(1152, 800), 'JPEG', 55)
        elif not share.tried_sharp and now - share.changed_at >= .55:
            share.tried_sharp = True
            try:
                frame = encode_frame(image, sharp_size, 'PNG', 70)
            except OSError:
                return  # Keep the current frame if the optional sharper image cannot be encoded.
            if len(frame) > TARGET_FRAME_BYTES:
                return
            frame_type = 'image/png'
        else:
            return
        with self.lock:
            if self._live(self.clock()) is not share:
                return
            if changed:
                share.source, share.changed_at, share.tried_sharp = image, now, False
            if frame != share.frame:
                share.frame, share.frame_type = frame, frame_type
                share.frame_revision += 1
