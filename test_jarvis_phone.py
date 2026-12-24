"""LYA's planner in Phone Chat: the real phone route with a fake owner, stores, hands and chat model."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from brain import core
from cloud import mobile_local
from cloud.mobile import digest
from security.owner_push import binding
from test_automatic_memory import ORIGIN
from test_jarvis_core import REVIEW, World, judge, requests

PHONE = Path(__file__).resolve().parent / 'review/2026-12-24-jarvis-phone/sealed-phone.txt'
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
    special = [part for part in parts if part in ('chat', 'web research', 'laptop only', 'verify')]
    rest = '; '.join(part for part in parts if part not in special) or 'nothing'
    verdict = judge(rest, found, answer)
    fits = {'chat': chatted and not searched, 'web research': bool(searched), 'verify': VERIFY in answer and not chatted,
            'laptop only': 'on the laptop' in answer and not chatted}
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

    def result(self, said, expected, verified=True):
        self.setUp()
        self.prepare()
        self.sign_in(verified=verified)
        before = self.state()
        for line in said:
            self.chats.clear(), self.searched.clear()
            answer = self.ask(line)
        return judge_phone(expected, self.changes(before), answer, self.chats, self.searched), answer, self.changes(before)

    def test_the_sealed_phone_list_keeps_its_score(self):
        for said, expected, verified in phone_requests():
            with self.subTest(said=said, verified=verified):
                verdict, answer, _ = self.result(said, expected, verified)
                self.assertEqual(verdict, self.KNOWN.get(said[0], 'right'), answer)

    def test_the_laptop_list_does_the_same_from_the_phone_without_its_hands(self):
        for said, expected in requests(REVIEW / 'sealed-requests.txt'):
            with self.subTest(said=said):
                self.setUp()
                self.prepare()
                before = self.state()
                for line in said:
                    laptop = self.say(line)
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
        self.assertIn('Added to your tasks: zorblat grease', self.ask('add zorblat grease to my tasks', spoken=True))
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
        sent = str(self.chats)
        self.assertIn('could we get buy glue', sent)
        self.assertNotRegex(sent, 'solder|electrician|exam|plants')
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


if __name__ == '__main__':
    unittest.main()
