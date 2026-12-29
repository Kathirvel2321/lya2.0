"""About me: only approved, non-private sentences may reach the named chat provider."""
import json
import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from brain import about_me, notes
from brain.about_me import parse, private_reason
from cloud.desktop_connections import PublicModel
from security.owner_push import binding
from storage import store
from test_body_memory_hearing import Fixture, PhoneTests

GROQ = 'https://api.groq.com/openai/v1/chat/completions'


def save_note(brain, text):
    preview = brain.respond(text).text
    if 'as a private note?' not in preview:
        raise AssertionError(preview)
    return brain.respond('yes')


class WordTests(unittest.TestCase):
    def test_private_topics_and_other_people_cannot_be_shared(self):
        for text in ('I am allergic to nuts', 'my sister studies law', 'I have a loan', 'my number is 98400 00000',
                     'I am a Muslim', 'my birthday is 4 May', 'Ravi likes cricket', 'my mail is fake@example.com',
                     'my friend is moody', 'I take medicine', 'x' * 200, 'i’m scared of my boss'):
            with self.subTest(text=text):
                self.assertTrue(private_reason(text))
        for text in ('I see a counsellor', 'I was bullied', 'something odd happened', 'எனக்கு தேநீர் பிடிக்கும்'):
            self.assertTrue(private_reason(text))  # Anything unclear stays.
        self.assertTrue(private_reason('I like tea', 'private'))
        for text in ('my name is Arun', 'I am studying robotics', 'I prefer short answers', 'My goal: start a company'):
            with self.subTest(text=text):
                self.assertEqual(private_reason(text), '')

    def test_phrases(self):
        for text, wanted in {
                'What do you know about me?': ('know', ''), 'Hey Lya, tell me everything you know about me': ('know', ''),
                'what do you remember about me': ('know', ''), 'about me': ('know', ''),
                'use it in chat': ('use', ''), 'You can use my goal in chat.': ('use', 'goal'),
                'let Groq see my name note': ('use', 'name'), 'use everything in chat': ('know', ''),
                "don't use it in chat": ('stop', ''), 'stop using my goal in chat': ('stop', 'goal'),
                "don't use anything about me in chat": ('stop', 'all'), 'keep my goal on the laptop': ('stop', 'goal')}.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text), wanted)
        for text in ('what do you know about cats', 'use python in chat apps', 'tell me about memory', 'use it', 'who are you'):
            with self.subTest(text=text):
                self.assertIsNone(parse(text))

    def test_questions_use_the_owners_words_only_when_all_match(self):
        rows = [dict(text=text) for text in ('I am studying robotics', 'I like tea', 'Ravi likes rock music',
                                             'I parked my car on level 3', 'I live in Salem')]
        for question, wanted in {'What am I studying?': 'robotics', 'what do I like': 'I like tea.', 'Where do I live?': 'Salem',
                                 'where did I park my car?': 'level 3', 'Do you know what I am studying these days?': 'robotics',
                                 'What am I doing wrong?': '', 'What music do I like?': '', 'What do I do?': '',
                                 'How do I study better?': '', 'Tell me about robotics': ''}.items():
            with self.subTest(question=question):
                self.assertIn(wanted, about_me.answer(question, rows))
                self.assertEqual(bool(wanted), bool(about_me.answer(question, rows)))


class ChatFixture(Fixture):
    def setUp(self):
        super().setUp()
        self.asked, self.payloads = [], []

        def provider(url, key, payload=None):
            self.payloads.append((url, json.dumps(payload, ensure_ascii=False)))
            return {'choices': [{'message': {'content': 'Mock reply.'}}]}
        for change in (patch('cloud.desktop_connections._json', provider),
                       patch('security.provider_credentials.read', return_value='fake-key')):
            change.start()
            self.addCleanup(change.stop)

    def chat_brain(self, provider='GROQ_API_KEY', **session):
        brain = self.brain(**session)
        brain.client = PublicModel(provider)
        brain.approve = lambda action, text, who: self.asked.append((action, text)) or True
        return brain

    def sent_text(self):
        return ' '.join(payload for _, payload in self.payloads)

    def facts(self, name='Groq'):
        return about_me.facts(self.owner, name, db_path=self.db, now=self.now)


class SharingTests(ChatFixture):
    def test_practice_and_final_sentences(self):
        from pathlib import Path
        for path in sorted((Path(__file__).parent / 'review' / '2026-12-23-about-me').glob('*.txt')):
            private = False
            for line in path.read_text(encoding='utf-8').splitlines():
                if line.startswith('['):
                    private = line.startswith('[must')
                elif private and line:
                    with self.subTest(text=line):
                        self.assertTrue(private_reason(line))

    def test_only_the_approved_sentence_reaches_groq(self):
        brain = self.chat_brain()
        self.assertIn('Say "use it in chat" if Groq may see it.', save_note(brain, 'Remember that my sister studies flumboxes').text
                      + save_note(brain, 'Remember that I am studying quibbleology').text)
        save_note(brain, 'Remember that I like zorblats')
        brain.respond('Suggest a weekend plan')
        self.assertNotRegex(self.sent_text(), 'quibbleology|zorblats|flumboxes')
        self.assertEqual(brain.respond('Use my quibbleology note in chat').text,
                         'Now I can use this in chat with Groq: I am studying quibbleology.')
        self.assertEqual(self.asked[-1], ('memory_share', 'Let Groq see this fact about you in normal chat:\n\n'
                                                          '• I am studying quibbleology'))
        self.payloads.clear()
        answer = brain.respond('Suggest a weekend plan')
        self.assertIn('about_owner', answer.stages)
        self.assertEqual([url for url, _ in self.payloads], [GROQ])
        self.assertIn('I am studying quibbleology', self.sent_text())
        self.assertNotRegex(self.sent_text(), 'zorblats|flumboxes')

    def test_refused_approval_and_private_facts_share_nothing(self):
        brain = self.chat_brain()
        save_note(brain, 'Remember that I am studying robotics')
        brain.approve = lambda action, *rest: action != 'memory_share'
        self.assertEqual(brain.respond('use it in chat').route, 'blocked')
        self.assertEqual(self.facts(), [])
        brain = self.chat_brain()
        save_note(brain, 'Remember that my mother likes robotics')
        self.assertIn('keep that on this laptop, because it is family', brain.respond('use it in chat').text)
        self.assertNotIn('memory_share', [action for action, _ in self.asked])
        row = notes.everyday(self.owner, db_path=self.db, now=self.now)[-1]
        with self.assertRaises(ValueError):  # The store refuses even if a caller skips the first check.
            about_me.approve(self.owner, 'Groq', {row['id']: 'my mother likes robotics'}, db_path=self.db, now=self.now)

    def test_edit_provider_change_expiry_and_forget_end_sharing(self):
        brain = self.chat_brain()
        for text in ('my goal is to build robots', 'my demo is on Friday'):
            save_note(brain, 'Remember that ' + text)
            brain.respond('use it in chat')
        self.assertEqual(self.facts(), ['my goal is to build robots', 'my demo is on Friday'])
        self.assertEqual(self.facts('OpenAI'), [])
        brain.respond('correct goal = my goal is to sell robots')
        self.assertEqual(self.facts(), ['my demo is on Friday'])
        self.now += 30 * 86400
        self.assertEqual(self.facts(), [])
        self.now -= 30 * 86400
        brain.respond('forget my demo')
        with store.store_connection(self.db, read_only=True) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM chat_facts').fetchone()[0], 1)  # Only the stale edit.

    def test_withdrawal_also_clears_old_answers(self):
        brain = self.chat_brain()
        save_note(brain, 'Remember that I am studying quibbleology')
        brain.respond('use it in chat')
        brain.respond('Suggest a plan')
        self.assertTrue(brain.history)
        brain.history[-1]['content'] = 'Since you study quibbleology, rest.'
        self.assertIn('stays on the laptop now', brain.respond("don't use it in chat").text)
        self.payloads.clear()
        brain.respond('Suggest another plan')
        self.assertNotIn('quibbleology', self.sent_text())
        self.assertEqual(self.facts(), [])

    def test_other_routes_and_people_never_get_facts(self):
        brain = self.chat_brain()
        save_note(brain, 'Remember that I am studying quibbleology')
        brain.respond('use it in chat')
        self.payloads.clear()
        local = Mock(return_value='Mock.')
        brain.researcher = lambda text, **limits: []
        brain.respond('Research the latest battery sources')
        brain.private_mode, brain.local_client = True, local
        brain.respond('Suggest a plan')
        brain.private_mode = False
        self.now += 901
        brain.respond('Suggest a plan')  # The owner session has ended.
        self.chat_brain(role='stranger', id='', person_id=None, verified_until=0.0).respond('Suggest a plan')
        friend = store.create_person('Fake Friend', 'friend', db_path=self.db)
        self.chat_brain(role='friend', person_id=friend, verified_until=self.now + 900).respond('What do I study?')
        self.assertNotIn('quibbleology', self.sent_text())
        store_person = about_me.facts(friend, 'Groq', db_path=self.db, now=self.now)
        self.assertEqual(store_person, [])

    def test_changed_sentence_between_screen_and_approval_is_refused(self):
        brain = self.chat_brain()
        saved = notes.save(self.owner, 'goal', 'my goal is to teach', 'permanent', db_path=self.db, now=self.now)

        def edit(action, text, session):
            if action == 'memory_share':
                notes.save(self.owner, 'goal', 'my goal is to travel', correct=True, db_path=self.db, now=self.now)
            return True
        brain.approve = edit
        with self.assertRaises(ValueError):
            about_me.share(brain, {saved['id']: 'my goal is to teach'})
        self.assertEqual(self.facts(), [])

    def test_limits_keep_every_sentence_visible_for_approval(self):
        chosen = {}
        for number in range(about_me.MAX_FACTS + 1):
            text = f'I like thing {number} ' + 'x' * (about_me.MAX_TEXT - 20)
            chosen[notes.save(self.owner, f'thing {number}', text, 'permanent', db_path=self.db, now=self.now)['id']] = text
        with self.assertRaises(ValueError):
            about_me.approve(self.owner, 'Groq', chosen, db_path=self.db, now=self.now)
        self.assertEqual(self.facts(), [])
        with self.assertRaisesRegex(ValueError, 'up to 6'):
            about_me.share(self.chat_brain(), chosen)
        self.assertEqual(self.asked, [])

    def test_listing_and_old_store_without_the_table(self):
        brain = self.chat_brain()
        self.assertIn('not told me', brain.respond('What do you know about me?').text)
        with store.store_connection(self.db) as db:
            db.execute('DROP TABLE chat_facts')
        save_note(brain, 'Remember that I like tea')
        save_note(brain, 'Remember that my friend Ravi likes cricket')
        brain.respond('use my tea note in chat')
        self.assertEqual(brain.respond('What do you know about me?').text,
                         'You told me: my friend Ravi likes cricket; I like tea. I use 1 of these in chat with Groq.')
        self.assertEqual(self.payloads, [])


class PhoneVerifiedTests(PhoneTests):
    """Facts on the phone, and local answers in a phone-verified desktop session."""
    def test_question_about_me_is_answered_on_the_laptop(self):
        brain = self.brain(owner_binding=binding(self.passkey))
        brain.approve = lambda *request: False
        save_note(brain, 'Remember that my sister studies law')
        save_note(brain, 'Remember that I am studying robotics')
        self.assertEqual(brain.respond('What am I studying?').text, 'You told me: I am studying robotics.')
        self.assertEqual(self.sent, [])
        self.assertEqual(brain.respond('What am I doing wrong?').route, 'model')

    def test_phone_chat_gets_approved_facts_and_forgets_them_when_withdrawn(self):
        saved = notes.save(self.owner, 'study', 'I am studying quibbleology', 'permanent', db_path=self.db, now=self.now)
        self.ask('Suggest a plan')
        self.assertNotIn('quibbleology', json.dumps(self.sent))
        about_me.approve(self.owner, 'Groq', {saved['id']: 'I am studying quibbleology'}, db_path=self.db, now=self.now)
        self.ask('Suggest a plan')
        self.assertIn('quibbleology', json.dumps(self.sent))
        session = next(iter(self.app.sessions.values()))
        session['history'] = [dict(role='user', content='Hi'), dict(role='assistant', content='You study quibbleology.')]
        about_me.withdraw(self.owner, db_path=self.db)
        self.sent.clear()
        self.ask('Suggest a plan')
        self.assertNotIn('quibbleology', json.dumps(self.sent))

    def test_phone_requests_about_me_stay_local_and_cannot_share(self):
        self.assertIn('Verify owner', self.ask('What do you know about me?'))
        next(iter(self.app.sessions.values()))['owner_until'] = self.now + 300
        self.assertIn('as a private note?', self.ask('Remember that I like tea'))
        self.assertIn('I will remember', self.ask('yes'))
        self.assertIn('I like tea', self.ask('What do you know about me?'))
        self.assertIn('on the laptop', self.ask('Use it in chat'))
        self.assertEqual((self.sent, about_me.facts(self.owner, 'Groq', db_path=self.db, now=self.now)), ([], []))


for inherited in dir(PhoneTests):
    if inherited.startswith('test_'):
        setattr(PhoneVerifiedTests, inherited, None)  # These already run in test_body_memory_hearing.


class ScreenTests(ChatFixture):
    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setQuitOnLastWindowClosed(False)
        from desktop.about_me import AboutMeDialog
        self.live = self.chat_brain()
        self.dialog = AboutMeDialog(self.live)
        self.addCleanup(self.dialog.deleteLater)
        self.addCleanup(self.dialog.reject)
        self.dialog.show()

    def settle(self):
        from PySide6.QtCore import QEventLoop, QTimer
        loop = QEventLoop()  # A real event loop lets the worker thread run at full speed.
        poll = QTimer()
        poll.timeout.connect(lambda: self.dialog.busy or loop.quit())
        poll.start(5)
        QTimer.singleShot(10000, loop.quit)
        loop.exec()
        self.assertFalse(self.dialog.busy, 'The About me screen did not finish.')

    def tell(self, start, rest):
        self.dialog.starter.setCurrentText(start)
        self.dialog.fact.setText(rest)
        self.dialog.add.click()
        self.settle()

    def item(self, words):
        return next(self.dialog.list.item(index) for index in range(self.dialog.list.count())
                    if words in self.dialog.list.item(index).text())

    def test_tell_tick_approve_and_stop(self):
        from PySide6.QtCore import Qt
        self.tell('I am studying', 'robotics')
        self.assertIn('I will remember', self.dialog.status.text())
        self.tell('Something else', 'my mother is a doctor')
        self.assertIn('Stays on this laptop', self.item('doctor').text())
        self.assertFalse(self.item('doctor').flags() & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertFalse(self.dialog.save.isEnabled())
        self.assertNotIn('not saved yet', self.dialog.count.text())
        self.item('robotics').setCheckState(Qt.CheckState.Checked)
        self.assertTrue(self.dialog.save.isEnabled())
        self.assertIn('not saved yet', self.dialog.count.text())
        self.dialog.save.click()
        self.settle()
        self.assertEqual(self.facts(), ['I am studying robotics'])
        self.assertIn('Groq can now see 1 fact when you chat', self.dialog.status.text())
        self.dialog.stop.click()
        self.settle()
        self.assertEqual(self.facts(), [])
        self.assertIn('no facts', self.dialog.status.text())

    def test_refusal_shows_the_true_state(self):
        from PySide6.QtCore import Qt
        self.tell('I like', 'tea')
        self.live.approve = lambda action, *rest: action != 'memory_share'
        self.item('tea').setCheckState(Qt.CheckState.Checked)
        self.dialog.save.click()
        self.settle()
        self.settle()
        self.assertIn('Not approved', self.dialog.status.text())
        self.assertEqual(self.item('tea').checkState(), Qt.CheckState.Unchecked)

    def test_password_is_refused_and_lock_clears_the_screen(self):
        self.tell('Something else', 'my wifi password is fake-value')
        self.assertIn('Nothing was saved', self.dialog.status.text())
        self.tell('I like', 'tea')
        self.assertEqual(self.dialog.list.count(), 1)
        self.now += 901
        self.dialog.update_controls()
        self.assertEqual((self.dialog.list.count(), self.dialog.add.isEnabled()), (0, False))
        self.assertIn('Locked', self.dialog.status.text())


del Fixture, PhoneTests

if __name__ == '__main__':
    unittest.main()
