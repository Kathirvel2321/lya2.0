"""Laptop-hosted phone chat and local English voice using the owner passkey."""
import base64
import ctypes
from dataclasses import dataclass
import datetime
from functools import partial
import json
import secrets
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time

from audio import local_parakeet, local_whisper
from cloud.desktop_connections import CHAT, CHAT_CHOICE, PublicModel
from cloud.mobile import Connection, PrivateHTTP
from cloud.native_phone import NativePhone
from cloud.mobile_tts import as_wav, load_voice, pcm_chunks, synthesize
from security import provider_credentials
from security.owner_push import binding
from security.passkeys import PrivateProxyNotReady, check_phone_proxy, phone_host
from storage import store

PORT = 8768
HTTPS_PORT = 8443
PROXY_RETRY_INTERVAL = 3
VOICE_MODEL = Path(__file__).resolve().parents[1] / 'models/voice/en_US-amy-medium.onnx'


class LaptopPhone(Connection):
    laptop_hosted = True

    def know_body(self, text, spoken):
        """Describe the parts connected to this phone turn for LYA's mind."""
        from brain.body import Body, prompt, reflex
        body = Body('phone', heard=spoken, speaks=spoken and self.speaker is not None,
                    ears=self.transcriber is not None, voice=self.speaker is not None,
                    memory=self.owner_notes is not None,
                    hands='opening a public website on your laptop after you verify' if self.website_opener else '')
        return reflex(text, body), prompt(body) + self.know_owner()

    provider = ''  # The chat provider's name, as the owner's approvals record it.
    about_owner = ()

    def know_owner(self):
        """Add the facts the owner approved for this provider. Chat works without them."""
        from brain import about_me
        try:
            owner = store.get_owner_passkey(self.owner_notes.db_path)
            shared = about_me.facts(owner['person_id'], self.provider, db_path=self.owner_notes.db_path,
                                    now=self.owner_notes.clock())
        except Exception:
            shared = []
        if set(self.about_owner) - set(shared):
            for session in self.sessions.values():
                session['history'] = []  # A withdrawn fact must not return through old answers.
        self.about_owner = shared
        return about_me.prompt(shared)

    @staticmethod
    def lock_workstation():
        return bool(ctypes.windll.user32.LockWorkStation())


hearing = local_whisper  # Replaced at startup when the faster model is installed.


def load_hearing():
    """Prefer fast local hearing, then the earlier local model. Never the cloud."""
    global hearing
    if local_parakeet.available():
        try:
            local_parakeet.load()
            hearing = local_parakeet
            return True
        except Exception:
            print('Fast hearing could not load. Trying Whisper.', flush=True)
    if not local_whisper.available():
        return False
    local_whisper.load(str(local_whisper.model_path()))
    hearing = local_whisper
    return True


def transcribe(audio, cancelled):
    from audio.voice import RecognitionUncertain

    if cancelled.is_set():
        raise InterruptedError('Cancelled.')
    try:
        if hearing is local_parakeet:
            return local_parakeet.transcribe(audio, cancelled)
        return local_whisper.transcribe(audio)
    except RecognitionUncertain:
        return ''  # The existing phone capture loop can listen again.


def speak(text, cancelled):
    return base64.b64encode(synthesize(text, model=VOICE_MODEL, cancelled=cancelled)).decode('ascii')


def stream_speech(text, cancelled):
    for pcm in pcm_chunks(text, model=VOICE_MODEL, cancelled=cancelled):
        yield base64.b64encode(as_wav(pcm)).decode('ascii')


VERIFY = 'Choose Verify owner in Connection, then ask me again. Your notes stay on the laptop.'


@dataclass
class Aside:
    """What LYA's own notes add to one phone turn. None of it is sent to the chat model."""
    answer: str = ''  # A complete answer. No model is asked.
    before: str = ''  # A matching note, shown above the model's answer.
    after: str = ''   # What was saved, shown below it.
    saved: bool = False


class OwnerNotes:
    """Saved notes for the phone, in the same encrypted store as the desktop.

    Notes are read and written only after a fresh Verify owner. No model is
    attached, so a note cannot reach the chat provider.
    """
    def __init__(self, db_path=None, clock=time.time):
        self.db_path, self.clock = db_path, clock
        self.skill_state = {}  # A skill's open question, such as "When should I remind you?".

    def wants(self, text):
        from brain.librarian import command
        from brain.spoken_memory import owner_note
        from skills import registry
        if registry.find(text, self.clock(), self.skill_state):
            return True
        self.skill_state.clear()
        return bool(owner_note(text) or command(text))

    def brain(self, stamp, until, session=None):
        """The desktop's memory rules for one phone turn, without a model."""
        from brain.workflow import Brain
        from security.policy import Session

        def no_model(messages):
            raise RuntimeError('Saved notes never use a model.')

        owner = store.get_owner_passkey(self.db_path)
        if not owner or binding(owner) != stamp:
            raise PermissionError('Owner changed.')
        person = store.get_person(owner['person_id'], db_path=self.db_path)
        if not person:
            raise PermissionError('Owner changed.')
        brain = Brain(Session(person['role'], 'Owner', secrets.token_hex(16), owner['person_id'], until, stamp),
                      approve=lambda *request: False, client=no_model, local_client=no_model,
                      db_path=self.db_path, clock=self.clock)
        brain.skill_state = self.skill_state
        if session is not None:  # "Undo that" needs the earlier turns. They end with the phone session.
            brain.librarian = session.setdefault('librarian', brain.librarian)
            brain.core = session.setdefault('core', brain.core)
            brain.librarian.brain = brain.core.brain = brain
        brain.core.place = 'phone'
        return brain

    def respond(self, text, stamp, until, cancelled, session=None):
        from brain.librarian import command
        if command(text).startswith('connect'):
            return 'Say that to LYA on the laptop. It needs your approval there.'
        answer = self.brain(stamp, until, session).respond(text, cancelled)
        rings = answer.route == 'reminders' and self.skill_state.get('id')  # Set only when one was just saved or moved.
        return answer.text + (' It will ring on the laptop while LYA is open there, not on this phone.' if rings else '')

    def aside(self, text, session, check, about_owner=()):
        """Check the owner's notes before the chat model answers, and save what is useful."""
        from brain import filing
        if filing.SECRET.search(text):
            return Aside('That looks like a password or key, so I did not save it or send it to chat. '
                         'To keep it in Bitwarden, say "save a secret" to LYA on the laptop.')
        if self.clock() >= session['owner_until']:
            return self.unverified(text, session, about_owner)
        brain = self.brain(session['stamp'], session['owner_until'], session)
        try:
            found = brain.look_up(text, check)
            if found and found.complete:
                return Aside(found.text)
            filed = brain.file(text, check)
        except PermissionError:
            return Aside(VERIFY)  # The approval ended during this turn.
        if filed and filed.local:
            return Aside(filed.text)
        saved = bool(filed and filed.new)
        return Aside(before=found.text if found else '', after=filed.text if saved else '', saved=saved)

    def unverified(self, text, session, about_owner):
        """Say what is missing, without opening any note."""
        from brain import filing
        from storage import places
        asked = filing.question(text)
        if asked:
            # The model may answer from facts the owner approved for it. It must not guess the others.
            approved = any(asked.words & set(filing.words_of(fact)) for fact in about_owner)
            return Aside(VERIFY if asked.recall and (asked.words or asked.kind) and not approved else '')
        today = datetime.date.fromtimestamp(self.clock())
        if session.get('told') or not filing.sort(text, today, (), 'any'):
            return Aside()
        try:
            on = places.choices(self.db_path).get('automatic') != 'off'
        except Exception:
            on = False
        session['told'] = True  # Once in each phone session is enough.
        return Aside(after='I did not save that. Choose Verify owner in Connection if you want me to keep such things.' if on else '')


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
    config = check_phone_proxy(origin)
    mapping = f'{host}:{HTTPS_PORT}'
    tcp = (config.get('TCP') or {}).get(str(HTTPS_PORT))
    proxy = (config.get('Web') or {}).get(mapping, {}).get('Handlers', {}).get('/', {}).get('Proxy')
    if (config.get('AllowFunnel') or {}).get(mapping):
        raise PermissionError('Phone Chat mapping is public.')
    if tcp is None or proxy is None:
        raise PrivateProxyNotReady('The private Phone Chat mapping is not ready.')
    if tcp.get('HTTPS') is not True or proxy != f'http://127.0.0.1:{PORT}':
        raise PermissionError('Phone Chat must use the private HTTPS loopback mapping.')


def wait_for_chat_proxy(origin):
    while True:
        try:
            check_chat_proxy(origin)
            return
        except (PrivateProxyNotReady, subprocess.SubprocessError, json.JSONDecodeError):
            # Stay ready for Wi-Fi or Tailscale to reconnect after Windows sign-in.
            time.sleep(PROXY_RETRY_INTERVAL)


def create_app(origin, provider, db_path=None, *, voice=False):
    phone_host(origin)
    if provider not in CHAT:
        raise ValueError('Choose a public chat provider in LYA Connections first.')
    model = PublicModel(provider)

    def infer(messages, cancelled):
        if cancelled.is_set():
            raise InterruptedError('Cancelled.')
        return model.invoke(messages, task='general', sensitivity='public')

    app = LaptopPhone(f'{origin}:{HTTPS_PORT}', ExistingOwner(origin, db_path), infer,
                      transcribe=transcribe if voice else None, speak=speak if voice else None)
    app.native_phone = NativePhone(app)
    app.owner_notes = OwnerNotes(db_path)
    app.provider = CHAT[provider][0]
    if voice:
        app.stream_speaker = stream_speech
    return app


def startup_error(code, message):
    print(f'LYA Phone Chat: {message}', file=sys.stderr, flush=True)
    return code  # Task Scheduler records this even when pythonw has no console.


def private_video_factory():
    """Enable the optional transport only when its runtime and a tailnet IP exist."""
    try:
        from cloud.screen_video import ScreenVideo, tailnet_address

        result = subprocess.run(['tailscale', 'ip', '-4'], capture_output=True, check=True,
                                timeout=3, text=True,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        address = result.stdout.strip()
    except (ImportError, OSError, subprocess.SubprocessError):
        return None
    return partial(ScreenVideo, address) if tailnet_address(address) else None


def main():
    try:
        owner = store.get_owner_passkey()
        origin = owner.get('origin') if owner else None
        phone_host(origin)
    except Exception:
        return startup_error(10, 'The enrolled private owner gate could not be read.')
    try:
        wait_for_chat_proxy(origin)
    except OSError:
        return startup_error(11, 'The Tailscale executable or private route configuration could not be used.')
    provider = provider_credentials.read(CHAT_CHOICE)
    if provider not in CHAT:
        return startup_error(12, 'Choose a public chat provider in LYA Connections first.')
    voice = False
    if VOICE_MODEL.is_file() and VOICE_MODEL.with_suffix('.onnx.json').is_file():
        try:
            if load_hearing():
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
                app.screen_share = LaptopScreen(qt, desktop, video_factory=private_video_factory(),
                                                direct_store=provider_credentials)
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
