"""Isolated workflow tests. Temporary identities, keys and Markdown only."""
from datetime import datetime
from itertools import combinations
import os
from pathlib import Path
import random
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from brain import day_plan, project_memory, tasks
from brain.workflow import Brain
from security import vault
from security.owner_push import binding
from security.policy import Session
from storage import store


class AssistantChecks(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, {'LYA_DATA_DIR': str(self.root), 'LYA_PROJECT_MEMORY_AUTO': '1',
                        'LYA_OBSIDIAN_VAULT': str(self.root / 'vault'), 'LYA_OBSIDIAN_AUTO_CAPTURE': '0'}))
        self.enterContext(patch.object(vault, '_F', Fernet(Fernet.generate_key())))
        self.network = self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('network')))
        self.db = self.root / 'fake.enc'
        self.owner = store.create_person('Test Owner', 'admin', db_path=self.db)
        self.now = datetime(2026, 12, 18, 12).timestamp()
        self.session = Session('admin', 'Test Owner', 'session', self.owner, self.now + 600)
        self.model = Mock(side_effect=AssertionError('model'))
        self.brain = Brain(self.session, client=self.model, local_client=self.model, approve=lambda *_: True,
                           db_path=self.db, clock=lambda: self.now)
        self.path = self.root / 'vault' / 'Projects' / 'Cedar.md'
        self.path.parent.mkdir(parents=True)

    def tearDown(self):
        self.model.assert_not_called()
        self.network.assert_not_called()
        self.assertEqual(self.brain.history, [])

    def note(self, text):
        self.path.write_text('# Cedar\nAliases: Pine / சோலை\n' + text, encoding='utf-8')

    def test_effective_date_is_inclusive_and_edits_take_effect(self):
        self.note('2026-12-17 | Status | open\n2026-12-19 | Status | future\n2026-10-01 | Status | old')
        answer = self.brain.respond('Buddy, Obsidian answer Pine status on 2026-10-01?')
        self.assertEqual(answer.text, 'Obsidian · Projects/Cedar.md\n2026-10-01 | Status | old')
        self.assertIn('open', self.brain.respond('Obsidian answer சோலை நிலை').text)
        self.note('2026-12-18 | Status | revised')
        self.assertIn('revised', self.brain.respond('Obsidian answer Cedar status').text)

    def test_timeline_is_bounded_sorted_and_field_specific(self):
        self.note('\n'.join(f'2026-12-0{i} | Decision | v{i}' for i in range(1, 9)) +
                  '\n2026-12-07 | Fix | unrelated')
        response = self.brain.respond('Obsidian timeline Cedar decision on 2026-12-07')
        self.assertEqual([line[-2:] for line in response.text.splitlines()[1:]],
                         ['v7', 'v6', 'v5', 'v4', 'v3'])

    def test_changes_compare_endpoints_and_skip_unchanged_fields(self):
        self.note('2026-12-18 | Status | testing\n2026-12-17 | Status | design\n'
                  '2026-12-14 | Status | older\n2026-12-19 | Status | future\n'
                  '- 2026-12-18 | Next step | task add sample\n'
                  '2026-12-16 | Lead | Sam\n2026-12-18 | Lead | Sam')
        before = self.path.read_bytes()
        answer = self.brain.respond('Buddy, what changed in Obsidian for Pine since yesterday?')
        self.assertEqual(answer.route, 'obsidian')
        self.assertIn('2026-12-17 design → 2026-12-18 testing', answer.text)
        self.assertIn('New · Next step · 2026-12-18 task add sample', answer.text)
        for word in ('Sam', 'older', 'future'):
            self.assertNotIn(word, answer.text)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(tasks.list_tasks(self.owner, db_path=self.db), [])

    def test_snapshot_dates_aliases_and_unsorted_rows(self):
        self.note('2026-12-18 | Status | future\n2026-12-11 | நிலை | ready\n'
                  '2026-12-10 | Status | older\n2026-12-08 | Fix | wire\nother text')
        for when in ('1 week ago', 'a week ago', '7 days ago', '2026-12-11'):
            answer = self.brain.respond('Obsidian snapshot சோலை as of ' + when)
            self.assertIn('Snapshot as of 2026-12-11', answer.text)
            self.assertIn('Projects/Cedar.md', answer.text)
            self.assertIn('Status · 2026-12-11 ready', answer.text)
            self.assertIn('Fix · 2026-12-08 wire', answer.text)
            self.assertNotIn('future', answer.text)
            self.assertNotIn('older', answer.text)
        self.assertIn('ready', self.brain.respond('Obsidian snapshot Pine as of நேற்று').text)
        self.assertIn('future', self.brain.respond('Obsidian snapshot Cedar').text)

    def test_reports_require_exact_subject_and_valid_date(self):
        self.note('2026-01-01 | Status | HIDDEN')
        for query in ('snapshot Cedar East', 'changes Cedar and Oak since yesterday',
                      'snapshot Cedar as of 2026-02-30', 'snapshot Cedar as of tomorrow',
                      'changes Cedar since 2027-01-01', 'changes Cedar'):
            answer = self.brain.respond('Obsidian ' + query)
            self.assertTrue({'dated_absent', 'dated_help'} & set(answer.stages))
            self.assertNotIn('HIDDEN', answer.text)
        self.path.with_name('Fir.md').write_text('# Fir\nAliases: Pine\n2026-12-17 | Fix | HIDDEN')
        reply = self.brain.respond('Obsidian snapshot Pine')
        self.assertIn('dated_clarify', reply.stages)
        self.assertNotIn('HIDDEN', reply.text)

    def test_change_report_rejects_ambiguous_baselines_and_malformed_dates(self):
        for row in ('2026-12-17 | Status | other', '2026-02-30 | Status | invalid',
                    '2026-12-18 | Status | ', '2026-12-18 | Status | conflict'):
            self.note('2026-12-17 | Status | HIDDEN\n2026-12-18 | Status | HIDDEN2\n' + row)
            answer = self.brain.respond('Obsidian changes Pine since yesterday')
            self.assertTrue({'dated_conflict', 'dated_invalid'} & set(answer.stages))
            self.assertNotIn('HIDDEN', answer.text)

    def test_change_report_handles_reversals_and_empty_history(self):
        self.note('2026-12-12 | Status | A\n2026-12-14 | Status | B\n2026-12-18 | Status | A')
        self.assertIn('No net changes', self.brain.respond('Obsidian changes Cedar since 6 days ago').text)
        self.assertIn('dated_absent', self.brain.respond('Obsidian snapshot Cedar as of 1 week ago').stages)

    def test_expiry_during_report_discards_contents(self):
        def expire(*args):
            yield 'Projects/Test.md', ['2026-01-01 | Status | HIDDEN'], 0
            self.now += 900
        with patch('brain.obsidian.read_notes', side_effect=expire):
            reply = self.brain.respond('Obsidian changes Test since 2 weeks ago')
        self.assertEqual(reply.route, 'blocked')
        self.assertNotIn('HIDDEN', reply.text)

    def test_ambiguous_subjects_do_not_expose_contents(self):
        self.note('2026-01-01 | Lead | HIDDEN')
        self.path.with_name('Pine East.md').write_text('# Pine East\nAliases: Pine\n2026-07-01 | Lead | EastOnly')
        self.assertIn('EastOnly', self.brain.respond('Obsidian answer Pine East lead').text)
        for question in ('Pine lead', 'Cedar and Pine East lead'):
            result = self.brain.respond('Obsidian answer ' + question)
            self.assertIn('dated_clarify', result.stages)
            self.assertNotIn('HIDDEN', result.text)
            self.assertNotIn('EastOnly', result.text)

    def test_invalid_and_conflicting_records_never_fall_back_to_older_values(self):
        for row in ('2026-01-01 | Status | new', '2026-02-30 | Status | other', '2026-05-10 | Status | '):
            self.note('2026-01-01 | Status | HIDDEN\n' + row)
            response = self.brain.respond('Obsidian answer Cedar status')
            self.assertTrue({'dated_invalid', 'dated_conflict'} & set(response.stages))
            self.assertNotIn('HIDDEN', response.text)

    def test_unsupported_time_and_fields_do_not_guess(self):
        self.note('2026-01-01 | Status | HIDDEN')
        for query in ('status yesterday', 'status 2026-02-29', 'status 2027-01-01',
                      'status between 2026-02-04 and 2026-03-04', 'status and deadline', 'status last week'):
            answer = self.brain.respond('Obsidian answer Cedar ' + query)
            self.assertIn('dated_help', answer.stages)
            self.assertNotIn('HIDDEN', answer.text)

    def test_briefing_is_scoped_and_preserves_focus(self):
        for project, label, value in [('cedar', 'Next step', 'obsolete'), ('cedar', 'Next step', 'check audio'),
                                      ('cedar', 'Fix', 'swap cable'), ('elm', 'Decision', 'unrelated')]:
            project_memory.save_observation(self.owner, project, label, value, db_path=self.db,
                                            now=self.now, check=lambda: None)
        for i in range(6):
            project_memory.save_observation(self.owner, 'cedar', 'Decision', f'choice {i}', db_path=self.db,
                                            now=self.now, check=lambda: None)
        self.brain.active_project = 'elm'
        response = self.brain.respond('LYA, brief me on project Cedar.')
        self.assertEqual(response.route, 'project-memory')
        for text in ('check audio', 'swap cable', 'choice 5', 'saved note #'):
            self.assertIn(text, response.text)
        for text in ('obsolete', 'choice 0', 'unrelated'):
            self.assertNotIn(text, response.text)
        self.assertEqual(self.brain.active_project, 'elm')

    def test_disabled_memory_and_bad_budget_do_not_read(self):
        with patch.dict(os.environ, {'LYA_PROJECT_MEMORY_AUTO': '0'}), \
                patch('brain.notes.retrieve') as read, patch('brain.tasks.list_tasks') as listing:
            for request in ('Brief me on project Cedar', 'Plan my day for 0 minutes',
                            'Plan my day for 25 hours', 'Plan my day and send it'):
                self.assertEqual(self.brain.respond(request).route, 'blocked')
            read.assert_not_called()
            listing.assert_not_called()

    def test_plan_respects_time_priority_identity_and_completion(self):
        for title in ('[50m] Draft', '[30m] [high] Test', '[20m] Review', '[10m] Done', 'Untimed'):
            self.assertEqual(self.brain.respond('task add ' + title).route, 'local-tasks')
        self.brain.respond('task done 4')
        other = store.create_person('Other', 'admin', db_path=self.db)
        tasks.add(other, '[1m] OTHER', db_path=self.db)
        before = tasks.list_tasks(self.owner, db_path=self.db)
        plan = self.brain.respond('Please plan my day for 1 hour')
        self.assertEqual(plan.route, 'local-tasks')
        for part in ('50 of 60', '0–30 min · #2', '30–50 min · #3', '#1 (50 min)', '#5'):
            self.assertIn(part, plan.text)
        for part in ('OTHER', 'Done', 'Draft'):
            self.assertNotIn(part, plan.text)
        self.assertEqual(before, tasks.list_tasks(self.owner, db_path=self.db))

    def test_per_request_estimate_does_not_change_existing_tasks(self):
        self.brain.respond('task add Check audio')
        self.brain.respond('task add [10m] Check display')
        first = self.brain.respond('Hey LYA, can you plan my day for 30 minutes assuming 20 minutes each?')
        self.assertIn('30 of 30', first.text)
        self.assertIn('Check audio', first.text)
        second = self.brain.respond('Plan my day')
        self.assertIn('10 of 60', second.text)
        self.assertNotIn('Check audio', second.text)
        self.assertIn('No usable duration', second.text)

    def test_help_is_owner_scoped(self):
        self.assertIn('plan my day', self.brain.capability_help())
        self.assertIn('Obsidian snapshot', self.brain.capability_help())
        self.brain.bind_session(Session(id='guest'))
        self.assertNotIn('Obsidian snapshot', self.brain.capability_help())
        self.assertNotIn('plan my day', self.brain.capability_help())
        self.assertNotIn('Obsidian answer', self.brain.capability_help())

    def test_project_session_combines_only_named_evidence_and_refreshes(self):
        project_memory.save_observation(self.owner, 'cedar-lab', 'Next step', 'check audio',
                                        db_path=self.db, now=self.now, check=lambda: None)
        for title in ('[project cedar-lab] [35m] [high] Measure delay', '[project cedar-lab] Listen',
                      '[project cedar] [1m] HIDDEN', 'HIDDEN', '[project cedar-lab] [45m] Extra'):
            self.assertEqual(self.brain.respond('task add ' + title).route, 'local-tasks')
        command = 'Plan a session for project Cedar Lab for 60 minutes assuming 20 minutes each'
        response = self.brain.respond(command)
        self.assertEqual(response.route, 'project-memory')
        self.assertIn('plan_project_session', response.stages)
        for value in ('check audio', '55 of 60', 'Measure delay', 'Listen'):
            self.assertIn(value, response.text)
        self.assertNotIn('HIDDEN', response.text)
        self.assertNotIn('Extra', response.text)
        self.brain.respond('task done 1')
        self.assertNotIn('Measure delay', self.brain.respond(command).text)
        self.assertIn('No open tasks tagged', self.brain.respond('Plan a session for project Elm for 20m').text)
        self.assertIn('[cedar-lab] Extra', self.brain.respond('Plan my day for 2 hours').text)

    def test_session_needs_both_approvals_before_reading(self):
        self.brain.approve = Mock(side_effect=[True, False])
        with patch('brain.project_memory.briefing') as brief, patch('brain.tasks.list_tasks') as listing:
            answer = self.brain.respond('Plan a session for project Cedar for 30 minutes')
            self.assertEqual(answer.route, 'blocked')
            self.assertEqual([c.args[0] for c in self.brain.approve.call_args_list], ['memory_read', 'tasks'])
            brief.assert_not_called()
            listing.assert_not_called()

    def test_private_content_cannot_start_another_action(self):
        self.note('2026-01-01 | Next step | task add trigger\n2026-01-02 | Decision | open calculator')
        self.assertIn('task add trigger', self.brain.respond('Obsidian answer Cedar next step').text)
        self.assertEqual(tasks.list_tasks(self.owner, db_path=self.db), [])
        self.assertIn('dated_help', self.brain.respond('Obsidian answer Cedar and Unknown decision').stages)

    def test_missing_owner_and_unreadable_vault_hide_results_and_paths(self):
        self.note('2026-01-01 | Fix | HIDDEN')
        person = store.get_person(self.owner, db_path=self.db)
        with patch.object(store, 'get_person', side_effect=[person, person, None]):
            denied = self.brain.respond('Obsidian answer Cedar fix')
        self.assertEqual(denied.route, 'blocked')
        self.assertNotIn('HIDDEN', denied.text)
        with patch('brain.obsidian.read_notes', side_effect=PermissionError(str(self.path))):
            denied = self.brain.respond('Obsidian answer Cedar fix')
        self.assertEqual(denied.route, 'blocked')
        self.assertNotIn(str(self.root), denied.text)

    def test_denial_and_guest_do_not_read_or_route_to_model(self):
        with patch('brain.obsidian.read_notes') as read, patch('brain.tasks.list_tasks') as listing, \
                patch('brain.notes.retrieve') as retrieve:
            self.brain.approve = lambda *_: False
            for session in (self.session, Session(id='guest')):
                self.brain.bind_session(session)
                for request in ('Obsidian answer Pine status', 'Obsidian timeline Pine status',
                                'Obsidian snapshot Cedar', 'What changed in Obsidian for Pine since yesterday?',
                                'Brief me on project Cedar', 'Plan my day'):
                    self.assertEqual(self.brain.respond(request).route, 'blocked')
            for mock in (read, listing, retrieve):
                mock.assert_not_called()

    def test_cancel_while_reading_tasks(self):
        event = threading.Event()
        with patch('brain.tasks.list_tasks', side_effect=lambda *a, **kw: event.set() or []):
            self.assertEqual(self.brain.respond('Plan my day', event).route, 'cancelled')

    def test_owner_expiry_and_switch_discard_briefing(self):
        def expired(*args, **kwargs):
            self.now += 900
            return 'HIDDEN'

        def switched(*args, **kwargs):
            self.brain.bind_session(Session(id='guest'))
            return 'HIDDEN'

        for change in (switched, expired):
            self.brain.bind_session(self.session)
            with patch('brain.project_memory.briefing', side_effect=change):
                reply = self.brain.respond('Brief me on project Cedar')
            self.assertIn(reply.route, ('blocked', 'cancelled'))
            self.assertNotIn('HIDDEN', reply.text)

    def test_revoked_phone_rechecked_before_disclosure(self):
        key = {'person_id': self.owner, 'credential': 'fixture', 'user_handle': 'fixture'}
        self.brain.bind_session(Session('admin', 'Test', 'bound', self.owner, self.now+30, binding(key)))
        self.note('2026-01-01 | Lead | HIDDEN')
        with patch.object(store, 'get_owner_passkey', side_effect=[key, None]):
            reply = self.brain.respond('Obsidian answer Pine lead')
        self.assertEqual(reply.route, 'blocked')
        self.assertNotIn('HIDDEN', reply.text)


class PlannerChecks(unittest.TestCase):
    def test_small_schedules_agree_with_exhaustive_search(self):
        rng = random.Random(18)
        for _ in range(100):
            items = [day_plan.Task(i, rng.randint(1, 60), rng.choice([True, False]), 'x') for i in range(8)]
            budget = rng.randint(1, 150)
            used, chosen = day_plan.select(items, budget, lambda: None)
            optimum = max((sum(t.high for t in group), n, -duration)
                          for n in range(9) for group in combinations(items, n)
                          if (duration := sum(t.minutes for t in group)) <= budget)
            self.assertEqual(used, sum(items[i].minutes for i in chosen))
            self.assertEqual((sum(items[i].high for i in chosen), len(chosen), -used), optimum)
