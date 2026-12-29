"""Laptop-hosted phone chat and local English voice using the owner passkey."""
import base64
import ctypes
from dataclasses import dataclass
import datetime
from functools import lru_cache, partial
import json
import os
import secrets
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock, Thread
import time

from audio import local_parakeet, local_whisper
from cloud.desktop_connections import CHAT, CHAT_CHOICE, PublicModel
from cloud.mobile import Connection, PrivateHTTP
from cloud.native_phone import NativePhone
from cloud.mobile_tts import as_wav, pcm_chunks, synthesize
from security import provider_credentials
from security.owner_push import binding
from security.passkeys import PrivateProxyNotReady, check_phone_proxy, phone_host
from storage import store

PORT = 8768
HTTPS_PORT = 8443
PROXY_RETRY_INTERVAL = 3
VOICE_MODEL = Path(__file__).resolve().parents[1] / 'models/voice/en_US-amy-medium.onnx'
TAMIL_VOICE_MODEL = VOICE_MODEL.with_name('ta_IN-rasa_female-medium.onnx')
PROJECT_HELP = 'Yes. What are you working on, and what would you like help with?'
PROJECT_OPENER = re.compile(
    r"(?:i(?:'m| am) working on (?:a|my) project (?:can|could|will|would) you help me"
    r"|(?:can|could|will|would) you help me with (?:a|my) project)"
)


class LaptopPhone(Connection):
    laptop_hosted = True

    def know_body(self, text, spoken, session):
        """Describe the parts connected to this phone turn for LYA's mind."""
        from brain.body import Body, NAME, prompt, reflex
        words = ' '.join(re.sub(r"[^\w' ]+", ' ', text.replace('’', "'").casefold()).split())
        opener = re.sub('^' + NAME.replace('[, ]+', ' +'), '', words)
        if PROJECT_OPENER.fullmatch(opener):
            core = session.get('core')
            if core is not None:
                core.waiting = core.advised = None  # A reply about a new project ends any open approval.
            return PROJECT_HELP, ''
        apps = self.owner_notes is not None and self.owner_notes.reach
        hands = [part for part, connected in (('your tasks and reminders', self.owner_notes is not None),
                                              ('opening apps and changing the volume on your laptop', apps),
                                              ('opening a public website on your laptop', self.website_opener)) if connected]
        body = Body('phone', heard=spoken, speaks=spoken and self.speaker is not None,
                    ears=self.transcriber is not None, voice=self.speaker is not None,
                    memory=self.owner_notes is not None,
                    hands=f"{', and '.join(hands)}, after you verify" if hands else '')
        known = reflex(text, body)
        if known:
            return known, ''  # A local answer does not use provider preferences or approved facts.
        return None, prompt(body) + self.know_owner()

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
    if os.environ.get('LYA_WHISPER_MODEL') and local_whisper.available():
        local_whisper.load(str(local_whisper.model_path()))
        hearing = local_whisper
        return True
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


_hearing_lock = Lock()
_hearing_pending = False


def transcribe(audio, cancelled):
    global _hearing_pending
    from audio.voice import RecognitionUncertain

    if cancelled.is_set():
        raise InterruptedError('Cancelled.')
    if _hearing_pending:
        with _hearing_lock:
            if _hearing_pending:
                if not load_hearing():
                    raise RuntimeError('Local hearing unavailable.')
                _hearing_pending = False
        if cancelled.is_set():
            raise InterruptedError('Cancelled.')
    try:
        if hearing is local_parakeet:
            return local_parakeet.transcribe(audio, cancelled)
        return local_whisper.transcribe(audio)
    except RecognitionUncertain:
        return ''  # The existing phone capture loop can listen again.


def speak(text, cancelled):
    tamil = TAMIL_VOICE_MODEL if TAMIL_VOICE_MODEL.is_file() else None
    return base64.b64encode(synthesize(text, model=VOICE_MODEL, tamil_model=tamil, cancelled=cancelled)).decode('ascii')


@lru_cache(maxsize=1)
def project_help_audio():
    """Render a fixed public reply during startup. Cache no conversation content."""
    return tuple(base64.b64encode(as_wav(pcm)).decode('ascii')
                 for pcm in pcm_chunks(PROJECT_HELP, model=VOICE_MODEL, first_limit=84))


def stream_speech(text, cancelled):
    if text == PROJECT_HELP:
        for audio in project_help_audio():
            if cancelled.is_set():
                raise InterruptedError('Cancelled.')
            yield audio
        return
    tamil = TAMIL_VOICE_MODEL if TAMIL_VOICE_MODEL.is_file() else None
    # Start playback with a smaller packet. Later chunks retain the normal phrasing limit.
    for pcm in pcm_chunks(text, model=VOICE_MODEL, tamil_model=tamil, cancelled=cancelled, first_limit=84):
        yield base64.b64encode(as_wav(pcm)).decode('ascii')


VERIFY = 'Choose Verify owner in Connection, then ask me again. Your notes stay on the laptop.'
ON_LAPTOP = 'Say that to LYA on the laptop. It needs your approval there.'
RINGS = ' It will ring on the laptop while LYA is open there, not on this phone.'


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
        self.reach = self.opener = None  # Set by main(): may the laptop's apps and volume be used from the phone now?

    def wants(self, text):
        from brain.librarian import command
        from brain.spoken_memory import owner_note
        from skills import registry
        if registry.find(text, self.clock(), self.skill_state):
            return True
        self.skill_state.clear()
        return bool(owner_note(text) or command(text))

    def plans(self, text):
        """True when LYA's planner reads all of these words as jobs from her list."""
        from brain import core
        return core.plan(text, self.clock()) is not None

    def brain(self, stamp, until, session=None, ask=None):
        """The desktop's memory and planning rules for one phone turn. `ask` is used only to rewrite an unusual order."""
        from security.policy import Session

        owner = store.get_owner_passkey(self.db_path)
        if not owner or binding(owner) != stamp:
            raise PermissionError('Owner changed.')
        person = store.get_person(owner['person_id'], db_path=self.db_path)
        if not person:
            raise PermissionError('Owner changed.')
        return self.joined(Session(person['role'], 'Owner', secrets.token_hex(16), owner['person_id'], until, stamp), session, ask)

    def joined(self, who, session, ask=None):
        from brain.workflow import Brain, ModelUnavailable

        def no_model(messages):
            raise RuntimeError('Saved notes never use a model.')

        def rewrite(messages):
            try:
                return ask(messages)
            except (InterruptedError, PermissionError):
                raise
            except Exception:  # Also when there is no `ask`.
                raise ModelUnavailable('The planner has no model just now.') from None

        # Session approval also covers taking back a note. Other separate approvals remain required.
        brain = Brain(who, approve=lambda action, text, owner: action == 'memory_write' and text.startswith('undo: '),
                      client=no_model, local_client=no_model, db_path=self.db_path, clock=self.clock, website_opener=self.opener)
        brain.ask_public_model = rewrite
        brain.skill_state = self.skill_state
        if session is not None:  # "Undo that" needs the earlier turns. They end with the phone session.
            brain.librarian = session.setdefault('librarian', brain.librarian)
            brain.core = session.setdefault('core', brain.core)
            brain.librarian.brain = brain.core.brain = brain
        brain.core.place, brain.core.reach = 'phone', self.reach
        return brain

    def respond(self, text, stamp, until, cancelled, session=None, ask=None):
        from brain.librarian import command
        if command(text).startswith('connect'):
            return ON_LAPTOP
        brain = self.brain(stamp, until, session, ask)
        before = brain.core.done
        answer = brain.respond(text, cancelled)
        rings = answer.route == 'reminders' and self.skill_state.get('id')  # Set only when one was just saved or moved.
        return answer.text + RINGS if rings else self.where_it_rings(answer.text, brain.core, before) if answer.route == 'core' else answer.text

    @staticmethod
    def where_it_rings(text, core, before):
        """Add that the laptop rings, if the planner saved or moved a reminder in this turn. A question stays last."""
        new = [step for entry in core.done if not any(entry is old for old in before) for step in entry['steps']]
        saved = any(step['name'] == 'reminder' and (step['undo'] or {}).keys() & {'added', 'moved'} for step in new)
        return text + RINGS if saved and not text.endswith('?') else text

    def order(self, brain, text, check, verified, check_project_commit=None):
        """Do what the planner understands. None means that the words are for another part of LYA."""
        from brain import project_memory

        core = brain.core
        project_scope = project_memory.resume_scope(text)
        if project_scope is not None or 'project_resume' in (core.waiting or {}):
            from brain import project_resume
            try:
                project_reply = project_resume.handle(brain, text, project_scope, check, check_project_commit,
                                                      verified=verified)
            except PermissionError:
                return VERIFY
            if project_reply:
                return project_reply[0]
        from brain import save_intent
        try:
            save_reply = save_intent.handle(brain, text, check, verified=verified,
                                            commit_check=check_project_commit)
        except PermissionError:
            return VERIFY
        if save_reply:
            return save_reply[0]
        before = core.done
        if verified:
            study_reply = core.study_turn(text, check, [])
            if study_reply:
                return self.where_it_rings(study_reply[0], core, before)
        elif core.waiting and 'study' in core.waiting:
            core.waiting = None
            return VERIFY
        waiting = core.waiting
        wanted = core.wants(text)
        if not wanted:
            return None
        kind, detail = wanted
        if not verified and kind != 'no' and not (kind == 'steps' and core.open_to_all(detail)):
            if kind in ('why', 'again', 'proof') and not detail and not core.done:
                return None  # "Why did you do that?" is about the talk.
            core.waiting = waiting
            return VERIFY
        try:
            reply = core.run(wanted, text, check, [])
        except PermissionError:
            if self.clock() >= brain.session.verified_until:
                raise
            return ON_LAPTOP
        except InterruptedError:
            raise
        except Exception:  # A busy or damaged store must not end the phone call.
            return 'I could not finish that just now. Please check it on the laptop.'
        return reply and self.where_it_rings(reply[0], core, before)

    def aside(self, text, session, check, about_owner=(), ask=None, *, check_project_commit=None):
        """Do the owner's orders and check their notes before the chat model answers, and save what is useful."""
        from brain import filing
        if filing.SECRET.search(text):
            core = session.get('core')
            if core and {'project_resume', 'natural_save'} & (core.waiting or {}).keys():
                core.waiting = None
            return Aside('That looks like a password or key, so I did not save it or send it to chat. '
                         'To keep it in Bitwarden, say "save a secret" to LYA on the laptop.')
        if self.clock() >= session['owner_until']:
            from security.policy import Session
            done = self.order(self.joined(Session(id='guest'), session), text, check, False)
            if done:
                return Aside(done)
            if filing.private_turn(text, datetime.date.fromtimestamp(self.clock())):
                return Aside(VERIFY)
            return self.unverified(text, session, about_owner)
        brain = self.brain(session['stamp'], session['owner_until'], session, ask)
        try:
            done = self.order(brain, text, check, True, check_project_commit)
            if done:
                return Aside(done)
            found = brain.look_up(text, check)
            if found and found.complete:
                return Aside(found.text)
            unusual = ask is not None and brain.may_ask_model(text)
            filed = None if unusual and brain.core.order(text) else brain.file(text, check)
            if filed and filed.local:
                return Aside(filed.text)
            if filing.private_turn(text, brain.librarian.today()):
                return Aside(filed.text if filed else 'That sounds private, so I kept it out of public chat.')
            if unusual and not found and not (filed and filed.new) and brain.core.unclear(text):
                done = self.rewritten(brain, text, check)
                if done:
                    return Aside(done)
        except PermissionError:
            return Aside(VERIFY)  # The approval ended during this turn.
        saved = bool(filed and filed.new)
        return Aside(before=found.text if found else '', after=filed.text if saved else '', saved=saved)

    @staticmethod
    def rewritten(brain, text, check):
        """An order in unusual words, after the chat model put it in LYA's own. She asks before any change."""
        from brain.workflow import ModelUnavailable
        try:
            reply = brain.core.translate(text, check, [])
        except ModelUnavailable:
            return None
        return reply and reply[0]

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
        if session.get('told') or not filing.worth_keeping(text, today):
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


def why_not(desktop):
    """Why the phone cannot use this laptop's apps and volume at this moment, or ''."""
    return '' if desktop.ready() else 'Your laptop is locked. Unlock Windows there first.'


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
            global _hearing_pending
            if local_whisper.available() or local_parakeet.available():
                _hearing_pending = True
                project_help_audio()  # Warm the voice with a reusable public prompt.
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
                app.website_opener = app.owner_notes.opener = desktop.open_website
                app.owner_notes.reach = partial(why_not, desktop)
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
