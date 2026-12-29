"""Exercise project proposals through desktop responses and authenticated loopback Phone Chat."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
import json
import threading
from unittest.mock import patch

from brain import notes, project_memory, tasks
from cloud.mobile import COOKIE, PrivateHTTP
from security.policy import Session
from storage import places, store
from test_automatic_memory import PAGE
from test_jarvis_phone import PhoneWorld, VERIFY


class ProjectResumeTests(PhoneWorld):
    def setUp(self):
        super().setUp()
        # Commit validation reads the same database transaction as the note write.
        with store.store_connection(self.db) as db:
            db.execute('INSERT INTO owner_passkeys VALUES(?,?,?,?,?,?)',
                       (self.owner, self.passkey['credential'], self.passkey['user_handle'], 0, 0, str(self.now)))
            db.execute('INSERT INTO owner_phone_gate VALUES(?,?,?)',
                       (self.owner, self.passkey['origin'], 'fixture'))
        project_memory.set_focus(self.owner, 'atlas', db_path=self.db, check=lambda: None)
        self.note('atlas', 'Decision', 'Test the local prototype first')
        self.note('beacon', 'Decision', 'OTHER_PROJECT_FIXTURE')
        self.task('[project beacon] Other project task')
        self.task('Untagged task')
        self.task('[project atlas] Review documentation')
        self.first = self.task('[project atlas] [20m] [high] Verify alert delivery')
        finished = self.task('[project atlas] Completed task')
        tasks.complete(self.owner, finished, db_path=self.db, now=self.now)
        self.blocks, self.writes = [], []
        self.fail_read = self.lose_ack = self.fail_verify = False
        self.page = PAGE
        places.choose('notion', {'on': True, 'person': self.owner, 'page': self.page}, self.db)
        self.keys['NOTION_TOKEN'] = 'ntn_fake_token'
        sender = patch.object(places.NotionPage, '_send',
                              lambda page, method, path, body=None: self.notion(method, path, body))
        sender.start()
        self.addCleanup(sender.stop)
        self.block('heading_2', 'Project Atlas')
        self.block('paragraph', 'Decision: Review the shared mockup')
        self.block('heading_2', 'Project Beacon')
        self.block('paragraph', 'Decision: BEACON_NOTION_FIXTURE')
        self.block('paragraph', '[project atlas] A tagged note on the shared page')
        folder = self.vault / 'Projects'
        folder.mkdir()
        self.obsidian_file = folder / 'Atlas.md'
        self.obsidian_file.write_text('# Atlas\n\n- Decision: Keep the sample data\n', encoding='utf-8')
        (folder / 'Beacon.md').write_text('# Beacon\n\n- Decision: BEACON_OBSIDIAN_FIXTURE\n', encoding='utf-8')

    def block(self, kind, text, **details):
        block = {'id': f'{len(self.blocks)+1:032x}', 'type': kind, 'parent': {'page_id': self.page},
                 kind: {'rich_text': [{'plain_text': text}], **details}}
        self.blocks.append(block)
        return block

    def notion(self, method, path, body):
        if method == 'PATCH':
            self.assertEqual(path, f'blocks/{self.page}/children')
            payload, = body['children']
            self.assertEqual(payload['type'], 'to_do')
            text = payload['to_do']['rich_text'][0]['text']['content']
            self.writes.append(text)
            block = self.block('to_do', text, checked=False)
            if self.lose_ack:
                raise TimeoutError('Synthetic write with a lost reply')
            return {'results': [block]}
        self.assertEqual(method, 'GET')
        if self.fail_read:
            raise TimeoutError('Synthetic read failure')
        if '/children' not in path:
            if self.fail_verify:
                raise TimeoutError('Synthetic confirmation failure')
            return next(block for block in self.blocks if path == f"blocks/{block['id']}")
        self.assertEqual(path, f'blocks/{self.page}/children?page_size=100')
        return {'results': self.blocks[:], 'has_more': False}

    def note(self, project, label, value):
        return project_memory.save_observation(self.owner, project, label, value,
                                               db_path=self.db, now=self.now, check=lambda: None)

    def task(self, title):
        return tasks.add(self.owner, title, db_path=self.db, now=self.now)

    def step(self, project='atlas'):
        return notes.retrieve(self.owner, db_path=self.db, now=self.now, project_id=project,
                              label_prefix=notes.NEXT_STEP_PREFIX, current_only=True)

    def desktop(self, text):
        return self.say(text).text

    def test_notion_must_confirm_an_unchecked_next_step(self):
        self.assert_proposed(self.desktop('Where did we leave off?'))
        original = self.notion

        def check_immediately(method, path, body):
            block = original(method, path, body)
            if method == 'GET' and '/children' not in path:
                block['to_do']['checked'] = True
            return block

        with patch.object(self, 'notion', side_effect=check_immediately):
            self.assertIn('could not confirm', self.desktop('yes'))
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.step(), [])

    def assert_proposed(self, reply):
        self.assertIn('Test the local prototype first', reply)
        self.assertIn('Review documentation', reply)
        self.assertIn('“Verify alert delivery” as the next step for atlas', reply)
        self.assertNotIn('OTHER_PROJECT_FIXTURE', reply)
        self.assertNotIn('Untagged task', reply)
        self.assertNotIn('Completed task', reply)
        self.assertIn('Keep the sample data', reply)
        self.assertIn('Review the shared mockup', reply)
        self.assertIn('A tagged note on the shared page', reply)
        self.assertNotIn('BEACON_NOTION_FIXTURE', reply)
        self.assertNotIn('BEACON_OBSIDIAN_FIXTURE', reply)
        self.assertEqual(self.step(), [])

    def test_desktop_proposes_then_saves_only_to_notion(self):
        before = self.state()
        file_before = self.db.read_bytes()
        obsidian_before = self.obsidian_file.read_bytes()
        self.assert_proposed(self.desktop('Where did we leave off on project Atlas?'))
        self.assertEqual(self.db.read_bytes(), file_before)
        self.assertEqual(self.writes, [])
        self.assertIn('Saved the next step for atlas in Notion', self.desktop('save it'))
        self.assertEqual(len(self.writes), 1)
        self.assertTrue(self.writes[0].endswith('| [project atlas] Verify alert delivery'))
        self.assertEqual(self.step(), [])
        self.assertEqual(self.db.read_bytes(), file_before)
        self.assertEqual(self.obsidian_file.read_bytes(), obsidian_before)
        self.assertEqual(self.state(), before)
        self.assertNotIn('Should I save it in Notion?', self.desktop('Where did we leave off?'))
        self.assertFalse(self.chats)

    def test_phone_http_approves_and_desktop_reads_the_same_step(self):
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

        self.assert_proposed(ask('Where did we leave off?'))
        self.assertIn('Saved the next step', ask('yes'))
        self.assertIn('Next step · Verify alert delivery', self.desktop('Where did we leave off?'))
        self.assertFalse(self.session['history'])
        self.assertFalse(self.chats)

    def test_cancel_or_an_unrelated_turn_drops_proposal(self):
        for ask in (self.desktop, self.ask):
            self.assert_proposed(ask('Where did we leave off?'))
            self.assertIn('saved nothing', ask('cancel'))
            ask('yes')
            self.assertEqual(self.step(), [])
            self.assertFalse(self.writes)
            ask('Where did we leave off?')
            ask('Can you hear me?')
            ask('yes')
            self.assertEqual(self.step(), [])
            self.assertFalse(self.writes)

    def test_expired_or_unverified_sessions_cannot_read_or_save(self):
        self.assert_proposed(self.ask('Where did we leave off?'))
        self.now += 181
        self.assertIn('expired', self.ask('yes'))
        self.assert_proposed(self.ask('Where did we leave off?'))
        self.session['owner_until'] = 0
        self.assertIn(VERIFY, self.ask('yes'))
        self.assertIn(VERIFY, self.ask('Where did we leave off?'))
        self.session['owner_until'] = self.now + 300
        self.ask('yes')
        self.lya.bind_session(Session(id='guest'))
        self.assertNotIn('local prototype', self.desktop('Where did we leave off?'))
        self.assertEqual(self.step(), [])
        self.assertFalse(self.writes)

    def test_changed_task_and_shared_focus_refuse_a_stale_proposal(self):
        self.assert_proposed(self.desktop('Where did we leave off?'))
        project_memory.set_focus(self.owner, 'beacon', db_path=self.db, check=lambda: None)
        self.assertIn('active project changed', self.desktop('yes'))
        self.assertEqual(self.step(), [])
        self.assert_proposed(self.ask('Where did we leave off on Atlas?'))
        tasks.complete(self.owner, self.first, db_path=self.db, now=self.now)
        self.assertIn('task changed or was completed', self.ask('yes'))
        self.assertEqual(self.step(), [])
        self.assertFalse(self.writes)

    def test_concurrent_clients_cannot_both_append_a_next_step(self):
        self.assert_proposed(self.desktop('Where did we leave off?'))
        self.assert_proposed(self.ask('Where did we leave off?'))
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = [workers.submit(ask, 'yes') for ask in (self.desktop, self.ask)]
            replies = [result.result(timeout=8) for result in results]
        self.assertTrue(any('Saved the next step' in reply for reply in replies))
        self.assertTrue(any('next step was saved in Notion' in reply for reply in replies))
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.step(), [])

    def test_next_step_is_neither_guessed_nor_transferred_to_another_phone_session(self):
        self.assertIn('No open tasks', self.ask('Where did we leave off on project Cedar?'))
        self.assertEqual(self.step('cedar'), [])
        self.assert_proposed(self.ask('Where did we leave off?'))
        self.sign_in('b' * 43)
        self.ask('yes')
        self.assertEqual(self.step(), [])
        self.assertFalse(self.writes)

    def test_stopped_phone_reply_cannot_leave_an_unseen_proposal(self):
        def stop(_text, cancelled):
            cancelled.set()
            raise InterruptedError('Synthetic stop.')

        self.app.speaker = stop
        with self.assertRaises(InterruptedError):
            self.ask('Where did we leave off?', spoken=True)
        self.ask('yes')
        self.assertEqual(self.step(), [])
        self.assertFalse(self.writes)

    def test_passkey_replaced_after_proposal_refuses_save(self):
        self.assert_proposed(self.desktop('Where did we leave off?'))
        self.assert_proposed(self.ask('Where did we leave off?'))
        with store.store_connection(self.db) as db:
            db.execute("UPDATE owner_passkeys SET credential='replaced-fixture' WHERE person_id=?", (self.owner,))
        self.assertIn('verification changed', self.desktop('yes'))
        self.assertIn(VERIFY, self.ask('yes'))
        self.assertEqual(self.step(), [])
        self.assertFalse(self.writes)

    def test_existing_and_completed_external_steps(self):
        self.obsidian_file.write_text('# Atlas\n## Next steps\n- [x] Obsidian completed\n'
                                      '- [ ] Document the design first\n', encoding='utf-8')
        reply = self.ask('Where did we leave off?')
        self.assertIn('Document the design first', reply)
        self.assertNotIn('Obsidian completed', reply)
        self.assertNotIn('Should I save it in Notion?', reply)
        self.obsidian_file.write_text('# Atlas\n- Decision: Keep the sample data\n', encoding='utf-8')
        self.block('to_do', '[project atlas] Next step: Notion completed', checked=True)
        self.assert_proposed(self.ask('Where did we leave off?'))
        self.assertNotIn('Notion completed', self.desktop('Where did we leave off?'))
        self.block('heading_2', 'Project Atlas')
        self.block('heading_3', 'Next steps')
        self.block('to_do', 'Notion has an existing open step', checked=False)
        reply = self.ask('Where did we leave off?')
        self.assertIn('Next step · Notion has an existing open step', reply)
        self.assertNotIn('Should I save it in Notion?', reply)

    def test_missing_or_unavailable_notion_never_falls_back(self):
        self.fail_read = True
        self.assertIn('Notion could not be read', self.desktop('Where did we leave off?'))
        self.desktop('yes')
        self.assertFalse(self.writes)
        self.fail_read = False
        self.assert_proposed(self.ask('Where did we leave off?'))
        places.choose('notion', {'on': False, 'person': self.owner, 'page': self.page}, self.db)
        self.assertIn('approved Notion page changed', self.ask('save it'))
        self.assertFalse(self.writes)
        self.assertEqual(self.step(), [])

    def test_lost_write_acknowledgement_does_not_retry_or_copy(self):
        self.assert_proposed(self.ask('Where did we leave off?'))
        self.lose_ack = True
        self.assertIn('could not confirm', self.ask('save it'))
        self.assertIn('Next step · Verify alert delivery', self.desktop('Where did we leave off?'))
        self.desktop('yes')
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.step(), [])

    def test_destination_change_and_unreadable_vault_block_approval(self):
        self.assert_proposed(self.desktop('Where did we leave off?'))
        places.choose('notion', {'on': True, 'person': self.owner, 'page': 'b' * 32}, self.db)
        self.assertIn('approved Notion page changed', self.desktop('yes'))
        self.assertFalse(self.writes)
        places.choose('notion', {'on': True, 'person': self.owner, 'page': self.page}, self.db)
        self.assert_proposed(self.ask('Where did we leave off?'))
        with patch('brain.obsidian._vault_root', side_effect=OSError('synthetic vault failure')):
            self.assertIn('No next step was sent to Notion', self.ask('yes'))
        self.assertFalse(self.writes)

    def test_private_task_is_not_proposed_for_notion(self):
        tasks.complete(self.owner, self.first, db_path=self.db, now=self.now)
        self.task('[project atlas] [20m] [high] Review medical records')
        reply = self.desktop('Where did we leave off?')
        self.assertIn('“Review documentation” as the next step', reply)
        self.desktop('yes')
        self.assertEqual(len(self.writes), 1)
        self.assertNotIn('medical', self.writes[0])

    def test_checked_notion_step_is_not_suggested_again(self):
        self.assert_proposed(self.desktop('Where did we leave off?'))
        self.desktop('save it')
        self.blocks[-1]['to_do']['checked'] = True
        reply = self.ask('Where did we leave off?')
        self.assertIn('“Review documentation” as the next step', reply)
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.step(), [])
