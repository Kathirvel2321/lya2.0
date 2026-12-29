"""Synthetic, model-off save flows through Desktop and Phone Chat."""
from contextlib import closing
import http.client
import json
import threading
from unittest.mock import Mock, patch

from cloud.mobile import COOKIE, PrivateHTTP
from test_jarvis_phone import PhoneWorld, VERIFY


class NaturalSaveTests(PhoneWorld):
    def setUp(self):
        super().setUp()
        self.lya.client = self.lya.local_client = self.app.infer = Mock(
            side_effect=AssertionError('A save turn must never reach a model.'))
        self.addCleanup(self.app.infer.assert_not_called)

    def desktop(self, text):
        return self.say(text).text

    def test_short_desktop_greetings_skip_inference(self):
        for phrase in ('hi', 'Hello LYA!', 'hey buddy'):
            self.assertIn("I'm here", self.desktop(phrase))

    def test_task_color_recall_without_model(self):
        self.ask('Remember to buy a blue notebook')
        self.ask('yes')
        before = self.state()
        for ask in (self.desktop, self.ask):
            self.assertIn('Blue.', ask('tell me what is the color of teh notebook i mentioned'))
            self.assertIn('Blue.', ask('What colour was my noyebook?'))
        self.assertEqual(self.state(), before)
        self.ask('Remember to buy a red notebook')
        self.ask('yes')
        self.assertIn('Which task', self.ask('What color notebook?'))
        self.sign_in('c' * 43, verified=False)
        self.assertIn(VERIFY, self.ask('What color notebook?'))

    def test_typed_phone_spelling_and_spoken_input_are_separate(self):
        before = self.state()
        self.assertIn('as a task or a note?', self.ask('saye red noyebook'))
        self.assertIn('red notebook', self.ask('task'))
        self.assertIn('saved nothing', self.ask('no'))
        self.assertEqual(self.state(), before)
        self.assertIn('buy a red notebook', self.ask('buddy rember to buy a red noyebook'))
        self.assertEqual(self.state(), before)
        self.assertIn('saved nothing', self.ask('no'))
        self.assertIn('buy a red noyebook', self.ask('Remember to buy a red noyebook', spoken=True))
        self.ask('no')
        self.assertEqual(self.state(), before)
        self.assertIn('buy red notebook', self.ask('red noyebook vaanganum'))
        self.assertIn('Added to your tasks', self.ask('yes'))
        self.assertEqual(self.changes(before), ['+task buy red notebook'])
        self.assertIn('still open', self.ask('Is my red noyebook done?'))
        self.assertIn('still open', self.ask('Did I complete that one?'))
        self.assertIn('red notebook', self.ask('show my tsaks'))
        self.assertIn('red notebook', self.ask('Wat shuld i do nxt?'))
        self.assertEqual(self.changes(before), ['+task buy red notebook'])

    def test_ledger_request_for_a_key_replaces_pending_task(self):
        before = self.state()
        self.assertIn('to your tasks?', self.desktop('Add buy a charger to my tasks'))
        self.assertIn('plaintext project ledger', self.desktop('Store this API key in the project ledger'))
        self.assertIsNone(self.lya.core.waiting)
        self.assertEqual(self.state(), before)

    def test_dated_save_keeps_duplicate_protection_and_task_undo(self):
        for index, ask in enumerate((self.desktop, self.ask)):
            with self.subTest(client=ask.__name__):
                title = f'check sample charger {index}'
                request = f"Add {title} to tomorrow's tasks"
                before = self.state()
                self.assertIn(f'{title} tomorrow', ask(request))
                self.assertEqual(self.state(), before)
                self.assertIn('Added to your tasks', ask('yes'))
                self.assertIn(f'{title} tomorrow', ask(request))
                self.assertIn('already in your tasks', ask('yes'))
                self.assertEqual(self.changes(before), [f'+task {title} tomorrow'])
                self.assertIn('Undone: I removed the task', ask('undo that'))
                self.assertEqual(self.state(), before)

    def test_phone_chat_http_preview_and_confirm(self):
        server = PrivateHTTP(('127.0.0.1', 0), self.app)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(2)))

        def ask(text):
            self.count += 1
            with closing(http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)) as link:
                link.request('POST', '/chat', json.dumps({'id': f'{self.count:032x}', 'text': text}),
                             {'Host': self.app.origin.split('://')[1], 'Origin': self.app.origin,
                              'Cookie': f'{COOKIE}={self.token}', 'Content-Type': 'application/json'})
                reply = link.getresponse()
                self.assertEqual(reply.status, 200)
                return json.loads(reply.read())['text']

        before = self.state()
        database_before = self.db.read_bytes()
        self.assertIn('buy a red notebook', ask('buddy rember to buy a red noyebook'))
        self.assertIn('saved nothing', ask('no'))
        self.assertEqual(ask('good now please remeber tomorrow is the practice deadline so store this task'),
                         'Add “tomorrow is the practice deadline” to your tasks?')
        self.assertEqual(self.state(), before)
        self.assertEqual(self.db.read_bytes(), database_before)
        self.assertIn('Added to your tasks', ask('yes'))
        self.assertIn('tomorrow is the practice deadline', self.desktop('show tasks'))
        self.assertEqual(self.changes(before), ['+task tomorrow is the practice deadline'])
        self.assertEqual(self.session['history'], [])

    def test_desktop_chat_composer_preview_and_confirm(self):
        from desktop.check_experience import APP, OrbDesktop, QTest
        from PySide6.QtCore import Qt

        with patch('security.provider_credentials.read', return_value=''), \
                patch('brain.research._setting', return_value=''):
            desktop = OrbDesktop(APP, True)
        desktop.brain = self.lya
        desktop.spoken = False
        desktop.panel.set_mode('chat')

        def close():
            desktop.pool.waitForDone(2000)
            desktop.quit()
            for widget in (desktop.orb, desktop.panel, desktop.greeting):
                widget.deleteLater()
            desktop.deleteLater()
            APP.processEvents()

        self.addCleanup(close)

        def ask(text):
            desktop.panel.entry.setText(text)
            QTest.keyClick(desktop.panel.entry, Qt.Key.Key_Return)
            for _ in range(500):
                APP.processEvents()
                if not desktop.brain_busy:
                    break
                QTest.qWait(10)
            self.assertFalse(desktop.brain_busy)
            return desktop.panel.answer.toPlainText()

        before = self.state()
        database_before = self.db.read_bytes()
        self.assertIn('buy a red notebook', ask('buddy rember to buy a red noyebook'))
        self.assertIn('saved nothing', ask('no'))
        self.assertIn('Save “my practice room is Rowan” as a private note?',
                      ask('Can you remember that my practice room is Rowan?'))
        self.assertEqual(self.state(), before)
        self.assertEqual(self.db.read_bytes(), database_before)
        self.assertIn('I will remember', ask('save it'))
        self.assertEqual(self.changes(before), ['note my practice room is Rowan'])
        self.assertIn('Rowan', self.ask('What do you remember about my practice room?'))

    def test_both_paths_clarify_kind_then_require_confirmation(self):
        for number, ask in enumerate((self.desktop, self.ask)):
            with self.subTest(path=ask.__name__):
                before = self.state()
                text = f'workshop {number + 1} is in the main room'
                self.assertIn('as a task or a note?', ask(f'Save this: {text}'))
                self.assertIn('as a task or a note?', ask('yes'))
                self.assertIn('as a private note?', ask('note'))
                self.assertEqual(self.state(), before)
                self.assertIn('I will remember', ask('yes'))
                self.assertEqual(self.changes(before), [f'note {text}'])

    def test_omitted_content_and_cancellation(self):
        for ask in (self.desktop, self.ask):
            before = self.state()
            self.assertIn('What should the task say?', ask('Can you add a task?'))
            self.assertIn('What should the task say?', ask('yes'))
            self.assertIn('Add “call the workshop”', ask('task: call the workshop'))
            self.assertIn('saved nothing', ask("Don't save it"))
            self.assertIn('What should the note say?', ask('Save this as a note'))
            self.assertIn('saved nothing', ask('cancel'))
            self.assertIn('What should I save?', ask('Save this'))
            self.assertIn('as a private note?', ask('note: the workshop is next week'))
            self.assertIn('saved nothing', ask('cancel'))
            self.assertEqual(self.state(), before)

    def test_expiry_and_new_topic_drop_the_proposal(self):
        for ask in (self.desktop, self.ask):
            before = self.state()
            self.assertIn('Add “buy tape”', ask('Remember to buy tape'))
            ask('show tasks')
            self.assertIn('What should I save?', ask('save it'))
            self.assertIn('Add “buy tape”', ask('Remember to buy tape'))
            self.now += 181
            self.assertIn('expired', ask('save it'))
            self.assertEqual(self.state(), before)
            self.sign_in()

    def test_phone_proposal_does_not_cross_sessions_and_requires_verification(self):
        before = self.state()
        self.assertIn('to your tasks?', self.ask('Please add pack the toolbox to my tasks'))
        self.sign_in('b' * 43)
        self.assertIn('What should I save?', self.ask('save it'))
        self.sign_in('c' * 43, verified=False)
        self.assertIn(VERIFY, self.ask('Please add pack the toolbox to my tasks'))
        self.assertEqual(self.state(), before)

    def test_stopped_phone_reply_drops_unseen_proposal(self):
        def stop(_text, cancelled):
            cancelled.set()
            raise InterruptedError('Synthetic stop.')

        before = self.state()
        self.app.speaker = stop
        with self.assertRaises(InterruptedError):
            self.ask('Please add pack the toolbox to my tasks', spoken=True)
        self.assertIn('What should I save?', self.ask('save it'))
        self.assertEqual(self.state(), before)

    def test_credentials_and_exact_commands(self):
        for number, ask in enumerate((self.desktop, self.ask)):
            before = self.state()
            self.assertIn('Bitwarden', ask('Save this as a note: my password is synthetic'))
            self.assertEqual(self.state(), before)
            self.assertIn('Saved note', ask(f'remember permanent exact note {number} = exact content {number}'))
            self.assertEqual(self.changes(before), [f'note exact content {number}'])
        before = self.state()
        self.assertIn('added', self.desktop('task add exact task'))
        self.assertEqual(self.changes(before), ['+task exact task'])
