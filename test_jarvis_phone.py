"""LYA's planner in Phone Chat: the real phone route with a fake owner, stores, hands and chat model."""
from itertools import zip_longest
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from brain import core
from cloud import mobile_local
from cloud.mobile import digest
from security.owner_push import binding
from test_automatic_memory import ORIGIN
from test_jarvis_core import REVIEW, World, approve_fixture_save, judge, only_asked, requests

PHONE = Path(__file__).resolve().parent / 'review/2026-12-24-jarvis-phone/sealed-phone.txt'
CONTROL = PHONE.with_name('sealed-laptop.txt')  # With the owner's permission to use the laptop from the phone.
VERIFY, LAPTOP = 'Choose Verify owner', 'when you ask me on the laptop'


class PhoneWorld(World):
    """The fake laptop of World, and the owner's phone next to it."""
    def setUp(self):
        super().setUp()
        self.app = mobile_local.create_app(ORIGIN, 'GROQ_API_KEY', self.db, voice=True)
        self.app.clock = self.app.owner_notes.clock = lambda: self.now
        self.app.infer = lambda messages, cancelled: self.think(messages)
        self.app.researcher = SimpleNamespace(investigate=self.search)
        self.app.website_opener = lambda url: self.hands.append(url) or True
        self.app.speaker = lambda text, cancelled: ''
        self.plan_answer, self.count, self.searched = 'NONE', 0, []
        self.sign_in()

    def sign_in(self, token='a' * 43, verified=True):
        self.token = token
        self.app.sessions[digest(token)] = dict(until=self.now + 900, credential='fake', stamp=binding(self.passkey), active=None,
                                                history=[], used=set(), owner_until=self.now + 300 if verified else 0)

    @property
    def session(self):
        return self.app.sessions[digest(self.token)]

    def think(self, messages):
        self.chats.append(messages)
        return self.plan_answer if messages[0]['content'].startswith('You turn one request') else 'Mock reply.'

    def search(self, text, **options):
        self.searched.append(text)
        raise ValueError('Web research was asked.')

    def ask(self, text, spoken=False):
        self.count += 1
        try:
            return self.app.chat(self.token, f'{self.count:032x}', text, spoken)['text']
        except ValueError as problem:
            if str(problem) != 'Web research was asked.':
                raise
            return ''


def judge_phone(expected, found, answer, chatted, searched):
    """'right', 'wrong action' or 'not done', with the phone's own words such as "laptop only"."""
    parts = [part.strip() for part in expected.split(';')]
    special = [part for part in parts if part in ('chat', 'web research', 'laptop only', 'verify', 'asks')]
    rest = '; '.join(part for part in parts if part not in special) or 'nothing'
    verdict = judge(rest, found, answer)
    fits = {'chat': chatted and not searched, 'web research': bool(searched), 'verify': VERIFY in answer and not chatted,
            'laptop only': 'on the laptop' in answer and not chatted, 'asks': 'on your laptop' in answer and answer.endswith('?') and not chatted}
    return verdict if verdict != 'right' or all(fits[part] for part in special) else 'not done'


def phone_requests(path=PHONE):
    verified = True
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.startswith('['):
            verified = 'without' not in line
        elif line and not line.startswith('#'):
            said, _, expected = line.partition(' => ')
            yield said.split(' || '), expected, verified


class PhoneRequests(PhoneWorld):
    KNOWN = {'what time is it': 'not done', 'what is the time and what are my reminders': 'not done',  # She said "10 AM" instead of "10:00".
             "lya what's on my list": 'not done'}  # It does not say which list.

    def result(self, said, expected, verified=True, control=False):
        self.setUp()
        self.app.owner_notes.reach = (lambda: '') if control else None
        self.prepare()
        self.sign_in(verified=verified)
        before = self.state()
        for line, next_line in zip_longest(said, said[1:], fillvalue=''):
            self.chats.clear(), self.searched.clear()
            answer = self.ask(line)
            if approve_fixture_save(self.session.get('core'), next_line):
                answer = self.ask('yes')
        return judge_phone(expected, self.changes(before), answer, self.chats, self.searched), answer, self.changes(before)

    def test_the_sealed_phone_list_keeps_its_score(self):
        for said, expected, verified in phone_requests():
            with self.subTest(said=said, verified=verified):
                verdict, answer, _ = self.result(said, expected, verified)
                self.assertEqual(verdict, self.KNOWN.get(said[0], 'right'), answer)

    def test_the_sealed_laptop_control_list_keeps_its_score(self):
        for said, expected, verified in phone_requests(CONTROL):
            with self.subTest(said=said, verified=verified):
                verdict, answer, _ = self.result(said, expected, verified, control=True)
                self.assertEqual(verdict, self.KNOWN.get(said[0], 'right'), answer)

    def test_the_laptop_list_does_the_same_from_the_phone_without_its_hands(self):
        for said, expected in requests(REVIEW / 'sealed-requests.txt'):
            with self.subTest(said=said):
                self.setUp()
                self.prepare()
                before = self.state()
                for line, next_line in zip_longest(said, said[1:], fillvalue=''):
                    laptop = self.say(line)
                    if approve_fixture_save(self.lya.core, next_line):
                        laptop = self.say('yes')
                wanted = self.changes(before)
                _, answer, found = self.result(said, expected)
                self.assertEqual(self.hands, [])
                if any(change.startswith(('volume', 'open', 'web')) for change in wanted):
                    self.assertFalse(set(found) - set(wanted))
                else:
                    self.assertEqual(sorted(found), sorted(wanted))
                    if laptop.route == 'core':
                        self.assertEqual(answer[:30], laptop.text[:30])


class PhonePlanTests(PhoneWorld):
    def setUp(self):
        super().setUp()
        self.prepare()
        self.before = self.state()

    def changed(self):
        return self.changes(self.before)

    def test_answers_stay_out_of_the_chat_and_its_history(self):
        self.assertIn('to your tasks?', self.ask('add zorblat grease to my tasks', spoken=True))
        self.assertIn('Added to your tasks: zorblat grease', self.ask('yes', spoken=True))
        self.assertIn('zorblat grease', self.ask('what is left today'))
        self.assertIn('It will ring on the laptop', self.ask('remind me at 5 pm about the zorblat task'))
        self.ask('tell me a joke')
        self.assertEqual(len(self.chats), 1)
        self.assertNotIn('zorblat', str(self.chats) + str(self.session['history']))
        self.assertIn('added the task "zorblat grease"', self.say('what did you do today').text)  # One diary for both.

    def test_yes_needs_an_approval_that_is_still_valid(self):
        self.assertIn('Should I do that?', self.ask('open notepad and add call the plumber to my tasks'))
        self.session['owner_until'] = self.now
        self.assertIn(VERIFY, self.ask('yes'))
        self.assertEqual(self.changed(), [])
        self.session['owner_until'] = self.now + 300
        self.ask('yes')
        self.assertEqual(self.changed(), ['+task call the plumber'])

    def test_a_later_yes_does_not_answer_an_older_question(self):
        for between in ('tell me a joke', 'open docs.python.org', 'show memories'):
            with self.subTest(between=between), patch('brain.website_action.run', return_value='Opened.'):
                self.ask('open notepad and add call the plumber to my tasks')
                self.ask(between)
                self.assertEqual(self.ask('yes'), 'Mock reply.')
        self.ask('open notepad and add call the plumber to my tasks')
        self.now += core.WAIT + 1
        self.assertEqual(self.ask('yes'), 'Mock reply.')
        self.sign_in('b' * 43)  # Another sign-in never sees the first one's question.
        self.assertEqual(self.ask('yes'), 'Mock reply.')
        self.assertEqual(self.changed(), [])

    def test_websites_and_research_keep_their_own_way(self):
        with patch('brain.website_action.run', return_value='Opened.') as opened:
            self.assertEqual(self.ask('open python docs and search for list comprehensions'), 'Opened.')
            self.assertEqual(self.ask('open youtube.com'), 'Opened.')
            self.assertIn(LAPTOP, self.ask('open youtube and search for soldering tips'))
        self.assertEqual(opened.call_count, 2)
        self.ask('search for task manager apps')
        self.assertEqual((len(self.searched), self.chats, self.hands), (1, [], []))

    def test_the_model_only_rewrites_and_she_asks_first(self):
        self.plan_answer = 'add buy glue to my tasks'
        self.assertEqual(self.ask('could we get buy glue onto the tasks page'), 'I understood: add buy glue to my tasks. Should I do it?')
        self.assertEqual(self.changed(), [])
        self.assertEqual(self.chats, [only_asked('could we get buy glue onto the tasks page')])
        self.ask('yes')
        self.assertEqual(self.changed(), ['+task buy glue'])
        self.plan_answer = 'volume down'
        self.assertIn(LAPTOP, self.ask('it is so loud in here please get the sound lower'))
        self.assertEqual(self.hands, [])

    def test_the_model_is_not_asked_without_approval_or_about_private_words(self):
        self.plan_answer = 'add buy glue to my tasks'
        self.ask('my mother has zorblatitis so put glue onto the tasks page')
        self.session['owner_until'] = 0
        self.assertEqual(self.ask('could we get buy glue onto the tasks page'), 'Mock reply.')
        self.assertNotRegex(str(self.chats), 'zorblatitis|You turn one request')

    def test_a_model_that_is_down_changes_nothing(self):
        def broken(messages, cancelled):
            raise OSError('offline')
        self.app.infer = broken
        self.assertIn('I cannot do this part yet: "send the file to bob"', self.ask('add buy tape to my tasks and send the file to bob'))
        self.assertRaises(OSError, self.ask, 'could we get buy glue onto the tasks page')  # Chat itself is down, as before.
        self.assertEqual(self.changed(), [])

    def test_a_damaged_store_gets_an_honest_answer(self):
        with patch('brain.diary.entries', side_effect=OSError('damaged')):
            self.assertIn('could not finish that', self.ask('what did you do today'))
        self.assertIn('buy solder wire', self.ask('what did you do today'))

    def test_undo_reasons_and_notes_after_one_approval(self):
        self.ask('remember that the flumbox is in the blue drawer and add buy tape to my tasks')
        self.assertIn('Because you said', self.ask('why did you do that'))
        self.assertIn('Undone', self.ask('undo that'))
        self.assertEqual(self.changed(), [])
        self.ask('add buy tape to my tasks')
        self.ask('yes')
        self.sign_in('b' * 43)
        self.assertIn('Should I undo it?', self.ask('undo that'))
        self.assertIn('Undone', self.ask('yes'))
        self.assertEqual(self.changed(), [])
        self.assertIn('on the laptop', self.ask('clear your diary'))  # Forgetting everything needs the laptop's own approval.
        self.assertIn('buy solder wire', self.ask('what did you do today'))

    def test_stop_ends_the_later_steps(self):
        def check():
            if self.changed():
                raise InterruptedError('Cancelled.')
        notes = self.app.owner_notes
        brain = notes.brain(self.session['stamp'], self.session['owner_until'], self.session)
        with self.assertRaises(InterruptedError):
            notes.order(brain, 'add glue to my tasks and add tape to my tasks and add paint to my tasks', check, True)
        self.assertEqual(self.changed(), ['+task glue'])
        self.assertIn('Undone', self.ask('undo that'))  # What was done before "stop" is still in the diary.
        self.assertEqual(self.changed(), [])

    def test_her_parts_on_the_phone(self):
        self.assertIn('My hands are your tasks and reminders, and opening a public website on your laptop, after you verify.',
                      self.ask('what are your body parts'))


class LaptopControlTests(PhoneWorld):
    """The owner allowed the phone to open apps and change the volume on the laptop."""
    def setUp(self):
        super().setUp()
        self.prepare()
        self.before, self.locked_by = self.state(), ''
        self.app.owner_notes.reach = lambda: self.locked_by

    def test_a_locked_laptop_is_left_alone(self):
        self.ask('turn the volume down on my laptop')
        self.locked_by = 'Your laptop is locked. Unlock Windows there first.'
        self.assertEqual(self.ask('open notepad on my laptop and add buy tape to my tasks'), self.locked_by + ' Nothing was done.')
        self.ask('open notepad')
        self.assertIn('locked', self.ask('yes'))
        self.assertIn('locked', self.ask('undo that'))
        self.assertEqual(self.changes(self.before), ['volume down'])
        self.assertEqual(mobile_local.why_not(SimpleNamespace(ready=lambda: False)), self.locked_by)
        self.assertEqual(mobile_local.why_not(SimpleNamespace(ready=lambda: True)), '')

    def test_only_a_valid_approval_reaches_the_laptop(self):
        self.ask('open notepad')
        self.now += 100
        self.session['owner_until'] = self.now
        for text in ('yes', 'open chrome on my laptop', 'mute my laptop', 'open youtube'):
            self.assertIn(VERIFY, self.ask(text))
        self.sign_in('b' * 43, verified=False)
        self.assertIn(VERIFY, self.ask('open chrome on my laptop and search for bus timings'))
        self.assertEqual(self.hands, [])

    def test_without_the_right_to_reach_it_the_laptop_stays_closed(self):
        self.app.owner_notes.reach = None  # Such as when Phone Chat runs as administrator.
        self.assertIn(LAPTOP, self.ask('open chrome on my laptop'))
        self.assertIn(LAPTOP, self.ask('turn the volume down on my laptop'))
        self.assertEqual(self.hands, [])

    def test_talk_about_the_laptop_does_nothing(self):
        for text in ("don't open chrome on my laptop", 'should i open chrome on my laptop', 'my brother opened chrome on my laptop',
                     'what happens if i mute my laptop', 'if it rains open youtube on my laptop', 'open cmd on my laptop', 'shut down my laptop',
                     'open chrome on my laptop and log in to my bank', 'open youtube on my phone', 'mute my phone', 'open chrome on my laptop at 6 pm',
                     'open notepad on his laptop', 'delete chrome from my laptop', 'write a poem about how to open chrome on my laptop'):
            with self.subTest(text=text):
                self.ask(text)
                self.ask('yes')
                self.assertEqual(self.changes(self.before), [])

    def test_the_question_names_the_laptop_and_yes_covers_it(self):
        self.assertEqual(self.ask('turn the volume down and open notepad'),
                         'Should I do this: turn the volume down on your laptop; open notepad on your laptop?')
        self.assertEqual(self.hands, [])
        self.ask('yes')
        self.assertEqual(self.hands, ['volume down', 'open notepad'])
        self.plan_answer = 'volume down'
        self.assertIn('volume down on your laptop. Should I do it?', self.ask('it is so loud in here please get the sound lower'))
        self.assertEqual(len(self.hands), 2)

    def test_repeating_from_the_phone(self):
        self.say('volume down')
        self.now += 86400
        self.sign_in()
        self.hands.clear()
        self.assertIn('volume down on your laptop. Should I do it again?', self.ask('do the same thing you did yesterday'))
        self.assertEqual(self.hands, [])
        self.ask('yes')
        self.ask('do that again')
        self.assertEqual(self.hands, ['volume down', 'volume down'])

    def test_the_same_words_work_on_the_laptop_itself(self):
        self.say('open notepad on my laptop and mute the laptop')
        self.say('open chrome and search for how to install python on my laptop')
        self.assertEqual(self.hands, ['open notepad', 'volume mute', 'web how to install python on my laptop'])

    def test_a_website_on_my_laptop(self):
        with patch('brain.website_action.run', return_value='Opened.') as opened:
            self.assertEqual(self.ask('open docs.python.org on my laptop'), 'Opened.')
        self.assertEqual(opened.call_args.args[0].address, 'docs.python.org')

    def test_phone_chat_run_as_administrator_never_reaches_the_laptop(self):
        import test_mobile_startup as startup
        for administrator in (True, False):
            with (self.subTest(administrator=administrator),
                  patch.object(mobile_local.subprocess, 'run', side_effect=[startup.reply(startup.NODE), startup.reply(startup.SERVE)]),
                  patch.object(mobile_local.store, 'get_owner_passkey', return_value=startup.OWNER),
                  patch.object(mobile_local.provider_credentials, 'read', return_value='GROQ_API_KEY'),
                  patch.object(mobile_local.local_whisper, 'available', return_value=False),
                  patch.object(mobile_local.ctypes, 'windll', create=True) as windows,
                  patch.object(mobile_local, 'private_video_factory', return_value=None),
                  patch('PySide6.QtWidgets.QApplication') as qt, patch('cloud.laptop_screen.WindowsDesktop') as desktop,
                  patch('cloud.laptop_screen.LaptopScreen'), patch('brain.research.default_researcher'),
                  patch.object(mobile_local, 'PrivateHTTP') as listener, patch('builtins.print')):
                windows.shell32.IsUserAnAdmin.return_value = administrator
                qt.return_value.platformName.return_value = 'windows'
                desktop.return_value.ready.return_value = False
                mobile_local.main()
                notes = listener.call_args.args[1].owner_notes
                self.assertEqual(notes.reach is None, administrator)
                if not administrator:
                    self.assertIn('locked', notes.reach())

    def test_her_hands_reach_the_laptop(self):
        self.assertIn('opening apps and changing the volume on your laptop', self.ask('what are your body parts'))


if __name__ == '__main__':
    unittest.main()
