"""LYA's body, everyday memory phrases and fast hearing, with fake people and temporary stores."""
import io
import json
import subprocess
import sys
from pathlib import Path
import tarfile
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

from cryptography.fernet import Fernet
from security import vault
vault._F = Fernet(Fernet.generate_key())
from audio import local_parakeet, voice
from brain.body import Body, prompt, reflex
from brain.spoken_memory import owner_note, parse
from brain.workflow import Brain
from cloud import mobile_local
from cloud.mobile import digest
from security.owner_push import binding
from security.policy import Session
from storage import store
from tools import setup_fast_hearing

ROOT = Path(__file__).resolve().parent
ORIGIN = 'https://device.example.ts.net'
DESK = Body('laptop', heard=True, speaks=True, ears=True, voice=True, eyes=True, memory=True, hands='volume')


def recording(seconds=1.0):
    output = io.BytesIO()
    with wave.open(output, 'wb') as sound:
        sound.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        sound.writeframes(bytes(round(seconds * 16000) * 2))
    return output.getvalue()


class BodyTests(unittest.TestCase):
    def test_hearing_questions_are_answered_from_the_channel(self):
        for text in ('Can you hear me?', 'can you here me', 'Hey LYA, can you hear me now?', 'Lya can you hear me',
                     'Are you hearing me?', 'Do you hear me', 'are you listening?', 'Can you listen to me, buddy?'):
            with self.subTest(text=text):
                self.assertEqual(reflex(text, DESK), 'Yes, I can hear you.')
        self.assertIn('typed', reflex('can you hear me', Body(ears=True)))
        self.assertIn('not connected', reflex('can you hear me', Body()))

    def test_ordinary_questions_still_reach_the_mind(self):
        for text in ('Can you hear me out on this plan?', 'What is a cochlea?', 'can you talk about physics',
                     'did you hear about the match', 'are you there yet in the book', 'hello', 'can you speak Tamil'):
            with self.subTest(text=text):
                self.assertIsNone(reflex(text, DESK))

    def test_prompt_names_only_connected_parts(self):
        full, bare = prompt(DESK), prompt(Body())
        self.assertIn('SPOKEN', full)
        self.assertIn('My ears are the laptop microphone', full)
        self.assertIn('TYPED', bare)
        self.assertIn('My ears are not connected', bare)
        self.assertNotIn('spoken aloud', bare)


class Fixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='lya-body-')
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name).resolve() / 'fake.enc'
        self.now = 2000000000.0
        self.owner = store.create_person('Fake Owner', 'admin', db_path=self.db)
        self.sent = []

    def model(self, messages):
        self.sent.append(messages)
        return 'Mock reply.'

    def brain(self, **session):
        values = dict(role='admin', person='Fake Owner', id='s', person_id=self.owner, verified_until=self.now + 900)
        return Brain(Session(**(values | session)), approve=lambda *request: True, client=self.model,
                     local_client=self.model, db_path=self.db, clock=lambda: self.now)


class SpokenMemoryTests(Fixture):
    def test_brain_answers_hearing_without_a_model_and_tells_the_model_it_heard(self):
        brain = self.brain()
        brain.body = DESK
        self.assertEqual(brain.respond('Can you hear me?').text, 'Yes, I can hear you.')
        self.assertEqual(self.sent, [])
        brain.respond('Explain gravity briefly')
        self.assertIn('Your ears heard it', self.sent[0][0]['content'])

    def test_everyday_save_recall_and_forget(self):
        brain = self.brain()
        self.assertIn('as a private note?', brain.respond(
            "Hey Lya, please remember that my sister's birthday is on the 14th of March.").text)
        saved = brain.respond('yes')
        self.assertEqual(saved.text, "I will remember until you ask me to forget it: my sister's birthday is on the 14th of March.")
        self.assertIn('14th of March', brain.respond("When is my sister's birthday?").text)
        self.assertIn('14th of March', brain.respond("What do you remember about my sister's birthday?").text)
        brain.respond("Remember that my sister's birthday is on the 14th of March")
        self.assertIn('already', brain.respond('yes').text)
        brain.respond("Remember that my sister's birthday is on the 2nd of May")
        other = brain.respond('yes').text
        self.assertIn('Nothing was changed', other)
        self.assertIn('Forgot 1', brain.respond("forget my sister's birthday").text)
        self.assertIn("don't have", brain.respond("What do you remember about my sister's birthday?").text)
        self.assertEqual((self.sent, brain.history), ([], []))

    def test_lifetimes_and_exact_commands_keep_their_meaning(self):
        self.assertEqual(parse('always remember that I like tea').retention, 'permanent')
        self.assertEqual(parse('remember my desk is number 4 forever').retention, 'permanent')
        self.assertEqual(parse('remember to buy milk').label, 'buy milk')
        for text in ('remember short color = blue', 'remember when we met', 'do you remember the moon landing?',
                     'remember permanent my door = red', 'what is memory', 'I remember that day'):
            with self.subTest(text=text):
                self.assertIsNone(parse(text))
        self.assertTrue(owner_note('remember short color = blue'))
        self.assertFalse(owner_note('Tell me about memory in animals'))

    def test_credentials_are_refused_and_strangers_are_blocked(self):
        brain = self.brain()
        for text in ('remember that my wifi password is fake-value', 'remember my pin is 0000',
                     'remember that my card is 0000 1111 2222 3333', 'remember my key is gsk_fake'):
            with self.subTest(text=text):
                self.assertIn('Nothing was saved', brain.respond(text).text)
        guest = self.brain(role='stranger', id='', person_id=None, verified_until=0.0)
        self.assertEqual(guest.respond('remember that my color is blue').route, 'blocked')
        self.assertEqual(store.recall(self.owner, db_path=self.db), [])
        self.assertEqual(self.sent, [])


class PhoneTests(Fixture):
    def setUp(self):
        super().setUp()
        self.passkey = dict(origin=ORIGIN, credential='fake-credential', user_handle='fake-handle',
                            person_id=self.owner, counter=0, backup_eligible=False)
        gate = patch('storage.store.get_owner_passkey', return_value=self.passkey)
        gate.start()
        self.addCleanup(gate.stop)
        self.app = mobile_local.create_app(ORIGIN, 'GROQ_API_KEY', self.db, voice=True)
        self.app.infer = lambda messages, cancelled: self.model(messages)
        self.app.speaker = None
        self.app.clock = self.app.owner_notes.clock = lambda: self.now
        self.token, self.count = 'a' * 43, 0
        self.app.sessions[digest(self.token)] = dict(
            until=self.now + 900, credential='fake-credential', stamp=binding(self.passkey), active=None,
            history=[], used=set(), owner_until=0)

    def ask(self, text, spoken=True):
        self.count += 1
        return self.app.chat(self.token, f'{self.count:032x}', text, spoken)['text']

    def test_phone_knows_it_heard_you(self):
        self.assertEqual(self.ask('Can you hear me?'), 'Yes, I can hear you.')
        self.assertIn('typed', self.ask('Can you hear me?', spoken=False))
        self.assertEqual(self.sent, [])
        self.ask('Tell me a joke')
        self.assertIn('My ears are the phone microphone', self.sent[0][0]['content'])

    def test_phone_project_opening_answers_locally_and_keeps_followup_context(self):
        opener = 'Hey Leah, I am working on a project, will you help me?'
        self.assertEqual(self.ask(opener), mobile_local.PROJECT_HELP)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.ask('Explain how to choose the project milestones.'), 'Mock reply.')
        self.assertIn(opener, [message['content'] for message in self.sent[-1]])

    def test_phone_notes_need_fresh_owner_and_never_reach_the_provider(self):
        session = self.app.sessions[digest(self.token)]
        self.assertIn('Verify owner', self.ask('Remember that my locker is number seven'))
        self.assertEqual(store.recall(self.owner, db_path=self.db), [])
        session['owner_until'] = self.now + 300
        self.assertIn('as a private note?', self.ask('Remember that my locker is number seven'))
        self.assertEqual(store.recall(self.owner, db_path=self.db), [])
        self.assertIn('I will remember', self.ask('yes'))
        self.assertIn('number seven', self.ask('What do you remember about my locker?'))
        self.assertIn('number seven', self.brain().respond('What do you remember about my locker?').text)
        self.assertNotIn('until', self.ask('Forget my locker note after Friday'))  # Needs laptop approval.
        self.assertIn('Nothing.', self.ask('What will you forget?'))
        self.ask('forget my locker')
        self.assertEqual(len(store.recall(self.owner, db_path=self.db)), 1)
        self.assertEqual((self.sent, session['history']), ([], []))
        self.ask('Tell me a joke')
        self.assertNotIn('seven', json.dumps(self.sent))
        self.now += 301
        self.assertIn('Verify owner', self.ask('What do you remember about my locker?'))

    def test_hosted_phone_module_never_loads_the_laptop_store(self):
        code = "import sys, cloud.mobile; print([m for m in ('brain.body', 'storage.store', 'security.vault') if m in sys.modules])"
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(done.stdout.strip(), '[]', done.stderr)

    def test_changed_owner_cannot_read_notes(self):
        self.assertRaises(PermissionError, self.app.owner_notes.respond, 'show memories', 'old', self.now + 9, None)


FAKE = '''import json, struct, sys, time
print(json.dumps({"id": 0}), flush=True)
source = sys.stdin.buffer
while len(head := source.read(8)) == 8:
    number, size = struct.unpack("<II", head)
    source.read(size)
    if size == 32002:
        sys.exit(3)
    if size == 32004:
        time.sleep(.4)
    print(json.dumps({"id": number, "text": "" if size == 32006 else " Hello %d " % size,
                      "confidence": -.9 if size == 32008 else -.05}), flush=True)
'''


class FastHearingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='lya-hearing-')
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        script = self.folder / 'fake_worker.py'
        script.write_text(FAKE)
        for item in (patch.object(local_parakeet, '__file__', str(script)),
                     patch.object(local_parakeet, 'available', return_value=True)):
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(local_parakeet.close)

    def test_reused_worker_uncertain_speech_and_recovery(self):
        self.assertEqual(local_parakeet.transcribe(recording()), 'Hello 32000')
        first = local_parakeet._worker
        for frames in (16003, 16004, 100):  # Empty text, low confidence, too short.
            with self.subTest(frames=frames), self.assertRaises(voice.RecognitionUncertain):
                local_parakeet.transcribe(recording(frames / 16000))
        self.assertIs(local_parakeet._worker, first)
        with self.assertRaises(RuntimeError):
            local_parakeet.transcribe(recording(16001 / 16000))
        self.assertEqual(local_parakeet.transcribe(recording()), 'Hello 32000')
        self.assertIsNot(local_parakeet._worker, first)

    def test_cancelled_answer_is_not_given_to_the_next_question(self):
        cancelled = threading.Event()
        threading.Timer(.1, cancelled.set).start()
        with self.assertRaises(InterruptedError):
            local_parakeet.transcribe(recording(16002 / 16000), cancelled)
        self.assertEqual(local_parakeet.transcribe(recording()), 'Hello 32000')

    def test_desktop_and_phone_use_it_when_selected(self):
        with patch.dict('os.environ', {'LYA_COMMAND_ASR': 'parakeet'}):
            self.assertEqual(voice.transcribe(recording()), 'Hello 32000')
        with patch.object(mobile_local, 'hearing', local_parakeet):
            self.assertTrue(mobile_local.load_hearing())
            self.assertEqual(mobile_local.transcribe(recording(), threading.Event()), 'Hello 32000')
            self.assertEqual(mobile_local.transcribe(recording(16003 / 16000), threading.Event()), '')

    def test_phone_falls_back_to_whisper(self):
        whisper = mobile_local.local_whisper
        with patch.object(mobile_local, 'hearing', None), patch.object(whisper, 'available', return_value=True), \
             patch.object(whisper, 'load') as load, patch('builtins.print'), \
             patch.object(local_parakeet, 'load', side_effect=RuntimeError('fake')):
            self.assertTrue(mobile_local.load_hearing())
            self.assertIs(mobile_local.hearing, whisper)
        load.assert_called_once()

    def test_setup_rejects_a_changed_model_file(self):
        archive, target = self.folder / 'm.tar.bz2', self.folder / 'model'
        with tarfile.open(archive, 'w:bz2') as bundle:
            for name in setup_fast_hearing.SHA256:
                info = tarfile.TarInfo(setup_fast_hearing.NAME + '/' + name)
                info.size = 4
                bundle.addfile(info, io.BytesIO(b'fake'))
        with self.assertRaises(RuntimeError):
            setup_fast_hearing.install(archive, target)
        self.assertEqual(list(target.iterdir()), [])
        import hashlib
        good = dict.fromkeys(setup_fast_hearing.SHA256, hashlib.sha256(b'fake').hexdigest())
        with patch.object(setup_fast_hearing, 'SHA256', good):
            setup_fast_hearing.install(archive, target)
        self.assertEqual({path.name for path in target.iterdir()}, set(good) | {'NOTICE.txt'})


if __name__ == '__main__':
    unittest.main()
