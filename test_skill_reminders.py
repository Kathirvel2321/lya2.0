"""Skills and reminders, with a fake owner, a fixed clock and temporary stores."""
import datetime
import json
import os
from pathlib import Path
import sqlite3
import threading
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from brain.workflow import OwnerSignInRequired
from security.owner_push import binding
from security.policy import OWNER, Session
from skills import registry, reminders, when
from storage import store
from test_body_memory_hearing import Fixture, PhoneTests

ROOT = Path(__file__).resolve().parent
NOW = datetime.datetime(2026, 12, 23, 14, 0).timestamp()  # A Wednesday.
DAY = 86400


def stamp(*parts):
    return datetime.datetime(*parts).timestamp()


def settle(text, now=NOW):
    return when.settle(when.read(text, bare=True), now)


class TimeTests(unittest.TestCase):
    def test_sentences_from_the_review(self):
        from importlib.util import module_from_spec, spec_from_file_location
        folder = ROOT / 'review' / '2026-12-24-reminders'
        spec = spec_from_file_location('reminder_score', folder / 'score.py')
        score = module_from_spec(spec)
        spec.loader.exec_module(score)
        for line in [line for name in ('final.txt', 'final-2.txt') for line in (folder / name).read_text(encoding='utf-8').splitlines()]:
            if line and not line.startswith('#'):
                sentence, wanted = line.split(' => ')
                with self.subTest(sentence=sentence):
                    self.assertEqual(score.read(sentence), wanted)

    def test_a_number_in_the_words_is_not_the_time(self):
        for sentence, time, words in (
                ('remind me tonight to read chapter 5', 'today at 9 PM', 'read chapter 5'),
                ('remind me tomorrow night to read chapter 5', 'tomorrow at 9 PM', 'read chapter 5'),
                ('remind me tomorrow morning to buy bread 2', 'tomorrow at 9 AM', 'buy bread 2'),
                ('remind me tonight to read chapter 5 at 10', 'today at 10 PM', 'read chapter 5'),
                ('remind me tonight to read chapter 5 at quarter past 12', 'tomorrow at 12:15 AM', 'read chapter 5'),
                ('remind me tomorrow night to read chapter 5 at quarter to 7', 'tomorrow at 6:45 PM', 'read chapter 5'),
                ('remind me tonight to read chapter 5 at midnight', 'tonight at midnight', 'read chapter 5'),
                ('remind me every Tuesday evening to read chapter 5 at midnight', 'every Tuesday at midnight', 'read chapter 5'),
                # A number beside the day is still the time.
                ('remind me tonight 10 to call Ravi', 'today at 10 PM', 'call Ravi'),
                ('remind me to call Ravi tomorrow evening 7', 'tomorrow at 7 PM', 'call Ravi'),
                ('remind me tomorrow at 12:00 noon to eat', 'tomorrow at noon', 'eat')):
            with self.subTest(sentence=sentence):
                request = reminders.find(sentence, NOW, {})
                moment = settle(request.phrase)
                self.assertEqual((when.say(moment.due, NOW, moment.repeat), request.text), (time, words))
        for text in ('tonight 5 at quarter past 12', 'at 5 at midnight', 'at noon at 5'):
            with self.subTest(text=text):
                self.assertIsNone(when.read(text, bare=True))  # Two different times are never settled by a guess.

    def test_a_bare_hour_means_the_next_sensible_one(self):
        for hour, text, wanted in ((14, 'at 6', (23, 18)), (20, 'at 6', (24, 6)), (20, 'at 2', (24, 14)), (8, 'at 9', (23, 9)),
                                   (23, 'at 11', (24, 11)), (14, 'at 12', (24, 12)), (1, 'at 6', (23, 6))):
            with self.subTest(hour=hour, text=text):
                self.assertEqual(settle(text, stamp(2026, 12, 23, hour, 30 if hour == 23 else 0)).due, stamp(2026, 12, *wanted))
        self.assertEqual(settle('tomorrow at 6').other, '6 AM')  # A guess is always offered for correction.
        self.assertEqual((settle('at 6').other, settle('tomorrow at 6 pm').other), ('', ''))

    def test_next_weekday_is_the_one_in_next_week(self):
        for today, text, wanted in ((23, 'next Monday', (2026, 12, 28)), (23, 'next Friday', (2027, 1, 1)), (23, 'next Wednesday', (2026, 12, 30)),
                                    (23, 'Friday', (2026, 12, 25)), (27, 'next Monday', (2027, 1, 4)), (27, 'next Sunday', (2027, 1, 3))):
            with self.subTest(today=today, text=text):
                self.assertEqual(settle(text, stamp(2026, 12, today, 14)).due, stamp(*wanted, 9))
        self.assertEqual(settle('on Wednesday at 9 am').due, stamp(2026, 12, 30, 9))  # Already past today.

    def test_a_past_or_unknown_time_is_never_guessed(self):
        for text, reason in {'today at 9 am': 'past', 'this morning': 'past', 'every day': 'clock', 'today': 'clock',
                             'every 2 hours': 'odd', 'tomorrow every day at 6': 'mixed', 'in 2 hours at 6 pm': 'mixed',
                             'at 25 pm': 'clock', 'at 14 pm': 'clock'}.items():
            with self.subTest(text=text), self.assertRaises(when.Unclear) as raised:
                settle(text)
            self.assertEqual(str(raised.exception), reason)
        for text in ('next week', 'soon', 'the red car', 'at the bank', "tomorrow's meeting", 'after lunch', '', '7 eleven'):
            with self.subTest(text=text):
                self.assertIsNone(when.read(text))

    def test_repeats_find_the_next_time(self):
        for repeat, after, wanted in (
                ('daily@08:00', (2026, 12, 23, 8, 0), (2026, 12, 24, 8, 0)), ('daily@08:00', (2026, 12, 23, 7, 59), (2026, 12, 23, 8, 0)),
                ('days:0,3@09:00', (2026, 12, 24, 9, 0), (2026, 12, 28, 9, 0)), ('days:0,1,2,3,4@07:15', (2026, 12, 25, 8, 0), (2026, 12, 28, 7, 15)),
                ('monthly:31@09:00', (2027, 1, 31, 9, 0), (2027, 2, 28, 9, 0)), ('monthly:5@09:00', (2026, 12, 23, 9, 0), (2027, 1, 5, 9, 0)),
                ('yearly:2-29@09:00', (2026, 12, 23, 9, 0), (2027, 2, 28, 9, 0)), ('yearly:12-23@09:00', (2026, 12, 23, 9, 0), (2027, 12, 23, 9, 0))):
            with self.subTest(repeat=repeat, after=after):
                self.assertEqual(when.next_time(repeat, stamp(*after)), stamp(*wanted))

    def test_ordinary_talk_is_left_alone(self):
        for text in ('make it 6 am', 'cancel it', 'done', 'cancel my order', 'move the bank section to the top', 'add a timer to my robot',
                     'set the timer in my Arduino code to 10 minutes', 'which reminder app is best', 'remind me why the sky is blue',
                     'does this remind you of home', 'create an alarm system with Arduino', 'at 6', 'forget my exam note', 'stop',
                     'how do I set a reminder on iPhone', 'alarm bells rang at 6 am', 'alarm', 'make a simple alarm circuit',
                     'write a reminder email to my teacher', 'create a new timer class in Python', 'remember that my exam is at 6', 'what is the time'):
            with self.subTest(text=text):
                self.assertIsNone(registry.find(text, NOW, {}))


class SkillTests(unittest.TestCase):
    def test_every_skill_has_one_known_permission_and_working_examples(self):
        names = [skill.name for skill in registry.skills()]
        self.assertEqual(len(names), len(set(names)))
        for skill in registry.skills():
            self.assertIn(skill.action, OWNER)
            for example in skill.examples:
                with self.subTest(example=example):
                    self.assertEqual(registry.find(example, NOW, {})[0], skill)

    def test_skills_are_described_without_sign_in(self):
        for text in ('What skills do you have?', 'show your skills', 'can you set reminders?', 'do you have a reminders skill',
                     'are you able to set reminders'):
            with self.subTest(text=text):
                self.assertIn('remind me at 6 to call the bank', registry.describe(text))
        for text in ('what skills do I need for a job', 'can you set tables', 'skills needed for robotics'):
            with self.subTest(text=text):
                self.assertIsNone(registry.describe(text))


class ReminderFixture(Fixture):
    def setUp(self):
        super().setUp()
        self.now = NOW

    def saved(self):
        return reminders.rows(self.owner, db_path=self.db)


class ConversationTests(ReminderFixture):
    def test_set_list_change_and_cancel_without_a_model(self):
        brain = self.brain()
        first = brain.respond('Hey LYA, remind me at 6 to call the bank.')
        self.assertEqual((first.route, first.text), (
            'reminders', 'I will remind you today at 6 PM: call the bank. Keep the laptop on and LYA open. '
                         'If I am closed, I will tell you when I open.'))
        self.assertEqual(brain.respond('remind me every day at 8 AM to drink water').text,
                         'I will remind you every day at 8 AM: drink water.')
        self.assertEqual(brain.respond('What are my reminders?').text,
                         'You have 2 reminders: call the bank, today at 6 PM; drink water, every day at 8 AM.')
        self.assertEqual(brain.respond('do I have any reminders tomorrow').text, 'You have 1 reminder: drink water, every day at 8 AM.')
        self.assertIn('already have', brain.respond('remind me at 6 pm to call the bank').text)
        self.assertEqual(brain.respond('change my bank reminder to 7:30').text, 'Okay. I will remind you today at 7:30 PM: call the bank.')
        self.assertEqual(brain.respond('change my water reminder to 9 am').text, 'Okay. I will remind you every day at 9 AM: drink water.')
        self.assertEqual(brain.respond('cancel my bank reminder').text, 'Cancelled: call the bank, today at 7:30 PM.')
        self.assertIn('no reminder like that', brain.respond('cancel my dentist reminder').text)
        self.assertEqual(brain.respond('delete all my reminders').text, 'Cancelled: drink water, every day at 9 AM.')
        self.assertEqual(brain.respond('reminders').text, 'You have no reminders.')
        self.assertEqual((self.sent, brain.history), ([], []))

    def test_a_missing_part_is_asked_for(self):
        brain = self.brain()
        self.assertIn('When should I remind you?', brain.respond('remind me to call the bank').text)
        self.assertIn('today at 6 PM: call the bank', brain.respond('at 6').text)
        self.assertEqual(brain.respond('remind me at 7').text, 'What should I remind you about?')
        self.assertIn('today at 7 PM: talk to sir', brain.respond('talk to sir').text)
        self.assertEqual(brain.respond('remind me every day to stretch').text, 'What time should I remind you?')
        self.assertIn('every day at 7 AM: stretch', brain.respond('7 am please').text)
        self.assertIn('at a time, not when something happens', brain.respond('remind me when I get home to call Ravi').text)
        self.assertIn('today at 2:10 PM: call Ravi', brain.respond('10 minutes').text)
        self.assertIn('One reminder can have one time', brain.respond('remind me at 8 and 9 to eat').text)
        self.assertEqual(brain.respond('never mind').text, 'Okay. No reminder was set.')
        self.assertEqual(len(self.saved()), 4)
        self.assertEqual(self.sent, [])

    def test_words_after_a_bare_request_stay_off_the_model(self):
        brain = self.brain()
        self.assertEqual(brain.respond('remind me').text, 'What should I remind you about, and when?')
        self.assertIn('When should I remind you?', brain.respond('call quibblezorp').text)
        self.assertIn('today at 6 PM: call quibblezorp', brain.respond('at 6').text)
        brain.respond('remind me')
        self.assertIn('tomorrow at 8 AM: call dad', brain.respond('to call dad tomorrow at 8 am').text)
        brain.respond('remind me today at 9 am')
        self.assertIn('today at 5 PM: eat', brain.respond('to eat at 5 pm').text)
        self.assertEqual(self.sent, [])

    def test_timers_alarms_and_short_forms(self):
        brain = self.brain()
        for text, wanted in {'set a 5 minute timer': 'today at 2:05 PM: your timer', 'timer 10 minutes': 'today at 2:10 PM: your timer',
                             'alarm at 6 am': 'tomorrow at 6 AM: your alarm', 'set a 6:30 am alarm': 'tomorrow at 6:30 AM: your alarm',
                             'reminder: buy milk at 7 pm': 'today at 7 PM: buy milk', 'remind me at 8 pm: call Ravi, then Priya':
                             'today at 8 PM: call Ravi, then Priya', 'set a daily 7 am reminder to stretch': 'every day at 7 AM: stretch'}.items():
            with self.subTest(text=text):
                self.assertIn(wanted, brain.respond(text).text)
        self.assertIn('You have 7 reminders', brain.respond('did you set my reminder?').text)  # Facts, not a model's guess.
        self.assertEqual(self.sent, [])

    def test_a_guess_can_be_corrected_and_follow_ups_end(self):
        brain = self.brain()
        self.assertIn('If you meant 6 AM, say "make it 6 AM".', brain.respond('remind me tomorrow at 6 to run').text)
        self.assertIn('tomorrow at 6 AM: run', brain.respond('make it 6 AM').text)
        self.assertIn('tomorrow at 7 AM: run', brain.respond('no, I meant 7').text)
        self.assertEqual(brain.respond('cancel it').text, 'Cancelled: run, tomorrow at 7 AM.')
        brain.respond('remind me to call the bank')
        brain.respond('What is a transistor?')  # Moving on ends the question.
        self.assertEqual(brain.respond('at 6').route, 'model')
        brain.respond('remind me to call the bank')
        self.now += 181
        self.assertEqual(brain.respond('at 6').route, 'model')
        self.assertEqual(self.saved(), [])

    def test_a_reminder_never_reaches_the_cloud(self):
        brain = self.brain()
        for text in ('remind me at 6 to meet quibblezorp', 'remind me to visit flumbox', 'what are my reminders', 'cancel my flumbox reminder',
                     'Suggest a weekend plan', 'private: remind me tomorrow at 9 am to buy zorblat'):
            brain.respond(text)
        self.assertEqual(len(self.sent), 1)
        self.assertNotRegex(json.dumps(self.sent), 'quibblezorp|flumbox|zorblat')
        self.assertNotIn(b'quibblezorp', self.db.read_bytes())

    def test_cancel_removes_only_what_was_named(self):
        brain = self.brain()
        for text in ('remind me at 6 to call the bank', 'remind me at 7 to visit the bank', 'remind me at 8 to eat', 'set an alarm for 9 pm'):
            brain.respond(text)
        self.assertEqual(brain.respond('cancel my bank reminder').text,
                         'Which one? call the bank, today at 6 PM; visit the bank, today at 7 PM.')
        self.assertIn('no reminder like that', brain.respond('cancel all my dentist reminders').text)
        self.assertEqual(len(self.saved()), 4)
        brain.respond('cancel all my alarms')
        self.assertEqual([row['text'] for row in self.saved()], ['call the bank', 'visit the bank', 'eat'])
        brain.respond('cancel all my bank reminders')
        self.assertEqual([row['text'] for row in self.saved()], ['eat'])
        self.assertIn('no reminder like that', brain.respond('cancel the 6 pm reminder').text)
        self.assertEqual(brain.respond('cancel the 8 pm reminder').text, 'Cancelled: eat, today at 8 PM.')

    def test_a_private_prefix_keeps_the_words_off_the_screen(self):
        brain = self.brain()
        for text in ('private: remind me at 6 to call the clinic', 'remind me privately at 7 to call the clinic', 'remind me at 8 to eat'):
            brain.respond(text)
        self.assertEqual([row['private'] for row in self.saved()], [True, True, False])

    def test_secrets_and_long_text_are_refused_but_password_chores_are_fine(self):
        brain = self.brain()
        for text in ('remind me at 6 that my wifi password is fake123', 'remind me at 6 my pin is 4417', 'remind me at 6 to use card 4111 1111 1111 1111'):
            with self.subTest(text=text):
                self.assertIn('Nothing was saved', brain.respond(text).text)
        self.assertIn('too long', brain.respond('remind me at 6 to ' + 'x' * 201).text)
        self.assertEqual(self.saved(), [])
        self.assertIn('change my wifi password', brain.respond('remind me at 6 to change my wifi password').text)

    def test_only_the_verified_owner_can_use_reminders(self):
        self.brain().respond('remind me at 6 to call the bank')
        friend = store.create_person('Fake Friend', 'friend', db_path=self.db)
        for session in (dict(role='stranger', id='', person_id=None, verified_until=0.0), dict(role='friend', person_id=friend)):
            for text in ('what are my reminders', 'cancel all my reminders', 'remind me at 7 to eat'):
                with self.subTest(session=session, text=text):
                    self.assertNotIn('bank', self.brain(**session).respond(text).text)
        refused = self.brain()
        refused.approve = lambda *request: False
        self.assertEqual(refused.respond('what are my reminders').route, 'blocked')
        guest = self.brain(role='stranger', id='', person_id=None, verified_until=0.0)
        guest.request_phone_owner = True
        self.assertEqual(guest.respond('remind me at 7 to eat').route, 'owner-sign-in')  # The desktop asks the phone, then repeats it.
        self.assertEqual([row['text'] for row in self.saved()], ['call the bank'])
        self.assertTrue(issubclass(OwnerSignInRequired, PermissionError))

    def test_limit_and_cancelled_request(self):
        with patch.object(reminders, 'LIMIT', 1):
            brain = self.brain()
            brain.respond('remind me at 6 to call the bank')
            self.assertIn('Cancel some first', brain.respond('remind me at 7 to eat').text)
        stopped = threading.Event()
        stopped.set()
        self.brain().respond('remind me at 8 to sleep', stopped)
        self.assertEqual(len(self.saved()), 1)

    def test_an_older_store_gains_the_table(self):
        with store.store_connection(self.db) as db:
            db.execute('DROP TABLE reminders')
        self.assertEqual(self.brain().respond('reminders').text, 'You have no reminders.')
        self.assertIn('I will remind you', self.brain().respond('remind me at 6 to eat').text)


class RingTests(ReminderFixture):
    def test_due_finish_and_snooze(self):
        brain = self.brain()
        brain.respond('remind me at 3 pm to call the bank')
        brain.respond('remind me every day at 3 pm to stretch')
        self.assertEqual(reminders.board(NOW, db_path=self.db), ([], stamp(2026, 12, 23, 15)))
        self.now = stamp(2026, 12, 23, 15)
        brain = self.brain()  # The first sign-in has expired by now.
        ringing, following = reminders.board(self.now, db_path=self.db)
        self.assertEqual(([row['text'] for row in ringing], following), (['call the bank', 'stretch'], None))
        self.assertIn('call the bank, waiting for you now', brain.respond('what are my reminders').text)
        self.assertEqual(brain.respond('remind me again in 20 minutes').text, 'Okay. I will remind you today at 3:20 PM: call the bank.')
        reminders.finish(ringing[1], self.now, db_path=self.db)
        self.assertEqual([(row['text'], row['due']) for row in self.saved()],
                         [('call the bank', stamp(2026, 12, 23, 15, 20)), ('stretch', stamp(2026, 12, 24, 15))])
        reminders.finish(self.saved()[0], self.now, db_path=self.db)
        self.assertEqual([row['text'] for row in self.saved()], ['stretch'])
        self.assertIn('No reminder is waiting', brain.respond('snooze').text)

    def test_missed_repeats_ring_once_then_continue(self):
        self.brain().respond('remind me every day at 8 am to stretch')
        later = stamp(2026, 12, 28, 10)
        ringing, _ = reminders.board(later, db_path=self.db)
        self.assertEqual(len(ringing), 1)
        reminders.finish(ringing[0], later, db_path=self.db)
        self.assertEqual(self.saved()[0]['due'], stamp(2026, 12, 29, 8))

    def test_what_is_said_aloud(self):
        row = dict(text='call the bank', due=NOW, private=False)
        secret = dict(text='call the clinic', due=NOW, private=True)
        self.assertEqual(reminders.ring([row], NOW), 'Reminder: call the bank.')
        self.assertEqual(reminders.ring([row], NOW + DAY), 'Reminder from yesterday at 2 PM: call the bank.')
        self.assertEqual(reminders.ring([row, dict(row, text='eat')], NOW), 'You have 2 reminders: call the bank; eat.')
        self.assertNotIn('clinic', reminders.ring([row, secret], NOW))
        self.assertIn('clinic', reminders.ring([secret], NOW, owner=True))
        self.assertNotRegex(reminders.ring([row, secret], NOW, locked=True, owner=True), 'bank|clinic')

    def test_an_inactive_owner_is_never_rung(self):
        self.brain().respond('remind me at 3 pm to call the bank')
        with store.store_connection(self.db) as db:
            db.execute('UPDATE people SET active=0')
        self.assertEqual(reminders.board(NOW + DAY, db_path=self.db)[0], [])


class PhoneReminderTests(PhoneTests):
    def setUp(self):
        super().setUp()
        self.verify = lambda: next(iter(self.app.sessions.values())).update(owner_until=self.now + 300)

    def test_reminders_from_phone_chat_need_verification_and_stay_off_the_model(self):
        self.assertIn('Verify owner', self.ask('remind me tomorrow at 9 am to call quibblezorp'))
        self.verify()
        first = self.ask('remind me tomorrow at 9 am to call quibblezorp')
        self.assertIn('tomorrow at 9 AM: call quibblezorp', first)
        self.assertIn('not on this phone', first)
        self.assertIn('When should I remind you?', self.ask('remind me to visit flumbox'))
        self.assertIn('visit flumbox', self.ask('tomorrow at 5 pm'))
        listed = self.ask('what are my reminders')
        self.assertIn('You have 2 reminders', listed)
        self.assertNotIn('this phone', listed)
        self.assertIn('Cancelled: visit flumbox', self.ask('cancel my flumbox reminder'))
        self.assertEqual(self.sent, [])
        self.ask('Suggest a plan')
        self.assertNotRegex(json.dumps(self.sent), 'quibblezorp|flumbox')

    def test_phone_verified_desktop_session_needs_no_second_approval(self):
        brain = self.brain(owner_binding=binding(self.passkey))
        brain.approve = Mock(return_value=False)
        self.assertIn('I will remind you', brain.respond('remind me tomorrow at 9 am to call the bank').text)
        brain.approve.assert_not_called()


for inherited in dir(PhoneTests):
    if inherited.startswith('test_'):
        setattr(PhoneReminderTests, inherited, None)  # These already run in test_body_memory_hearing.


class CardTests(ReminderFixture):
    """The desktop card, with a pretend desktop and voice."""
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QObject
        from PySide6.QtWidgets import QApplication
        from desktop.reminders import ReminderAlerts
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setQuitOnLastWindowClosed(False)

        class Desk(QObject):
            brain_busy = first_run_setup = False
            spoken, listener_phase = True, 'standby'
        self.desk = Desk()
        self.desk.brain = self.brain()
        self.desk.speech = Mock(busy=False, pending=None)
        self.desk.wake_timer = Mock(isActive=lambda: False)
        self.heard = []
        self.desk.speak_reply = self.heard.append
        self.alerts = ReminderAlerts(self.desk, autostart=False)
        self.addCleanup(self.alerts.shutdown)

    def look(self):
        from PySide6.QtCore import QEventLoop, QTimer
        self.alerts.tick()
        loop, poll = QEventLoop(), QTimer()
        poll.timeout.connect(lambda: self.alerts.reading or loop.quit())
        poll.start(5)
        QTimer.singleShot(10000, loop.quit)
        loop.exec()
        self.assertFalse(self.alerts.reading)

    def test_ring_done_and_repeat(self):
        self.desk.brain.respond('remind me at 3 pm to call the bank')
        self.look()
        self.assertFalse(self.alerts.card.isVisible())
        self.now = stamp(2026, 12, 23, 15)
        self.look()
        self.assertTrue(self.alerts.card.isVisible())
        self.assertEqual((self.alerts.card.what.text(), self.heard), ('call the bank', ['Reminder: call the bank.']))
        self.look()
        self.assertEqual(len(self.heard), 1)
        self.alerts.said = {key: (times, moment - 301, hidden) for key, (times, moment, hidden) in self.alerts.said.items()}
        self.look()
        self.look()
        self.assertEqual(len(self.heard), 2)  # Once more after five minutes, then it waits quietly.
        self.alerts.card.buttons[0].click()
        self.look()
        self.assertFalse(self.alerts.card.isVisible())
        self.assertEqual(self.saved(), [])

    def test_unchanged_store_is_not_opened_again(self):
        self.desk.brain.respond('remind me at 3 pm to call the bank')
        self.look()
        with patch.object(reminders, 'board', side_effect=AssertionError('opened')) as board:
            self.look()
            board.assert_not_called()
        self.brain().respond('remind me at 2:30 pm to eat')  # Such as from Phone Chat.
        self.look()
        self.assertEqual(self.alerts.following, stamp(2026, 12, 23, 14, 30))

    def test_voice_answers_only_while_a_card_waits(self):
        for text in ('done', 'snooze', 'okay done'):
            self.assertFalse(self.alerts.handle(text))
        self.desk.brain.respond('remind me at 3 pm to call the bank')
        self.now = stamp(2026, 12, 23, 15)
        self.look()
        for text in ('stop', 'what is a transistor', 'well done sachin'):
            self.assertFalse(self.alerts.handle(text))
        self.assertEqual(self.alerts.handle('Snooze for 20 minutes.'), 'Okay, today at 3:20 PM.')
        self.look()
        self.assertEqual(self.saved()[0]['due'], self.now + 1200)
        self.now += 1200
        self.look()
        self.assertEqual(self.alerts.handle('Okay, done.'), 'Okay, done.')
        self.look()
        self.assertEqual(self.saved(), [])

    def test_it_waits_for_a_conversation_and_hides_private_words(self):
        self.desk.brain.respond('remind me privately at 3 pm to call the clinic')
        self.now = stamp(2026, 12, 23, 15)
        self.desk.brain.session = Session(id='guest')
        self.desk.brain_busy = True
        self.look()
        self.assertEqual((self.heard, self.alerts.card.isVisible()), ([], True))
        self.assertNotIn('clinic', self.alerts.card.what.text())
        self.desk.brain_busy = False
        self.look()
        self.assertEqual(self.heard, ['You have a private reminder. Sign in to see it.'])

    def test_locked_laptop_says_nothing_private_then_repeats_when_unlocked(self):
        self.desk.brain.respond('remind me at 3 pm to call the bank')
        self.now = stamp(2026, 12, 23, 15)
        with patch('desktop.reminders.locked', return_value=True):
            self.look()
            self.look()
        self.assertEqual(self.heard, ['You have a reminder. Unlock the laptop to see it.'])
        self.look()
        self.look()
        self.assertEqual(self.heard[1:], ['Reminder: call the bank.'])

    def test_storage_trouble_keeps_the_card_and_escape_does_not_close_it(self):
        self.desk.brain.respond('remind me at 3 pm to call the bank')
        self.now = stamp(2026, 12, 23, 15)
        self.look()
        self.alerts.card.reject()
        with patch.object(reminders, 'finish', side_effect=sqlite3.OperationalError('busy')):
            self.alerts.card.buttons[0].click()
            self.look()
        self.assertTrue(self.alerts.card.isVisible())
        self.assertTrue(self.alerts.card.buttons[0].isEnabled())
        self.alerts.card.buttons[0].click()
        self.look()
        self.assertEqual(self.saved(), [])


del Fixture, PhoneTests

if __name__ == '__main__':
    unittest.main()
