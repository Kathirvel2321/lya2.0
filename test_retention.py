"""How long spoken notes stay. Uses a fake owner, temporary storage and no network."""
import datetime
from pathlib import Path
import unittest
from unittest.mock import patch

from brain import notes, retention
from brain.spoken_memory import owner_note, parse
from storage import store
from test_body_memory_hearing import Fixture

TODAY = datetime.date(2026, 12, 23)  # A Wednesday.
NOON = datetime.datetime(2026, 12, 23, 12).timestamp()
DAY = 86400


class DateTests(unittest.TestCase):
    def last(self, text):
        found, _ = retention.dates(retention.clean(text), TODAY)
        return max(found) if found else None

    def test_dates_resolve_to_the_last_day_they_can_mean(self):
        for text, month, day, year in (
                ('on Friday', 12, 25, 2026), ('next Monday', 1, 4, 2027), ('tomorrow', 12, 24, 2026),
                ('day after tomorrow', 12, 25, 2026), ('this weekend', 12, 27, 2026), ('on 14 March', 3, 14, 2027),
                ('on the twenty ninth of December', 12, 29, 2026), ('January 3rd', 1, 3, 2027),
                ('5/1/2027', 1, 5, 2027), ('in two weeks', 1, 6, 2027), ('next month', 1, 31, 2027),
                ('in March', 3, 31, 2027), ('29 February 2028', 2, 29, 2028)):
            with self.subTest(text=text):
                self.assertEqual(self.last(text), datetime.date(year, month, day))

    def test_times_impossible_dates_and_past_years_are_not_events(self):
        for text in ('31 February 2027', 'in June 2024', 'version 3', '45/99', 'I may go'):
            with self.subTest(text=text):
                self.assertIsNone(self.last(text))


class DecisionTests(unittest.TestCase):
    def kind(self, text):
        return retention.kind(text, TODAY)[0]

    def test_lasting_facts_are_never_given_an_end(self):
        for text in ("my sister's birthday is on Friday", 'I am allergic to penicillin', 'I prefer short answers',
                     'I have tuition every Tuesday', 'my father died this month', 'I joined the company today',
                     'we moved to Salem this week', 'the gas agency number is 0422 000000',
                     'my new address from next month is 4 Park Street'):
            with self.subTest(text=text):
                self.assertEqual(self.kind(text), 'lasting')

    def test_events_and_passing_details_end(self):
        self.assertEqual(retention.kind('my exam is on 11 January', TODAY), ('event', datetime.date(2027, 1, 11)))
        self.assertEqual(self.kind('my flight is booked for Friday'), 'event')
        self.assertEqual(self.kind("my friend's birthday party is on Saturday"), 'event')
        self.assertEqual(self.kind('I parked my car on level 3'), 'moment')
        self.assertEqual(self.kind('I left my notebook in the seminar hall'), 'moment')
        self.assertEqual(self.kind('to call the bank'), 'season')

    def test_valuables_and_standing_instructions_are_kept(self):
        for text in ('I kept my passport in the steel cupboard', 'I left the spare key at the shop', 'to call me boss',
                     'to ask me before deleting files', 'to speak slowly', 'I left my job in the city'):
            with self.subTest(text=text):
                self.assertEqual(self.kind(text), 'lasting')

    def test_unknown_words_are_kept(self):
        for text in ('zxqv blorp', 'வணக்கம்', '42', '!'):
            with self.subTest(text=text):
                self.assertEqual(self.kind(text), 'lasting')

    def test_practice_sentences_lose_no_lasting_fact(self):
        folder = Path(__file__).parent / 'review' / '2026-12-23-smart-forgetting'
        for path in sorted(folder.glob('practice-*.txt')):
            section = ''
            for line in path.read_text(encoding='utf-8').splitlines():
                if line.startswith('['):
                    section = line
                elif section == '[lasting]' and line:
                    with self.subTest(text=line):
                        self.assertEqual(self.kind(line), 'lasting')


class SpokenRetentionTests(Fixture):
    def setUp(self):
        super().setUp()
        self.now = NOON

    def rows(self):
        return notes.everyday(self.owner, db_path=self.db, now=self.now)

    def save_note(self, brain, text):
        self.assertIn('as a private note?', brain.respond(text).text)
        return brain.respond('yes')

    def test_event_is_kept_a_week_after_it_and_then_deleted(self):
        brain = self.brain()
        said = self.save_note(brain, 'Remember that my exam is on Friday').text
        self.assertIn('until 1 January 2027, a week after it is over: my exam is on Friday', said)
        self.assertIn('keep it forever', said)
        self.assertIn('on 1 January 2027', brain.respond('What will you forget?').text)
        self.now += 9 * DAY + 11 * 3600  # 11 pm on the last day.
        self.assertEqual(len(self.rows()), 1)
        self.now += 2 * 3600
        self.assertEqual(self.rows(), [])
        self.assertEqual(notes.expire_all(db_path=self.db, now=self.now), 1)
        self.assertEqual(notes.expire_all(db_path=self.db, now=self.now), 0)
        self.assertEqual(self.sent, [])

    def test_owner_words_beat_the_decision(self):
        self.assertEqual(parse('always remember that my exam is on Friday', NOON).retention, 'permanent')
        request = parse('remember for two weeks that my name is Arun', NOON)
        self.assertEqual((request.value, retention.day_of(request.until, NOON)), ('my name is Arun', '6 January 2027'))
        self.assertEqual(parse('remember until Friday: my desk is in the hall', NOON).kept, 'until 25 December')

    def test_keep_forever_by_name_or_newest(self):
        brain = self.brain()
        self.save_note(brain, 'Remember that my exam is on Friday')
        self.save_note(brain, 'Remember that my interview is on Monday')
        self.assertIn('until you ask me to forget it: my interview', brain.respond('keep it forever').text)
        self.assertIn('my exam', brain.respond('Keep my exam note forever').text)
        self.assertIn('Nothing.', brain.respond('what will you forget').text)
        self.assertIn('no saved note', brain.respond('keep my holiday note forever').text)
        self.assertEqual([row['expires_at'] for row in self.rows()], [None, None])

    def test_limit_needs_the_same_approval_as_forgetting(self):
        asked = []
        brain = self.brain()
        self.save_note(brain, 'Remember that I like tea')
        brain.approve = lambda action, *rest: asked.append(action) or False
        self.assertEqual(brain.respond('keep it for a week').route, 'blocked')
        self.assertEqual((asked, self.rows()[0]['expires_at']), (['memory_forget'], None))
        brain.approve = lambda *request: True
        self.assertIn('until 30 December: I like tea', brain.respond('keep it for a week').text)
        self.assertIn('until 25 December', brain.respond('forget it after Friday').text)

    def test_moved_event_moves_its_end_but_never_shortens_it(self):
        brain = self.brain()
        self.save_note(brain, 'Remember that my exam is on 5 January')
        self.assertIn('until 27 January 2027', brain.respond('correct exam = my exam is on 20 January').text)
        later = self.rows()[0]['expires_at']
        brain.respond('correct exam = my exam is on 2 January')
        self.assertEqual(self.rows()[0]['expires_at'], later)
        brain.respond('remember short desk = on Friday')
        self.assertIn('expiry preserved', brain.respond('correct desk = on 20 January').text)

    def test_other_people_projects_and_protected_records_are_untouched(self):
        other = store.create_person('Fake Friend', 'trusted', db_path=self.db)
        theirs = notes.save(other, 'plan', 'fake', 'short', db_path=self.db, now=self.now)
        project = notes.save(self.owner, 'plan', 'fake', 'long', db_path=self.db, now=self.now, project_id='atlas')
        self.assertEqual(notes.timed(self.owner, db_path=self.db, now=self.now), [])
        for row in (theirs, project):
            self.assertFalse(notes.set_expiry(self.owner, row['id'], None, db_path=self.db, now=self.now))

    def test_phrases_stay_private_and_ordinary_talk_is_left_alone(self):
        for text in ('what will you forget?', 'keep it forever', 'forget it after Friday'):
            self.assertTrue(owner_note(text))
        for text in ('keep it for me', 'keep the change', 'forget it', 'keep the door open until it cools down',
                     'what will you do tomorrow?', 'never forget that'):
            with self.subTest(text=text):
                self.assertIsNone(parse(text, NOON))

    def test_missing_store_is_not_created_by_the_hourly_check(self):
        missing = self.db.with_name('missing.enc')
        try:
            notes.expire_all(db_path=missing, now=self.now)
        except Exception:
            pass
        self.assertFalse(missing.exists())

    def test_nothing_is_sent_or_trained_from_notes(self):
        with patch('socket.socket', side_effect=AssertionError('network')):
            before = retention.MODEL.read_bytes()
            self.save_note(self.brain(), 'Remember that my cousin lives in Madurai')
        self.assertEqual((self.sent, retention.MODEL.read_bytes()), ([], before))


if __name__ == '__main__':
    unittest.main()
