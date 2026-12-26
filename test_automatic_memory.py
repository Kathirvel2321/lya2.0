"""LYA files things by herself and checks them before answering. Fake people, folders, Notion and Backblaze."""
import base64
import contextlib
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from cryptography.fernet import Fernet

from test_body_memory_hearing import ORIGIN, Fixture
from brain import about_me, filing, librarian, notes, obsidian
from brain.workflow import ModelUnavailable
from cloud import mobile_local
from cloud.mobile import digest
from security import vault
from security.owner_push import binding
from security.policy import Session
from storage import backup, offsite, places, store
from tools import connect_storage

PAGE = 'a' * 32
PHRASE = 'invented passphrase for tests only'


class FakeNotion:
    """The four Notion requests LYA uses, in the shapes of the official client's types."""
    def __init__(self):
        self.blocks, self.calls, self.down = [], [], False

    def __call__(self, method, path, body=None):
        self.calls.append(method)
        if self.down:
            raise TimeoutError
        if method == 'PATCH':
            assert path == f'blocks/{PAGE}/children'
            block = body['children'][0]
            text = block['bulleted_list_item']['rich_text'][0]['text']['content']
            self.blocks.append((f'{len(self.calls):032x}', text))
            return {'object': 'list', 'results': [{'object': 'block', 'id': self.blocks[-1][0]}], 'has_more': False}
        if method == 'DELETE':
            self.blocks = [row for row in self.blocks if row[0] != path.split('/')[1]]
            return {}
        start = int(path.partition('start_cursor=')[2] or 0)
        page = self.blocks[start:start + 100]
        return {'results': [{'id': key, 'type': 'bulleted_list_item', 'bulleted_list_item': {'rich_text': [{'plain_text': text}]}}
                            for key, text in page],
                'has_more': len(self.blocks) > start + 100, 'next_cursor': str(start + 100)}

    def lines(self):
        return [text for _, text in self.blocks]


class FakeBucket(offsite.Bucket):
    """A Backblaze bucket in memory. Everything above the HTTPS request is the real code."""
    files, kind, buckets = {}, 'allPrivate', [{'id': 'b1234567', 'name': 'lya-test-bucket'}]
    can = ['listBuckets', 'listFiles', 'readFiles', 'writeFiles', 'deleteFiles']

    def request(self, method, url, *, limit=65536, missing=False, headers=None, data=None, metadata=None):
        self.check()
        path = urlsplit(url).path
        if path.endswith('b2_authorize_account'):
            if base64.b64decode(headers['Authorization'][6:]) != b'0051234567890ab:fake-key':
                raise ValueError('B2 request refused; remote details withheld.')
            reply = {'accountId': 'acc', 'authorizationToken': 'tok', 'apiInfo': {'storageApi': {
                'apiUrl': 'https://api005.backblazeb2.com', 'downloadUrl': 'https://f005.backblazeb2.com',
                'allowed': {'buckets': self.buckets, 'capabilities': self.can, 'namePrefix': None}}}}
        elif path.endswith('b2_list_buckets'):
            reply = {'buckets': [{'bucketId': 'b1234567', 'bucketName': 'lya-test-bucket', 'bucketType': self.kind}]}
        elif path.endswith('b2_get_upload_url'):
            reply = {'bucketId': 'b1234567', 'authorizationToken': 'up',
                     'uploadUrl': 'https://pod-005-1000-00.backblaze.com/b2api/v4/b2_upload_file/b1234567/c001'}
        elif 'b2_upload_file' in path:
            name = unquote(headers['X-Bz-File-Name'])
            assert hashlib.sha1(data).hexdigest() == headers['X-Bz-Content-Sha1']
            self.files[name] = data
            reply = {'bucketId': 'b1234567', 'fileName': name, 'contentLength': len(data),
                     'contentSha1': headers['X-Bz-Content-Sha1'], 'serverSideEncryption': {'algorithm': 'AES256', 'mode': 'SSE-B2'}}
        elif path.endswith('b2_list_file_names'):
            reply = {'files': [{'fileName': name, 'contentLength': len(blob)} for name, blob in sorted(self.files.items())],
                     'nextFileName': None}
        else:
            return self.files.get(unquote(path).split('/', 3)[3])
        return json.dumps(reply).encode()


class Home(Fixture):
    """A phone-verified owner with an empty Obsidian folder."""
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(prefix='lya-vault-')
        self.addCleanup(folder.cleanup)
        self.vault = Path(folder.name).resolve() / 'LYA Knowledge'
        self.vault.mkdir()
        self.passkey = dict(origin=ORIGIN, credential='fake', user_handle='fake', person_id=self.owner, counter=0, backup_eligible=False)
        self.keys = {}
        for change in (patch('storage.store.get_owner_passkey', return_value=self.passkey),
                       patch.dict(os.environ, LYA_OBSIDIAN_VAULT=str(self.vault), LYA_PROJECT_MEMORY_AUTO='0'),
                       patch('storage.places.key', lambda name: self.keys.get(name, ''))):
            change.start()
            self.addCleanup(change.stop)
        self.asked = []
        self.lya = self.owner_brain()

    def owner_brain(self, **session):
        brain = self.brain(owner_binding=binding(self.passkey), verified_until=self.now + 10 * 86400, **session)
        brain.approve = lambda action, text, who: self.asked.append(action) or True
        return brain

    def say(self, text):
        return self.lya.respond(text)

    def obsidian(self):
        return {path.relative_to(self.vault).as_posix(): path.read_text(encoding='utf-8') for path in self.vault.rglob('*.md')}

    def locked(self):
        return [row['value'] for row in notes.everyday(self.owner, db_path=self.db, now=self.now)]

    def connect_notion(self):
        self.page, self.keys['NOTION_TOKEN'] = FakeNotion(), 'ntn_fake_token'
        change = patch.object(places.NotionPage, '_send', lambda page, *request: self.page(*request))
        change.start()
        self.addCleanup(change.stop)
        places.choose('notion', {'page': PAGE, 'on': False}, self.db)
        self.lya.librarian.clear()
        return self.say('connect Notion')

    def day(self, ahead=0):
        return datetime.date.fromtimestamp(self.now) + datetime.timedelta(days=ahead)


class FilingTests(Home):
    def test_mixed_private_turn_stays_local_even_with_filing_off(self):
        for enabled in ('on', 'off'):
            with self.subTest(enabled=enabled):
                places.choose('automatic', enabled, self.db)
                self.lya.librarian.clear()
                self.sent.clear()
                self.say('My sister is pregnant. Explain how a pendulum works.')
                self.assertEqual(self.sent, [])
                self.say('Explain gravity briefly')
                self.assertTrue(self.sent)
                self.assertNotIn('pregnant', str(self.sent))


    def test_each_kind_goes_to_its_own_place_without_a_command(self):
        self.assertIn('Notion is connected', self.connect_notion().text)
        answer = self.say('We decided to use zorblat motors for my robot arm project')
        self.assertEqual(answer.route, 'model')  # Ordinary conversation goes on.
        self.assertTrue(answer.text.startswith('Mock reply.'))
        self.assertIn('Saved in Obsidian, under Robot arm. Say "undo that"', answer.text)
        self.assertNotIn('undo that', self.say('The next step is to test the quibble gripper').text)
        self.say('The fix was to update the flumbox driver')
        self.say('I have an idea, the robot could water the plants')
        self.say('I need to buy zinc solder')
        self.say('I have an exam tomorrow')
        stamp = self.day().isoformat()
        self.assertEqual(self.obsidian(), {'Projects/Robot arm.md': f'# Robot arm\n\n{stamp} | Decision | We decided to use zorblat motors for my '
                                           f'robot arm project\n{stamp} | Next step | The next step is to test the quibble gripper\n'
                                           f'{stamp} | Fix | The fix was to update the flumbox driver\n'})
        self.assertEqual(self.page.lines(), [f'{stamp} | Idea | I have an idea, the robot could water the plants',
                                             f'{stamp} | List | I need to buy zinc solder'])
        self.assertEqual(self.locked(), [f'I have an exam tomorrow ({self.day(1).day} {self.day(1):%B})'])
        self.assertEqual(self.asked, ['memory_share'])  # Only connecting Notion needed the phone.

    def test_private_facts_and_passwords_never_reach_chat_obsidian_or_notion(self):
        self.connect_notion()
        for text in ('My mother has zorblatitis and takes insulin', "I decided to lend my sister's flumbox money", 'My salary is 47000 rupees'):
            answer = self.say(text)
            self.assertEqual(answer.route, 'filing')
            self.assertIn('Kept only on the laptop', answer.text)
        for text in ('My wifi password is quibble99', 'the pin for my card is 4421', 'my key is gsk_zorblat1234567890'):
            answer = self.say(text)
            self.assertEqual(answer.route, 'filing')
            self.assertIn('Bitwarden', answer.text)
        self.assertEqual((self.sent, self.obsidian(), self.page.blocks), ([], {}, []))
        self.assertEqual(len(self.locked()), 3)
        self.assertNotRegex(str(self.locked()) + str(self.lya.librarian.saved), 'quibble99|4421|gsk_')

    def test_ordinary_talk_private_mode_and_other_people_save_nothing(self):
        for text in ('What is gravity?', 'I am tired', 'Tell me a joke', 'That is not what I asked', 'My mic is not working'):
            self.assertEqual(self.say(text).text, 'Mock reply.')
        self.say('private: my exam is tomorrow')
        self.say('private mode')
        self.say('We decided to use zorblat motors')
        self.lya = self.brain()  # The owner, but not verified by phone.
        self.assertEqual(self.say('We decided to use zorblat motors').text, 'Mock reply.')
        self.lya = self.brain(role='stranger', person_id=None, person='guest', verified_until=0)
        self.say('My exam is tomorrow')
        self.assertEqual((self.obsidian(), self.locked()), ({}, []))

    def test_casual_talk_is_not_saved_and_private_talk_stays_off_chat(self):
        for text in ('i saw a squirrel in the garden', 'i finished my homework and opened youtube to relax', 'the volume on my phone is broken',
                     'a boy on the bus was singing loudly', 'the power went off when i was cooking'):
            self.assertEqual(self.say(text).text, 'Mock reply.', text)
        self.sent.clear()
        for text in ('my friend laughed at my quibble haircut', 'my mother told me to add zorblat to the list', 'my brother failed the flumbox again'):
            answer = self.say(text)
            self.assertEqual((answer.route, 'did not send it to chat' in answer.text), ('filing', True), text)
        self.say('Tell me a joke')
        self.assertNotRegex(str(self.sent), 'quibble|zorblat|flumbox')  # Not later either, as history.
        self.assertEqual((self.obsidian(), self.locked()), ({}, []))
        self.assertIn('have not saved anything', self.say('undo that').text)
        self.say('remember that my brother failed the flumbox again')
        self.say('yes')
        self.assertIn('flumbox', str(self.locked()))  # Asking for it always works.

    def test_events_that_stay_true_are_still_saved(self):
        for text in ('i sold my old bike to karthik', 'i paid the electricity bill', 'i kept the spare key under the blue pot', 'my teacher said the exam covers chapters 1 to 5'):
            before = len(self.locked())
            self.say(text)
            self.assertEqual(len(self.locked()), before + 1, text)
        self.say('i saw a dog in the park. i submitted my assignment yesterday')
        self.assertEqual((len(self.locked()), 'park' in str(self.locked()), 'assignment' in str(self.locked())), (5, False, True))

    def test_undo_update_and_where(self):
        self.say('My exam is tomorrow')
        self.assertIn('Updated in your locked notes. Before, it was: My exam is tomorrow', self.say('My exam is on 2 June').text)
        self.assertEqual(self.locked(), ['My exam is on 2 June'])
        self.assertIn('is in your locked notes', self.say('where did you save that?').text)
        self.assertIn('Undone', self.say('undo that').text)
        self.assertEqual(self.locked()[0][:19], 'My exam is tomorrow')
        self.say('undo that')
        self.assertEqual(self.locked(), [])
        self.assertIn('have not saved anything', self.say('undo that').text)
        (self.vault / 'Projects').mkdir()
        mine = self.vault / 'Projects' / 'Robot arm.md'
        mine.write_bytes(b'# Robot arm\r\n\r\nMy own words.\r\n')
        self.say('We decided to use zorblat motors for the robot arm')
        self.assertIn(b'My own words.\r\n' + self.day().isoformat().encode(), mine.read_bytes())
        self.say('undo that')
        self.assertEqual(mine.read_bytes(), b'# Robot arm\r\n\r\nMy own words.\r\n')
        self.say('I learned that flumboxes need grease')
        self.assertEqual(sorted(self.obsidian()), ['Learned/Learned.md', 'Projects/Robot arm.md'])
        self.say('undo that')
        self.assertEqual(list(self.obsidian()), ['Projects/Robot arm.md'])

    def test_same_label_with_another_meaning_keeps_both(self):
        self.say('My college is near the zorblat bridge')
        self.say('My college has a good library')
        self.say('I live in Zorblatville')
        self.assertIn('Before, it was: I live in Zorblatville', self.say('I live in Quibbleton').text)
        self.assertEqual(sorted(self.locked()), ['I live in Quibbleton', 'My college has a good library', 'My college is near the zorblat bridge'])
        self.assertEqual(self.say('I live in Quibbleton').text, 'Mock reply.')  # Nothing new, so nothing is said.

    def test_switch_places_and_status(self):
        self.assertIn('stopped saving', self.say('stop saving automatically').text)
        self.assertEqual(self.say('We decided to use zorblat motors').text, 'Mock reply.')
        self.assertIn('did not send it to chat', self.say('my wifi password is quibble99').text)
        self.assertNotIn('quibble99', str(self.sent))
        self.lya = self.owner_brain()  # The choice survives a restart.
        self.assertIn('Automatic saving is off', self.say('where do you keep my data?').text)
        self.say('start saving automatically')
        self.assertIn('Saved in Obsidian, under Decisions', self.say('We decided to use zorblat motors').text)
        self.assertNotIn('off', self.say('where do you keep my data?').text)

    def test_failures_fall_back_and_never_stop_the_conversation(self):
        self.connect_notion()
        self.page.down = True
        self.assertIn('Notion did not answer. Saved in Obsidian, under Ideas.', self.say('I have an idea, the robot could dance').text)
        with patch.dict(os.environ, LYA_OBSIDIAN_VAULT=''):
            self.assertIn('Saved in your locked notes', self.say('We decided to use zorblat motors').text)
        with patch.object(librarian.Librarian, 'file', side_effect=RuntimeError):
            self.assertEqual(self.say('We decided to use quibble motors').text, 'Mock reply.\n\nI could not save that just now.')

        def offline(messages):
            raise ModelUnavailable('Chat is offline.')
        self.lya.client = offline
        answer = self.say('We decided to use flumbox motors')
        self.assertEqual((answer.route, answer.text), ('offline', 'Saved in Obsidian, under Decisions.\n\nChat is offline.'))

    def test_project_memory_no_longer_asks_which_project(self):
        with patch.dict(os.environ, LYA_PROJECT_MEMORY_AUTO='1'):
            self.assertIn('Saved in Obsidian, under Decisions', self.say('We decided to use zorblat motors').text)
            self.say("Let's work on robot-arm")
            self.assertIn('Recorded under robot-arm as note', self.say('We decided to use quibble gears').text)
            self.say('The next step is to oil the gears')
            self.say('We finished the next step')
        text = self.obsidian()['Projects/Robot arm.md']
        self.assertIn('| Decision | use quibble gears', text)
        self.assertIn('| Next step | Completed: ', text)


class AnswerTests(Home):
    def test_saved_answer_comes_first_and_stays_on_the_laptop(self):
        for text in ('We decided to use zorblat motors for my robot arm project', 'My dentist appointment is tomorrow',
                     'I found out that flumbox batteries drain in rain', 'I want to build a quibble drone'):
            self.say(text)
        self.sent.clear()
        for question, part in (('What did we decide about the robot arm motors?', 'zorblat motors'),
                               ('When is my dentist appointment?', f'tomorrow ({self.day(1).day} {self.day(1):%B})'),
                               ('What did I learn about batteries?', 'drain in rain'), ('What are my plans?', 'quibble drone'),
                               ('lya why did we choose zorblat motors', 'zorblat motors')):
            answer = self.say(question)
            self.assertIn(part, answer.text, question)
        self.assertEqual(self.sent, [])
        self.now += 2 * 86400  # The real date was saved with "tomorrow", so it is still true.
        self.assertIn(f'{self.day(-1).day} {self.day(-1):%B}', self.say('When is my dentist appointment?').text)

    def test_general_question_gets_both_and_the_note_is_not_sent(self):
        self.say('The fix was to grease the flumbox headset')
        self.lya.clear_temporary()  # A new conversation: the first message itself was ordinary chat.
        self.sent.clear()
        answer = self.say('How do I fix a flumbox headset?')
        self.assertEqual(answer.route, 'model')
        self.assertTrue(answer.text.startswith('Your notes say: The fix was to grease the flumbox headset (Obsidian, Fixes, '))
        self.assertTrue(answer.text.endswith('Mock reply.'))
        self.assertNotIn('grease', str(self.sent))
        self.say('Tell me more')
        self.assertNotIn('grease', str(self.sent))  # Nor later, as history.
        self.assertEqual(self.say('What is a headset?').text, 'Mock reply.')  # One shared word is not enough.

    def test_missing_note_is_admitted_instead_of_guessed(self):
        for question in ('What did we decide about the flumbox?', 'What are my ideas?', 'Where did I keep my zorblat?'):
            answer = self.say(question)
            self.assertIn("I don't have that saved. I looked in your locked notes and Obsidian", answer.text)
        self.assertEqual(self.sent, [])
        for question in ('How can I improve my English?', 'What should I eat?', 'Did we land on the moon?'):
            self.assertEqual(self.say(question).text, 'Mock reply.', question)

    def test_notion_and_owner_written_obsidian_notes_answer_too(self):
        (self.vault / 'Projects').mkdir()
        (self.vault / 'Projects' / 'Weather station.md').write_text('# Weather station\n\nThe zorblat sensor sits on pin 4.\nNext step: buy a mast\n')
        self.assertIn('pin 4 (Obsidian, Weather station)', self.say('Where did we put the zorblat sensor?').text)
        self.assertIn('buy a mast', self.say("What's my next step on the weather station?").text)
        self.connect_notion()
        self.say('I have an idea, the station could tweet the quibble index')
        self.lya.librarian.clear()  # As after a restart.
        self.assertIn('quibble index (Notion, ', self.say('What are my ideas?').text)
        reads = self.page.calls.count('GET')
        self.say('What are my ideas?')
        self.assertEqual(self.page.calls.count('GET'), reads)  # Read from memory for ten minutes.
        self.page.down = True
        self.lya.librarian.clear()
        self.assertIn('but not Notion', self.say('What are my ideas?').text)
        self.say('private mode')
        calls = len(self.page.calls)
        self.say('What are my ideas?')
        self.assertEqual(len(self.page.calls), calls)

    def test_spoken_sentences_without_punctuation(self):
        for text, place in (('hey lya we decided to use servo motors for my robot arm project', 'Robot arm'),
                            ('i have an idea the robot could water the plants', 'Ideas'), ('i moved my robot arm to the lab', 'Robot arm')):
            self.assertIn(f'Saved in Obsidian, under {place}', self.say(text).text, text)
        self.say('i am studying robotics')
        self.say('remember that my locker is 27')
        self.say('yes')
        self.sent.clear()
        for question, part in (('what did we decide about the robot arm', 'servo motors'), ('what am i studying', 'studying robotics'),
                               ('what is my locker number', '27'), ('where is the robot arm', 'lab'), ('any ideas for the robot', 'water the plants'),
                               ('whats the next step for the robot arm', "don't have that saved"), ('when does my train leave', "don't have that saved")):
            answer = self.say(question)
            self.assertIn(part, answer.text, question)
            self.assertNotIn('Mock reply', answer.text, question)
        self.assertEqual(self.sent, [])
        self.assertIn('Mock reply', self.say('what is a robot arm').text)
        self.assertIn('Mock reply', self.say('how does a robot arm work').text)

    def test_newest_status_and_lock(self):
        self.say('I finished the wiring of my robot arm project')
        self.now += 86400
        self.say('The robot arm is almost done')
        text = self.say('What is the status of my robot arm?').text
        self.assertIn('almost done', text)
        self.assertNotIn('wiring', text)
        self.lya.clear_temporary()
        self.assertEqual((self.lya.librarian.saved, self.lya.librarian.files, self.lya.librarian.project), ([], {}, ''))
        self.lya = self.brain(role='stranger', person_id=None, person='guest', verified_until=0)
        self.assertNotIn('almost done', self.say('What is the status of my robot arm?').text)


class ObsidianFileTests(Home):
    def test_names_sizes_links_and_repeats(self):
        add = lambda title, text: obsidian.add_line('Projects', title, 'Fix', text, '2033-05-18', lambda: None)
        self.assertEqual(add('../../evil: name?', 'a')[0], 'Projects/Evil name.md')
        self.assertEqual(add('con', 'a')[0], 'Projects/Note con.md')
        self.assertEqual(add('EVIL NAME', 'A')[:2], ('Projects/Evil name.md', ''))
        for number in range(260):
            place = add('Long', f'{number} ' + 'x' * 300)[0]
        self.assertEqual(place, 'Projects/Long 2.md')
        self.assertLessEqual(max(path.stat().st_size for path in self.vault.rglob('*.md')), obsidian.MAX_NOTE_BYTES)
        outside = self.vault.parent / 'outside.md'
        outside.write_text('mine')
        linked = self.vault / 'Projects' / 'Linked.md'
        try:
            linked.symlink_to(outside)
        except OSError as error:
            if getattr(error, 'winerror', None) != 1314:
                raise
            # Windows can deny link creation. Exercise the same file-type gate
            # with synthetic lstat metadata without changing Windows privileges.
            linked.write_text('fake link')
            lstat = Path.lstat

            def report_link(path):
                metadata = lstat(path)
                if path == linked:
                    return os.stat_result((stat.S_IFLNK, *list(metadata)[1:]))
                return metadata

            with patch.object(Path, 'lstat', report_link), self.assertRaises(ValueError):
                add('Linked', 'a')
            self.assertEqual(linked.read_text(), 'fake link')
        else:
            with self.assertRaises(ValueError):
                add('Linked', 'a')
        self.assertEqual(outside.read_text(), 'mine')
        self.assertEqual(outside.read_text(), 'mine')
        self.assertFalse(obsidian.remove_line('../outside.md', 'mine', True, lambda: None))


class BackblazeTests(Home):
    def setUp(self):
        super().setUp()
        FakeBucket.files, FakeBucket.kind = {}, 'allPrivate'
        self.usb = self.vault.parent / 'usb'
        self.usb.mkdir()
        self.keys['BACKBLAZE_KEY'] = 'fake-key'

    def connect(self):
        self.say('We decided to use zorblat motors for my robot arm project')
        self.say('My exam is tomorrow')
        places.choose('backblaze', {'key_id': '0051234567890ab', 'bucket': 'lya-test-bucket', 'on': False}, self.db)
        self.lya.librarian.clear()
        self.assertIn('First say "daily backup"', self.say('connect Backblaze').text)
        backup.enable(self.usb, PHRASE, get_session=lambda: self.lya.session, db_path=self.db, approve=lambda *request: True,
                      clock=lambda: self.now)
        self.assertIn('Backblaze is connected', self.say('connect Backblaze').text)
        self.assertEqual(self.asked[-1], 'memory_backup')

    def run_due(self):
        return offsite.run_due(self.db, clock=lambda: self.now, connect=FakeBucket)

    def test_upload_completion_preserves_new_destination_choices(self):
        original = dict(on=True, key_id='0051234567890ab', person=self.owner)
        for updated in (dict(original, on=False), dict(original, key_id='replacement'), None):
            with self.subTest(updated=updated):
                places.choose('backblaze', original, self.db)

                def finish(*args):
                    places.choose('backblaze', updated, self.db)
                    return {'notes': 1}

                with patch.object(offsite, 'save', side_effect=finish):
                    self.run_due()
                self.assertEqual(places.choices(self.db).get('backblaze'), updated)

    def test_reminders_and_routines_travel_with_the_notes(self):
        self.connect()
        self.say('remind me every day at 8 am to drink zorblat water')
        self.say('when I say zorblat mode, open Chrome'), self.say('yes')
        self.assertEqual({key: value for key, value in self.run_due().items() if key != 'bytes'},
                         {'notes': 1, 'tasks': 0, 'reminders': 1, 'routines': 1, 'files': 1})
        self.assertFalse(any(b'zorblat' in blob for blob in FakeBucket.files.values()))
        done = offsite.bring_back(FakeBucket().open('0051234567890ab', 'fake-key'), PHRASE, self.usb)
        self.assertEqual((done['reminders'], done['routines']), (1, 1))
        copy = backup.decode(next(done['folder'].glob('*.lya-notes')).read_bytes(), PHRASE)
        self.assertEqual((copy['reminders'][0]['text'], copy['routines'][0]['names']), ('drink zorblat water', ['zorblat mode']))
        with patch.dict(os.environ, LYA_DATA_DIR=str(self.usb / 'empty')), contextlib.redirect_stdout(io.StringIO()) as shown:  # A new laptop.
            connect_storage.bring_back(lambda question: '0051234567890ab' if 'keyID' in question else str(self.vault.parent), lambda question: PHRASE if 'passphrase' in question else 'fake-key', FakeBucket)
        self.assertIn('Done: 1 note, 1 reminder and 1 routine, and 1 Obsidian notes, are in', shown.getvalue())

    def test_daily_encrypted_copy_and_the_way_back(self):
        self.assertIsNone(self.run_due())
        self.connect()
        self.assertEqual({key: value for key, value in self.run_due().items() if key != 'bytes'}, {'notes': 1, 'tasks': 0, 'reminders': 0, 'routines': 0, 'files': 1})
        self.assertIsNone(self.run_due())  # Once a day.
        self.now += 86400
        self.say('I finished the wiring of the robot arm')
        self.run_due()
        self.assertEqual(len(FakeBucket.files), 4)
        for name, blob in FakeBucket.files.items():
            self.assertRegex(name, offsite.NAME)
            for word in (b'zorblat', b'exam', b'Robot arm', b'Projects'):
                self.assertNotIn(word, blob)
        vault._F, kept = Fernet(Fernet.generate_key()), vault._F  # Another computer has another Windows key.
        self.addCleanup(setattr, vault, '_F', kept)
        bucket = FakeBucket().open('0051234567890ab', 'fake-key')
        with self.assertRaises(ValueError):
            offsite.bring_back(bucket, 'a wrong passphrase for tests', self.usb)
        self.assertEqual([path for path in self.usb.iterdir() if path.is_dir()], [])
        done = offsite.bring_back(FakeBucket().open('0051234567890ab', 'fake-key'), PHRASE, self.usb)
        self.assertEqual((done['notes'], done['files']), (1, 1))
        self.assertIn('finished the wiring', (done['folder'] / 'LYA Knowledge/Projects/Robot arm.md').read_text())
        self.assertEqual(len(list(done['folder'].glob('*.lya-notes'))), 1)

    def test_unsafe_buckets_and_files_are_refused(self):
        for change in ({'kind': 'allPublic'}, {'buckets': []}, {'can': ['listFiles', 'readFiles']}):
            with patch.multiple(FakeBucket, **change), self.assertRaises(ValueError):
                FakeBucket().open('0051234567890ab', 'fake-key')
        key, header = backup._new_key(PHRASE)
        for name in ('Projects/../../x.md', 'Other/x.md', 'Projects/x.exe', 'C:/x.md', 'Projects\\x.md'):
            body = json.dumps({'format': offsite.FORMAT, 'files': {name: ''}}).encode()
            with self.assertRaises(ValueError):
                offsite.open_files(offsite.MAGIC + header + b'\n' + Fernet(key).encrypt(body), PHRASE)

    def test_stopping_and_a_missing_key(self):
        self.connect()
        self.keys.clear()
        with self.assertRaises(PermissionError):
            self.run_due()
        self.say('disconnect Backblaze')
        self.assertIsNone(self.run_due())


class PhoneChatTests(Home):
    """The same memory through LYA Phone Chat, which has its own path to the chat model."""
    def setUp(self):
        super().setUp()
        self.app = mobile_local.create_app(ORIGIN, 'GROQ_API_KEY', self.db, voice=True)
        self.app.infer = lambda messages, cancelled: self.model(messages)
        self.app.clock = self.app.owner_notes.clock = lambda: self.now
        self.spoken, self.count = [], 0
        self.app.speaker = lambda text, cancelled: self.spoken.append(text) or ''
        self.sign_in()

    def sign_in(self, token='a' * 43, verified=True):
        self.token = token
        self.app.sessions[digest(token)] = dict(
            until=self.now + 900, credential='fake', stamp=binding(self.passkey), active=None,
            history=[], used=set(), owner_until=self.now + 300 if verified else 0)

    @property
    def session(self):
        return self.app.sessions[digest(self.token)]

    def ask(self, text, spoken=False):
        self.count += 1
        return self.app.chat(self.token, f'{self.count:032x}', text, spoken)['text']

    def test_phone_files_and_answers_like_the_desktop(self):
        self.assertEqual(self.ask('We decided to use zorblat motors for my robot arm project', spoken=True),
                         'Mock reply.\n\nSaved in Obsidian, under Robot arm. Say "undo that" if you do not want it.')
        self.assertIn('Say "undo that"', self.spoken[-1])
        self.assertIn('do not mention saving', self.sent[-1][0]['content'])
        self.assertEqual(self.ask('the next step is to test the gripper'), 'Mock reply.\n\nSaved in Obsidian, under Robot arm.')
        self.ask('My exam is tomorrow')
        self.sent.clear()
        self.assertIn('zorblat motors', self.ask('what did we decide about the robot arm'))
        self.assertIn('test the gripper', self.ask("What's the next step for the robot arm?"))
        self.assertIn('exam is tomorrow', self.ask('When is my exam?'))
        self.assertIn("don't have that saved", self.ask('Where did I put my flumbox?'))
        self.assertEqual(self.sent, [])
        self.assertIn('zorblat motors', self.say('What did we decide about the robot arm?').text)  # Shared with the desktop.
        self.assertIn('in your locked notes', self.ask('where did you save that?'))
        self.assertIn('Undone', self.ask('undo that'))
        self.assertEqual(self.locked(), [])
        self.assertEqual(self.ask('Tell me a joke'), 'Mock reply.')

    def test_streamed_speech_says_the_same_as_the_screen(self):
        packets = []
        self.app.stream_speaker = lambda text, cancelled: self.spoken.append(text) or iter(['audio'])
        self.app.chat(self.token, 'f' * 32, 'We decided to use zorblat motors', True, emit=packets.append)
        self.assertIn('Saved in Obsidian, under Decisions', packets[0]['text'])
        self.assertEqual((packets[0]['text'], packets[1]), (self.spoken[-1], {'audio': 'audio'}))
        self.assertNotIn('Saved in Obsidian', str(self.session['history']))

    def test_casual_talk_on_the_phone_is_not_saved(self):
        self.assertEqual(self.ask('i saw a squirrel in the garden'), 'Mock reply.')
        self.sent.clear()
        self.assertIn('did not send it to chat', self.ask('my friend laughed at my quibble haircut'))
        self.ask('Tell me a joke')
        self.assertNotIn('quibble', str(self.sent) + str(self.session['history']))
        self.assertEqual((self.obsidian(), self.locked()), ({}, []))

    def test_private_words_and_note_text_never_reach_the_chat_provider(self):
        self.assertIn('Kept only on the laptop', self.ask('My mother has zorblatitis'))
        self.assertIn('Bitwarden', self.ask('My wifi password is quibble99'))
        self.assertEqual((self.sent, self.session['history']), ([], []))
        self.say('The fix was to grease the flumbox headset')
        self.sent.clear()
        answer = self.ask('How do I fix a flumbox headset?')
        self.assertTrue(answer.startswith('Your notes say: The fix was to grease') and answer.endswith('Mock reply.'), answer)
        self.ask('Tell me more')
        self.assertNotRegex(str(self.sent) + str(self.session['history']), 'grease|zorblatitis|quibble99')

    def test_private_turns_stay_out_of_phone_chat_and_history(self):
        for verified in (False, True):
            for extra in ('', ' Explain how a pendulum works.'):
                with self.subTest(verified=verified, extra=extra):
                    self.sign_in(verified=verified)
                    self.sent.clear()
                    self.ask('My sister is pregnant.' + extra)
                    self.assertEqual((self.sent, self.session['history']), ([], []))

    def test_without_verify_owner_nothing_is_read_or_saved(self):
        self.say('We decided to use zorblat motors for my robot arm project')
        before = self.obsidian()
        self.sent.clear()
        self.sign_in('b' * 43, verified=False)
        self.assertIn('Choose Verify owner', self.ask('What did we decide about the robot arm?'))
        self.assertIn('Choose Verify owner', self.ask('undo that'))
        self.assertIn('Bitwarden', self.ask('My wifi password is quibble99'))
        self.assertEqual(self.sent, [])
        self.assertIn('I did not save that. Choose Verify owner', self.ask('We decided to use quibble gears'))
        self.assertNotIn('do not mention saving', self.sent[-1][0]['content'])
        self.assertEqual(self.ask('My exam is on Friday'), 'Mock reply.')  # The hint comes once.
        self.assertEqual((self.obsidian(), self.locked()), (before, []))
        self.sign_in('c' * 43)
        self.now += 301  # The five minutes are over.
        self.assertIn('Choose Verify owner', self.ask('What did we decide about the robot arm?'))

    def test_approved_facts_still_answer_without_verify_owner(self):
        saved = notes.save(self.owner, 'college', 'my college is Zorblat Tech', 'permanent', db_path=self.db, now=self.now)
        about_me.approve(self.owner, 'Groq', {saved['id']: 'my college is Zorblat Tech'}, db_path=self.db, now=self.now)
        self.sign_in('b' * 43, verified=False)
        self.assertEqual(self.ask('What is my college?'), 'Mock reply.')
        self.assertIn('Zorblat Tech', str(self.sent))

    def test_sessions_choices_and_failures(self):
        self.ask('I learned that flumboxes need grease')
        first = self.token
        self.sign_in('b' * 43)
        self.assertIn('have not saved anything', self.ask('undo that'))  # Another phone session cannot undo it.
        self.token = first
        self.assertIn('Undone', self.ask('undo that'))
        self.assertIn('on the laptop', self.ask('connect Notion'))
        self.ask('stop saving automatically')
        self.now += 10
        self.assertEqual(self.say('We decided to use zorblat motors').text, 'Mock reply.')  # The desktop follows the phone.
        self.say('start saving automatically')
        self.now += 10

        def offline(messages, cancelled):
            raise RuntimeError('offline')
        self.app.infer = offline
        self.assertEqual(self.ask('We decided to use zorblat motors'),
                         'Chat did not answer just now.\n\nSaved in Obsidian, under Decisions. Say "undo that" if you do not want it.')
        self.assertNotIn('did not answer', str(self.session['history']))
        with self.assertRaises(RuntimeError):
            self.ask('Tell me a joke')

    def test_reminders_about_me_and_long_notes_keep_working(self):
        self.assertIn('It will ring on the laptop', self.ask('Remind me at 6 pm to call the zorblat shop'))
        self.assertIn('as a private note?', self.ask('Remember that my locker is number seven'))
        self.assertIn('I will remember', self.ask('yes'))
        (self.vault / 'Projects').mkdir()
        (self.vault / 'Projects' / 'Weather station.md').write_text('# Weather station\n\n' + 'The zorblat sensor is on pin 4 ' * 900)
        answer = self.ask('Where did we put the zorblat sensor?')
        self.assertIn('pin 4', answer)
        self.assertLess(len(answer), 800)


class SetupTests(Home):
    def run_tool(self, *answers, secret='ntn_fake_token'):
        replies, out = iter(answers), io.StringIO()
        with (patch('storage.store.get_data_dir', return_value=self.db.parent), patch('storage.places.store.get_data_dir', return_value=self.db.parent),
              contextlib.redirect_stdout(out)):
            connect_storage.main(ask=lambda text: next(replies), secret=lambda text: secret)
        return out.getvalue()

    def test_notion_backblaze_and_obsidian_setup(self):
        page = FakeNotion()
        with (patch.object(places.NotionPage, '_send', lambda self, *request: page(*request)),
              patch('security.provider_credentials.write', lambda name, value: self.keys.__setitem__(name, value))):
            text = self.run_tool('2', 'https://www.notion.so/me/LYA-' + PAGE + '?pvs=4')
        self.assertIn('say "connect Notion"', text)
        self.assertEqual((page.blocks, self.keys), ([], {'NOTION_TOKEN': 'ntn_fake_token'}))
        self.assertNotIn('ntn_fake_token', text)
        self.assertFalse(places.choices(self.db.parent / 'lya.db.enc')['notion']['on'])  # The owner still has to say yes in LYA.
        self.assertIn('not a Notion page link', self.run_tool('2', 'hello'))
        self.assertIn('ready, ' + str(self.vault), self.run_tool(''))
        with patch('sys.platform', 'linux'):
            self.assertIn('Ready.', self.run_tool('1', str(self.vault.parent / 'New vault')))


class SorterTests(unittest.TestCase):
    def test_messages_written_before_tuning(self):
        """Ordinary talk must not be saved, and most useful messages must be found."""
        memory = Path(__file__).parent / 'review' / '2026-12-24-automatic-memory'
        casual = memory.with_name('2026-12-24-casual-notes')
        for folder, name, allowed in ((memory, 'tune.txt', 0), (memory, 'sealed.txt', 0), (memory, 'sealed-moments.txt', 2), (memory, 'sealed-spoken.txt', 2),
                                      (memory, 'sealed-private.txt', 0), (memory, 'sealed-private-2.txt', 1),
                                      (casual, 'unseen-machine.txt', 3), (casual, 'unseen-own.txt', 0), (casual, 'unseen-last.txt', 4)):
            kept = useful = wrong = 0
            for line in (folder / name).read_text(encoding='utf-8').splitlines():
                if not line or line.startswith('#'):
                    continue
                want, text = (part.strip() for part in line.split('|', 1))
                if want == '?':
                    continue
                got = any(item.kind != filing.PASSED for item in filing.sort(text, datetime.date(2026, 12, 24), ('Robot arm', 'Website')))
                if want == '-':
                    wrong += got
                else:
                    useful, kept = useful + 1, kept + got
            self.assertGreaterEqual(kept / useful, 0.7 if name == 'unseen-last.txt' else 0.8, name)
            self.assertLessEqual(wrong, allowed, name)


if __name__ == '__main__':
    unittest.main()
