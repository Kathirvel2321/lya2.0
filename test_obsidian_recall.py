"""Read-only Obsidian integration against temporary notes and synthetic identities."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet

from brain.obsidian import recall
from brain.phone_intent import phone_intent
from brain.workflow import Brain, ModelUnavailable
from brain import notes
from security import vault
from security.owner_push import binding
from security.policy import Session
from storage import store


class ObsidianRecallChecks(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = tmp / 'vault'
        self.root.mkdir()
        self.enterContext(patch.dict(os.environ, {'LYA_OBSIDIAN_VAULT': str(self.root), 'LYA_PROJECT_MEMORY_AUTO': '0'}))
        self.enterContext(patch.object(vault, '_F', Fernet(Fernet.generate_key())))
        self.db = tmp / 'fake-owner.enc'
        self.owner = store.create_person('Synthetic Owner', 'admin', db_path=self.db)
        self.session = Session('admin', 'Synthetic Owner', 'fixture', self.owner, 2000)
        self.public = Mock(return_value='Public answer.')
        self.local = Mock(side_effect=AssertionError('Vault text reached a model'))
        self.brain = Brain(self.session, approve=lambda *args: True, client=lambda messages: self.public(messages),
                           local_client=self.local, db_path=self.db, clock=lambda: 1000)

    def note(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def test_owner_gets_relative_source_and_recorded_next_step(self):
        note = self.note('Known Fixes/Phone approval.md',
                         'Phone approval reached Apple. Delivery was unconfirmed.\nNext step: check Notification Center.')
        self.note('Other/Phone approval.md', 'OFF_SCOPE')
        self.note('Projects/Other.md', 'Different project.')
        before = note.read_bytes()
        answer = self.brain.respond('LYA, ask Obsidian why phone approval failed last time')
        self.assertEqual(answer.route, 'obsidian')
        self.assertIn('Known Fixes/Phone approval.md', answer.text)
        self.assertIn('Recorded next step: check Notification Center.', answer.text)
        self.assertNotIn(str(self.root), answer.text)
        self.assertNotIn('OFF_SCOPE', answer.text)
        self.assertEqual(note.read_bytes(), before)
        self.local.assert_not_called()
        self.public.assert_not_called()
        self.brain.respond('Hello LYA')
        self.assertNotIn('Notification Center', str(self.public.call_args))

    def test_guest_and_denied_owner_never_read_files(self):
        self.brain.request_phone_owner = True
        with patch('brain.obsidian.recall') as read:
            self.brain.bind_session(Session(id='guest'))
            self.assertEqual(self.brain.respond('Ask Obsidian phone approval').route, 'owner-sign-in')
            self.brain.bind_session(self.session)
            self.brain.approve = lambda *args: False
            self.assertEqual(self.brain.respond('Ask Obsidian phone approval').route, 'blocked')
            read.assert_not_called()
            self.public.assert_not_called()

    def test_missing_empty_and_bounded_vaults_are_distinguished(self):
        self.assertIn('no matching', self.brain.respond('Obsidian recall phone').text)
        with patch.dict(os.environ, {'LYA_OBSIDIAN_VAULT': ''}):
            self.assertIn('LYA_OBSIDIAN_VAULT', self.brain.respond('Ask Obsidian phone').text)
        self.note('Projects/1.md', 'phone')
        self.note('Projects/2.md', 'phone')
        with patch('brain.obsidian.MAX_ENTRIES', 1):
            self.assertIn('exceed', self.brain.respond('Obsidian recall phone').text)

    def test_hidden_metadata_invalid_and_oversized_notes_are_skipped(self):
        self.note('.obsidian/phone.md', 'phone')
        self.note('Projects/.hidden/phone.md', 'phone')
        self.note('Projects/large.md', 'phone' * 15000)
        self.note('Projects/invalid.md', 'unused').write_bytes(b'\xff\xff')
        self.assertEqual(recall('phone', lambda: None), [])

    def test_switch_during_lookup_discards_results(self):
        def switched(query, check):
            matches = recall(query, check)
            self.brain.bind_session(Session(id='guest'))
            return matches

        self.note('Decisions/phone.md', 'phone SECRET_FIXTURE')
        with patch('brain.obsidian.recall', side_effect=switched):
            answer = self.brain.respond('Ask Obsidian phone')
        self.assertEqual(answer.route, 'cancelled')
        self.assertNotIn('SECRET_FIXTURE', answer.text)

    def test_natural_phone_commands_distinguish_intent(self):
        cases = {
            'Buddy, can you send the phon aproval agin.': 'retry',
            'connect the phone': 'connection-choice',
            'connect my phone': 'pair-chat',
            'connect my phne.': 'pair-chat',
            'set up phone alerts': 'setup-alerts',
            'link my phone for chat': 'pair-chat',
            'why did the phone approvl fail?': 'status',
            "The phone approval alert didn't show up": 'report-missing',
            'I received the approval notification': 'report-shown',
            "don't send the phone approval": None,
            'how do I send a phone approval?': None,
            'the phone approval alert might show tomorrow': None,
            "the approval alert appeared but I didn't approve": None,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(phone_intent(text), expected)

    def test_phone_status_uses_runtime_state_and_context(self):
        self.brain.phone_approval_status = 'submitted'
        answer = self.brain.respond('why did the phon aproval fail')
        self.assertIn('push provider accepted', answer.text)
        self.assertIn('signed confirmation', answer.text)
        self.brain.phone_approval_status = 'ended'
        self.note('Known Fixes/Phone approval.md', 'Phone approval needs the latest app worker.')
        followup = self.brain.respond("why didn't it work last time")
        self.assertIn('ended without signed confirmation', followup.text)
        self.assertIn('Known Fixes/Phone approval.md', followup.text)
        self.public.assert_not_called()
        self.local.assert_not_called()

    def test_auto_memory_requires_bound_owner_and_deduplicates_reports(self):
        owner = {'person_id': self.owner, 'credential': 'synthetic', 'user_handle': 'fixture'}
        with patch.dict(os.environ, {'LYA_OBSIDIAN_AUTO_CAPTURE': '1'}), \
             patch.object(store, 'get_owner_passkey', return_value=owner):
            self.brain.respond("the approval alert didn't appear")
            self.assertEqual(list(self.root.rglob('*.md')), [])
            self.brain.bind_session(Session('admin', 'Synthetic Owner', 'phone', self.owner, 2000, binding(owner)))
            for _ in range(2):
                reply = self.brain.respond("the approval alert didn't appear")
                self.assertIn('I recorded', reply.text)
            files = list(self.root.rglob('*.md'))
            self.assertEqual(len(files), 1)
            self.assertIn('verified owner reported', files[0].read_text(encoding='utf-8'))
            self.brain.phone_approval_status = 'ended'
            self.assertIn(files[0].name, self.brain.respond("why didn't it work last time").text)
        self.public.assert_not_called()
        self.local.assert_not_called()

    def enable_project_memory(self):
        owner = {'person_id': self.owner, 'credential': 'synthetic', 'user_handle': 'fixture'}
        self.enterContext(patch.dict(os.environ, {'LYA_PROJECT_MEMORY_AUTO': '1'}))
        self.enterContext(patch.object(store, 'get_owner_passkey', return_value=owner))
        self.brain.bind_session(Session('admin', 'Synthetic Owner', 'phone', self.owner, 2000, binding(owner)))

    def test_natural_project_updates_persist_and_recall_after_restart(self):
        self.enable_project_memory()
        self.assertEqual(self.brain.respond("We're working on Atlas.").route, 'project-memory')
        self.assertIn('Recorded under atlas', self.brain.respond('We decided to deploy from the home laptop.').text)
        self.assertIn('Already recorded', self.brain.respond('We decided to deploy from the home laptop').text)
        self.brain.respond('The next step is test notification delivery.')
        self.brain = Brain(self.brain.session, client=lambda messages: self.public(messages), local_client=self.local,
                           db_path=self.db, clock=lambda: 1001)
        recap = self.brain.respond('Where did we leave off?')
        self.assertIn('for atlas', recap.text)
        self.assertIn('deploy from the home laptop', recap.text)
        self.assertIn('test notification delivery', self.brain.respond("What's next?").text)
        self.assertEqual(len(self.brain.respond('Lya, what did we decdie?').evidence), 1)
        self.assertIn('deploy from the home laptop', self.brain.respond('What did we decide?').text)
        self.assertNotIn('test notification delivery', self.brain.respond('What did we decide?').text)
        self.assertIn('deploy from the home laptop', self.brain.respond('What is the deploy decision for project Atlas?').text)
        self.assertEqual(len(recap.evidence), 2)
        self.assertNotIn(b'deploy from the home laptop', self.db.read_bytes())
        self.public.assert_not_called()
        self.local.assert_not_called()

    def test_project_memory_routes_phone_reports_to_one_store_and_pauses_sensitive_details(self):
        self.enable_project_memory()
        with patch.dict(os.environ, {'LYA_OBSIDIAN_AUTO_CAPTURE': '1'}):
            self.assertIn('in project memory', self.brain.respond("The approval alert didn't appear").text)
        self.assertEqual(list(self.root.rglob('*.md')), [])
        self.assertIn('didn’t see', self.brain.respond("Why didn't it work last time?").text)
        reply = self.brain.respond('For Atlas, we decided to use password FAKE_PASSWORD.')
        self.assertIn('paused automatic saving', reply.text)
        reply = self.brain.respond('For Atlas, we decided to use a password if the prototype needs it.')
        self.assertIn('paused automatic saving', reply.text)
        reply = self.brain.respond('For Atlas, we decided to wait if the prototype fails.')
        self.assertIn('wait until that’s settled', reply.text)
        self.assertEqual(store.recall(self.owner, db_path=self.db, now=1000, project_id='atlas'), [])
        self.public.assert_not_called()

    def test_guest_cannot_reuse_the_owner_project(self):
        self.enable_project_memory()
        self.brain.respond('For Atlas, we decided to use INTERNAL_FIXTURE.')
        self.brain.request_phone_owner = True
        self.brain.bind_session(Session(id='guest'))
        answer = self.brain.respond('Where did we leave off on Atlas?')
        self.assertEqual(answer.route, 'owner-sign-in')
        self.assertNotIn('INTERNAL_FIXTURE', answer.text)
        self.assertEqual(self.brain.respond('For Atlas, pin note 1').route, 'owner-sign-in')
        self.assertEqual(self.brain.respond('For Atlas, complete note 1').route, 'owner-sign-in')
        self.public.assert_not_called()

    def test_named_projects_keep_next_steps_separate_from_other_notes(self):
        self.enable_project_memory()
        self.brain.respond("We're working on Atlas.")
        self.brain.respond('The next step is to test laptop audio.')
        for number in range(7):
            self.brain.respond(f'We decided to keep test case {number}.')
        self.brain.respond("We're working on Beacon.")
        self.brain.respond('Our next step is to test phone alerts.')

        answer = self.brain.respond("What's next on Atlas?")
        self.assertIn('test laptop audio', answer.text)
        self.assertNotIn('test phone alerts', answer.text)
        self.public.assert_not_called()

    def test_selected_project_resumes_even_after_phone_report_and_can_be_closed(self):
        self.enable_project_memory()
        self.brain.respond('For Atlas, we settled on testing the desktop first.')
        self.brain.respond("We're working on Beacon.")
        self.brain.respond("The approval alert didn't appear")
        self.brain = Brain(self.brain.session, client=self.public, local_client=self.local,
                           db_path=self.db, clock=lambda: 1001)
        self.assertIn('for beacon', self.brain.respond('Where did we leave off?').text)
        self.assertIn('close', self.brain.respond('Close project context').text)
        self.brain.clear_temporary()
        self.assertIn('Which project', self.brain.respond('Where did we leave off?').text)
        # Since 2026-12-24 a decision without a project is filed instead of asking for one.
        self.assertIn('Saved in Obsidian, under Decisions', self.brain.respond('We agreed to test the dock.').text)
        self.assertEqual(self.brain.respond('We agreed to test the dock.').text, 'I already have that.')
        self.public.assert_not_called()

    def test_old_database_without_focus_never_guesses_between_projects(self):
        self.enable_project_memory()
        for scope in ('atlas', 'beacon', 'phone-approval'):
            notes.save(self.owner, 'legacy', scope, project_id=scope, db_path=self.db, now=1000)
        self.assertIn('Which project', self.brain.respond('Where did we leave off?').text)
        self.assertIn('for atlas', self.brain.respond('Where did we leave off on Atlas?').text)
        self.public.assert_not_called()

    def test_unrecognized_project_turns_do_not_use_public_inference(self):
        self.enable_project_memory()
        self.local.side_effect = None
        self.local.return_value = 'Local answer.'
        self.brain.local_client = lambda messages: self.local(messages)
        self.assertIn('kept this', self.brain.respond('For Atlas, we reviewed the internal test figures.').text)
        self.brain.respond("We're working on Atlas.")
        self.brain.clear_temporary()  # Equivalent to a restart for loaded project state.
        answer = self.brain.respond('Please summarize these internal test figures for me.')
        self.assertEqual(answer.route, 'private-local')
        self.local.assert_called_once()
        self.assertEqual(self.brain.history, [])
        self.assertEqual(notes.retrieve(self.owner, project_id='atlas', db_path=self.db, now=1000), [])
        self.local.side_effect = ModelUnavailable('Fixture local model unavailable.')
        self.assertEqual(self.brain.respond('Suggest a short project tagline.').route, 'blocked')
        self.public.assert_not_called()
        self.brain.respond('Close project context')
        self.assertEqual(self.brain.respond('Tell me a fun fact about music.').route, 'model')
        self.public.assert_called_once()

    def test_replace_decision_and_pin_it_without_leaking_other_project_values(self):
        self.enable_project_memory()
        self.brain.respond('For Atlas, we decided to deploy from home.')
        decision = self.brain.respond('What did we decide?').evidence[0]
        mid = decision['id']
        self.brain.respond('For Beacon, we decided to test the alerts.')
        self.assertIn('no matching active note', self.brain.respond(f'Pin note #{mid}').text)
        self.assertIn('Which decision', self.brain.respond('For Atlas, we decided to deploy from the office instead.').text)
        self.assertIn('Updated decision', self.brain.respond(f'For Atlas, replace note #{mid} with Deploy from the office.').text)
        self.assertIn('Pinned', self.brain.respond(f'For Atlas, pin note #{mid}').text)
        future = 1000 + notes.LIFETIMES['long'] + 1
        rows = notes.retrieve(self.owner, project_id='atlas', db_path=self.db, now=future)
        self.assertEqual([(row['id'], row['revision'], row['value']) for row in rows], [(mid, 3, 'Deploy from the office')])
        self.assertEqual(notes.retrieve(self.owner, project_id='beacon', db_path=self.db, now=future), [])
        self.public.assert_not_called()

    def test_finishing_next_step_does_not_revive_an_older_step(self):
        self.enable_project_memory()
        self.brain.respond("We're working on Atlas.")
        self.brain.respond('The next step is to check the settings.')
        self.brain.respond('The next step is to test laptop audio.')
        self.assertIn('could not match', self.brain.respond('I finished testing phone audio.').text)
        mid = self.brain.respond("What's next?").evidence[0]['id']
        self.assertIn(f'Completed next step #{mid}', self.brain.respond('I finished testing laptop audio.').text)
        self.assertIn('no open next step', self.brain.respond("What's next?").text)
        history = self.brain.respond('Project atlas: show memories').evidence
        self.assertEqual([note['source'] for note in history], [notes.PROJECT_COMPLETED, notes.PROJECT_SUPERSEDED])
        self.brain.respond('The next step is to check the settings.')
        self.assertIn('check the settings', self.brain.respond("What's next?").text)
        self.public.assert_not_called()

    def test_failed_next_step_save_keeps_the_prior_step_and_focus(self):
        self.enable_project_memory()
        self.brain.respond('For Atlas, the next step is to test the dock.')
        encrypt_text = vault.encrypt_text

        def fail_on_value(value):
            if value == 'to check the monitor.':
                raise OSError('fixture write failure')
            return encrypt_text(value)

        with patch.object(vault, 'encrypt_text', side_effect=fail_on_value):
            self.assertEqual(self.brain.respond('For Beacon, the next step is to check the monitor.').route, 'error')
            self.assertEqual(self.brain.respond('The next step is to check the monitor.').route, 'error')
        self.brain.clear_temporary()
        self.assertIn('to test the dock', self.brain.respond("What's next?").text)
        self.assertEqual(notes.retrieve(self.owner, project_id='beacon', db_path=self.db, now=1000), [])
        self.public.assert_not_called()
