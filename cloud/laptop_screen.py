"""Brief, locally approved screen sharing in the laptop phone service."""
from concurrent.futures import Future
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
from pathlib import Path
import secrets
import subprocess
from threading import Lock
import time

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QImage
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


HEARTBEAT = 12
APPROVAL_TIME = 40
SHARING_TIME = 300
APP_NAMES = {'calculator': 'calc.exe', 'notepad': 'notepad.exe'}
SCREEN_KEYS = {'enter': 0x0D, 'escape': 0x1B, 'backspace': 0x08}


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

    def click(self, point, *, twice=False):
        return self._point_input(point, twice=twice)

    def _point_input(self, point, *, twice=False, text=''):
        QCursor.setPos(point)
        if QCursor.pos() != point:
            return False
        flags = (0x0002, 0x0004) * (2 if twice else 1)
        mouse = [Input(0, InputData(mouse=MouseInput(flags=flag))) for flag in flags]
        return self._send(mouse + self._text_events(text))

    def type_at(self, point, text):
        return self._point_input(point, text=text)

    @staticmethod
    def _text_events(text):
        payload = text.encode('utf-16-le')
        units = [int.from_bytes(payload[i:i+2], 'little') for i in range(0, len(payload), 2)]
        return [Input(1, InputData(key=KeyInput(0, unit, flag))) for unit in units for flag in (0x0004, 0x0006)]

    def type_text(self, text):
        return self._send(self._text_events(text))

    def press(self, name):
        sequence = [(0x12, 0), (0x73, 0), (0x73, 2), (0x12, 2)] if name == 'close-window' else [
            (SCREEN_KEYS[name], 0), (SCREEN_KEYS[name], 2)]
        return self._send([Input(1, InputData(key=KeyInput(key, 0, flags))) for key, flags in sequence])

    def open_app(self, name):
        system = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32'
        subprocess.Popen([str(system / APP_NAMES[name])], shell=False)
        return True

    def open_website(self, url):
        from brain.website_action import open_in_windows

        if not self.ready():
            raise ValueError('Unlock the Windows laptop before asking me to open the browser.')
        return open_in_windows(url)


@dataclass
class Share:
    id: str
    token: str
    session_end: float
    deadline: float
    heartbeat: float
    active: bool = False
    frame: bytes | None = None
    frame_revision: int = 0
    source: QImage | None = None
    geometry: object = None
    command: tuple | None = None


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
        self.timer.start(250)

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
                _, reply, _ = self.share.command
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
                return share.frame, share.frame_revision
            if not share.active or not share.frame or share.command is not None:
                raise InterruptedError('Screen input is unavailable.')
            valid_point = all(type(data.get(k)) is int and 0 <= data[k] < 10000 for k in ('x', 'y'))
            text = data.get('text')
            valid_text = type(text) is str and 1 <= len(text) <= 120 and text.isprintable()
            revision = data.get('revision')
            if set(data) == {'share', 'x', 'y'} and valid_point:
                command = ('click', data['x'], data['y'])
            elif (set(data) == {'share', 'x', 'y', 'gesture', 'revision'}
                    and data['gesture'] in ('click', 'open') and valid_point and type(revision) is int):
                command = (data['gesture'], data['x'], data['y'])
            elif set(data) == {'share', 'x', 'y', 'text', 'revision'} and valid_point and valid_text and type(revision) is int:
                command = ('text-at', data['x'], data['y'], text)
            elif set(data) == {'share', 'text'} and valid_text:
                command = ('text', text)
            elif (set(data) == {'share', 'key'} and type(data['key']) is str and data['key'] in SCREEN_KEYS):
                command = ('key', data['key'])
            elif (set(data) == {'share', 'key', 'revision'} and data['key'] == 'close-window'
                    and type(revision) is int):
                command = ('key', 'close-window')
            elif set(data) == {'share', 'app'} and type(data['app']) is str and data['app'] in APP_NAMES:
                command = ('app', data['app'])
            else:
                raise ValueError('Invalid screen input.')
            if revision is not None and revision != share.frame_revision:
                return {'phase': 'active', 'applied': False, 'stale': True}
            reply = Future()
            share.command = command, reply, revision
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
            (command, reply, revision), share.command = share.command, None
            if reply.set_running_or_notify_cancel():
                if revision is not None and revision != share.frame_revision:
                    reply.set_result({'phase': 'active', 'applied': False, 'stale': True})
                    return share, screen
                applied = False
                try:
                    if command[0] in ('click', 'open', 'text-at'):
                        point = geometry.topLeft() + QPoint(command[1] * geometry.width() // 10000,
                                                            command[2] * geometry.height() // 10000)
                        if not self.window.frameGeometry().contains(point):
                            if command[0] == 'text-at':
                                applied = self.desktop.type_at(point, command[3])
                            else:
                                applied = self.desktop.click(point, twice=True) if command[0] == 'open' else self.desktop.click(point)
                    elif command[0] == 'app':
                        applied = self.desktop.open_app(command[1])
                    elif command[0] == 'key' and not self.window.isActiveWindow():
                        applied = self.desktop.press(command[1])
                    elif command[0] == 'text' and not self.window.isActiveWindow():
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
        size = QSize(1280, 900)
        if image.width() > size.width() or image.height() > size.height():
            image = image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        if image == share.source:
            return
        buffer = QBuffer()
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, 'JPEG', 56):
            raise OSError('Screen encoding failed.')
        frame = bytes(buffer.data())
        with self.lock:
            if self._live(self.clock()) is not share:
                return
            share.source = image
            if frame != share.frame:
                share.frame = frame
                share.frame_revision += 1
