"""Conversation checks through the desktop brain and the simulated laptop-hosted phone."""
import datetime
from unittest.mock import patch

from test_jarvis_phone import PhoneWorld, VERIFY


class StudyConversationTests(PhoneWorld):
    def desktop(self, words):
        return self.say(words).text

    def draft(self, ask):
        self.assertIn('Which subject', ask('Buddy, tomorrow I have an exam.'))
        self.assertIn('How many chapters', ask('Computer networks.'))
        proposal = ask('Five, but I already finished two.')
        self.assertIn('remaining 3 chapters', proposal)
        self.assertIn('Should I add', proposal)
        self.assertEqual(self.state()[:2], ({}, {}))
        return proposal

    def finish(self, ask):
        proposal = self.draft(ask)
        self.assertEqual(ask('resume'), proposal)
        self.assertIn('What time today', ask('Yeah, and remind me after dinner.'))
        alarms, tasks = self.state()[:2]
        self.assertFalse(alarms)
        self.assertEqual(len(tasks), 3)
        self.assertIn('Include AM or PM', ask('8'))
        self.assertIn('8 PM', ask('at 8 PM'))
        alarms, after = self.state()[:2]
        self.assertEqual(after, tasks)
        self.assertEqual(len(alarms), 1)
        alarm = next(iter(alarms.values()))
        self.assertIn('computer networks', alarm['text'])
        self.assertEqual(datetime.datetime.fromtimestamp(alarm['due']).hour, 20)
        self.assertEqual(self.chats, [])

    def test_desktop(self):
        self.finish(self.desktop)

    def test_spoken_phone(self):
        self.finish(lambda words: self.ask(words, spoken=True))
        self.assertEqual(self.session['history'], [])

    def test_retry_time_without_resaving(self):
        self.draft(self.ask)
        self.assertIn('valid time', self.ask('yes and remind me at 99 pm'))
        tasks = self.state()[1]
        self.assertEqual(len(tasks), 3)
        for invalid in ('8:90 pm', '8 am'):
            self.assertIn('valid time', self.ask(invalid))
            self.assertFalse(self.state()[0])
        self.assertIn('8 PM', self.ask('8 pm'))
        self.assertEqual(self.state()[1], tasks)
        self.assertEqual(len(self.state()[0]), 1)

    def test_correct_before_approval(self):
        self.draft(self.ask)
        self.assertIn('remaining 2 chapters', self.ask('Actually, I finished three'))
        self.assertIn('physics exam', self.ask('I meant physics'))
        self.assertEqual(self.state()[:2], ({}, {}))
        self.assertIn('Added', self.ask('yes'))
        self.assertTrue(all('physics' in row['text'] for row in self.state()[1].values()))

    def check_date_correction(self, ask):
        self.draft(ask)
        revised = ask('Actually, the exam is on Friday')
        self.assertIn('Friday', revised)
        self.assertIn('Should I add', revised)
        self.assertEqual(self.state()[:2], ({}, {}))
        self.assertIn('future exam date', ask('Actually, the exam is today'))
        self.assertIn('8 PM', ask('yes and remind me at 8 pm'))
        alarms, planned = self.state()[:2]
        self.assertEqual(len(alarms), 1)
        self.assertTrue(planned)
        ask('yes')
        self.assertEqual(self.state()[:2], (alarms, planned))

    def test_date_correction_replans_before_desktop_approval(self):
        self.check_date_correction(self.desktop)

    def test_date_correction_replans_before_phone_approval(self):
        self.check_date_correction(self.ask)

    def test_project_help_discards_a_stale_study_approval(self):
        self.draft(self.ask)
        self.assertIn('What are you working on', self.ask('Can you help me with my project?'))
        self.ask('yes')
        self.assertEqual(self.state()[:2], ({}, {}))

    def test_invalid_or_cancelled(self):
        self.draft(self.desktop)
        self.assertIn('in total', self.desktop('Actually five chapters, six done'))
        self.desktop('no')
        self.desktop('yes')
        self.assertEqual(self.state()[:2], ({}, {}))

    def test_phone_session_and_expiry(self):
        self.draft(self.ask)
        first = self.token
        self.sign_in('b' * 43)
        self.ask('yes')
        self.token = first
        self.session['owner_until'] = 0
        self.assertIn(VERIFY, self.ask('yes'))
        self.session['owner_until'] = self.now + 300
        self.ask('yes')
        self.assertEqual(self.state()[:2], ({}, {}))

    def test_timeout_and_topic_change(self):
        self.draft(self.desktop)
        self.now += 181
        self.assertIn('expired', self.desktop('yes'))
        self.draft(self.desktop)
        self.desktop('show my tasks')
        self.desktop('yes')
        self.assertEqual(self.state()[:2], ({}, {}))

    def test_failed_plan_never_creates_reminder(self):
        self.draft(self.ask)
        with patch('brain.tasks.change', side_effect=OSError('fixture')):
            self.ask('yes and remind me at 8 pm')
        self.assertEqual(self.state()[:2], ({}, {}))

    def test_tamil_and_tanglish(self):
        for start, subject, counts, expected in (
            ('நாளை எனக்கு தேர்வு', 'கணிதம்', 'ஐந்து இரண்டு முடித்தேன்', 'இன்னும் 3'),
            ('Naalaikku enakku exam irukku', 'Maths', 'anju chapters rendu mudichiten', 'Innum 3'),
        ):
            with self.subTest(start=start):
                self.ask(start)
                self.ask(subject)
                self.assertIn(expected, self.ask(counts))
                self.ask('vendam')
                self.assertEqual(self.state()[:2], ({}, {}))
        self.assertEqual(self.chats, [])

    def test_normal_plan_correction_and_repeat(self):
        self.desktop('make a plan for my physics exam in 5 days')
        initial = self.desktop('chapters 1 to 3')
        self.assertIn('Should I add', initial)
        self.assertEqual(self.desktop('repeat that'), initial)
        revised = self.desktop('actually chapters 4 to 6')
        self.assertIn('chapter 4', revised)
        self.assertNotIn('chapter 1', revised)
        self.assertEqual(self.state()[:2], ({}, {}))

    def test_tamil_correction_and_reminder_on_phone(self):
        for message in ('எனக்கு நாளைக்கு தேர்வு இருக்கு', 'பாடம் கணிதம்', 'மொத்தம் ஐந்து அத்தியாயங்கள், இரண்டு முடிச்சேன்'):
            proposal = self.ask(message, spoken=True)
        self.assertIn('இன்னும் 3', proposal)
        self.assertIn('இன்னும் 2', self.ask('இல்லை, மூன்று முடித்தேன்', spoken=True))
        self.assertIn('எத்தனை மணிக்கு', self.ask('சரி நினைவூட்டு சாப்பிட்ட பிறகு', spoken=True))
        self.assertIn('8 PM', self.ask('இரவு எட்டு மணிக்கு', spoken=True))
        alarms, tasks = self.state()[:2]
        self.assertEqual(len(alarms), 1)
        self.assertEqual(len(tasks), 3)
        self.assertFalse(self.chats)

    def test_tanglish_correction_and_reminder_on_desktop(self):
        self.desktop('Enakku naalaikku test irukku')
        self.desktop('subject maths')
        proposal = self.desktop('motham aindhu units, rendu mudichitten')
        self.assertIn('Innum 3 chapters', proposal)
        self.assertIn('Innum 2 chapters', self.desktop('Illa, moonru mudichitten'))
        self.assertIn('8 PM', self.desktop('aama remind pannunga iravu ettu mani'))
        self.assertEqual(len(self.state()[0]), 1)
        self.assertEqual(len(self.state()[1]), 3)
