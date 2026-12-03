"""Laptop-hosted phone chat and local English voice using the owner passkey."""
import base64
import ctypes
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time

from audio import local_whisper
from cloud.desktop_connections import CHAT, CHAT_CHOICE, PublicModel
from cloud.mobile import Connection, PrivateHTTP
from cloud.mobile_tts import load_voice, synthesize
from security import provider_credentials
from security.owner_push import binding
from security.passkeys import check_phone_proxy, phone_host
from storage import store

PORT = 8768
HTTPS_PORT = 8443
PROXY_STARTUP_TIMEOUT = 180
PROXY_RETRY_INTERVAL = 3
VOICE_MODEL = Path(__file__).resolve().parents[1] / 'models/voice/en_US-amy-medium.onnx'


class LaptopPhone(Connection):
    laptop_hosted = True

    @staticmethod
    def lock_workstation():
        return bool(ctypes.windll.user32.LockWorkStation())


def transcribe(audio, cancelled):
    from audio.voice import RecognitionUncertain

    if cancelled.is_set():
        raise InterruptedError('Cancelled.')
    try:
        return local_whisper.transcribe(audio)
    except RecognitionUncertain:
        return ''  # The existing phone capture loop can listen again.


def speak(text, cancelled):
    return base64.b64encode(synthesize(text, model=VOICE_MODEL, cancelled=cancelled)).decode('ascii')


class ExistingOwner:
    """Use the active owner credential and its transactional assertion check."""
    def __init__(self, origin, db_path=None):
        self.origin, self.db_path = origin, db_path

    def credential(self):
        owner = store.get_owner_passkey(self.db_path)
        if not owner or owner.get('origin') != self.origin:
            return None
        return dict(data=owner['credential'], handle=owner['user_handle'], counter=owner['counter'],
                    eligible=int(owner['backup_eligible']), stamp=binding(owner), _owner=owner)

    def accept(self, record, counter, eligible):
        if not record or record['stamp'] != binding(record['_owner']):
            raise PermissionError('Owner changed.')
        store.accept_passkey_assertion(record['_owner'], counter, eligible, self.db_path)

    def invited(self, token, now):
        return False  # This service never enrolls a new passkey.


def check_chat_proxy(origin):
    host = phone_host(origin)
    check_phone_proxy(origin)  # Preserve and verify the working 443 owner gate.
    result = subprocess.run(['tailscale', 'serve', 'status', '--json'], capture_output=True,
                            check=True, timeout=3,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    config = json.loads(result.stdout)
    mapping = f'{host}:{HTTPS_PORT}'
    if ((config.get('TCP') or {}).get(str(HTTPS_PORT), {}).get('HTTPS') is not True
            or (config.get('Web') or {}).get(mapping, {}).get('Handlers', {}).get('/', {}).get('Proxy')
            != f'http://127.0.0.1:{PORT}'
            or (config.get('AllowFunnel') or {}).get(mapping)):
        raise PermissionError('Private phone chat mapping is missing or public.')


def wait_for_chat_proxy(origin):
    deadline = time.monotonic() + PROXY_STARTUP_TIMEOUT
    while True:
        try:
            check_chat_proxy(origin)
            return
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            # The private route can become available after the Windows logon task starts.
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            time.sleep(min(PROXY_RETRY_INTERVAL, remaining))


def create_app(origin, provider, db_path=None, *, voice=False):
    phone_host(origin)
    if provider not in CHAT:
        raise ValueError('Choose a public chat provider in LYA Connections first.')
    model = PublicModel(provider)

    def infer(messages, cancelled):
        if cancelled.is_set():
            raise InterruptedError('Cancelled.')
        return model.invoke(messages, task='general', sensitivity='public')

    return LaptopPhone(f'{origin}:{HTTPS_PORT}', ExistingOwner(origin, db_path), infer,
                       transcribe=transcribe if voice else None, speak=speak if voice else None)


def startup_error(code, message):
    print(f'LYA Phone Chat: {message}', file=sys.stderr, flush=True)
    return code  # Task Scheduler records this even when pythonw has no console.


def main():
    try:
        owner = store.get_owner_passkey()
        origin = owner.get('origin') if owner else None
        phone_host(origin)
    except Exception:
        return startup_error(10, 'The enrolled private owner gate could not be read.')
    try:
        wait_for_chat_proxy(origin)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return startup_error(11, 'The private Tailscale routes did not become ready.')
    provider = provider_credentials.read(CHAT_CHOICE)
    if provider not in CHAT:
        return startup_error(12, 'Choose a public chat provider in LYA Connections first.')
    voice = False
    if local_whisper.available() and VOICE_MODEL.is_file() and VOICE_MODEL.with_suffix('.onnx.json').is_file():
        try:
            local_whisper.load(str(local_whisper.model_path()))
            load_voice(VOICE_MODEL)
            voice = True
        except Exception:
            print('Local phone voice could not load. Text chat is available.', flush=True)
    app = create_app(origin, provider, voice=voice)
    try:
        has_credential = bool(app.store.credential())
    except Exception:
        has_credential = False
    if not has_credential:
        return startup_error(10, 'The enrolled owner credential is no longer available.')
    qt = None
    if not ctypes.windll.shell32.IsUserAnAdmin():
        try:
            from PySide6.QtWidgets import QApplication
            from cloud.laptop_screen import LaptopScreen, WindowsDesktop

            qt = QApplication([])
            qt.setQuitOnLastWindowClosed(False)
            if qt.platformName() == 'windows':
                from brain.research import default_researcher

                desktop = WindowsDesktop()
                app.screen_share = LaptopScreen(qt, desktop)
                app.website_opener = desktop.open_website
                app.website_researcher = default_researcher()
        except (ImportError, OSError):
            print('Attended laptop screen sharing could not load. Phone chat is available.', flush=True)
    try:
        http = PrivateHTTP(('127.0.0.1', PORT), app)
    except OSError:
        return startup_error(13, 'The local Phone Chat port could not be opened.')
    print(f'LYA phone chat: {origin}:{HTTPS_PORT}/', flush=True)
    try:
        if app.screen_share is None:
            http.serve_forever(poll_interval=.2)
        else:
            thread = Thread(target=http.serve_forever, kwargs={'poll_interval': .2}, daemon=True)
            thread.start()
            try:
                qt.exec()
            finally:
                app.screen_share.stop()
                http.shutdown()
    finally:
        http.server_close()


if __name__ == '__main__':
    raise SystemExit(main())
