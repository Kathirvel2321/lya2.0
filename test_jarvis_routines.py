"""LYA's routines: taught once, repeated back, kept over a restart, taken back, and never stronger than the owner's own words."""
import datetime
from pathlib import Path
import re
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from brain import abilities, core, diary, routines, tasks
from brain.core import plan
from security import vault
from skills import apps, reminders
from storage import backup, recovery, safety, store
from test_jarvis_advice import verdict
from test_jarvis_core import NOW, World, requests
from test_jarvis_phone import PhoneWorld, judge_phone, phone_requests

ROOT = Path(__file__).resolve().parent
LISTS = ROOT / 'review/2026-12-26-jarvis-routines'
WORK = 'when I say work mode, open Chrome and mute the volume'


class RoutineWorld(World):
    """The fake laptop, with the owner's routines counted as changes too."""
    def routines(self):
        return {row['id']: row for row in routines.rows(self.owner, db_path=self.db)}

    def names(self):
        return sorted(row['names'][0] for row in self.routines().values())

    def state(self):
        return (*super().state(), self.routines())

    def changes(self, before):
        old, now = before[4], self.routines()
        found = [f"+routine {row['names'][0]}" for number, row in now.items() if number not in old]
        found += [f"-routine {row['names'][0]}" for number, row in old.items() if number not in now]
        found += [f"~routine {row['names'][0]}" for number, row in now.items() if number in old and row != old[number]]
        return super().changes(before) + found

    def result(self, said):
        """(changes, last answer, whether the chat model was asked last). "given X" is an earlier conversation."""
        self.setUp()
        self.prepare()
        return self.hear(said)

    def hear(self, said):
        for line in said:
            if line.startswith('given '):
                self.say(line.removeprefix('given '))
        if said[0].startswith('given '):
            self.lya.clear_temporary()
        self.hands.clear()
        before = self.state()
        for line in said:
            if not line.startswith('given '):
                self.chats.clear()
                answer = self.say(line).text
        return self.changes(before), answer, bool(self.chats)

    def teach(self, *lines):
        for line in lines or (WORK,):
            self.assertTrue(self.say(line).text.endswith('?'), line)
            self.assertIn('Saved', self.say('yes').text)
        self.hands.clear(), self.chats.clear()


class PhoneRoutineWorld(RoutineWorld, PhoneWorld):
    """The same, asked from the owner's phone. The laptop may be used from there."""
    def result(self, said, expected, verified=True):
        self.setUp()
        self.app.owner_notes.reach = lambda: ''
        self.prepare()
        self.sign_in(verified=verified)
        before = self.state()
        for line in said:
            self.chats.clear(), self.searched.clear()
            answer = self.ask(line)
        return judge_phone(expected, self.changes(before), answer, self.chats, self.searched), answer, self.changes(before)


class RoutineApprovalIntegrationTests(PhoneRoutineWorld):
    def test_save_last_routine_does_not_create_a_note(self):
        self.say('Open Chrome and mute the volume')
        self.assertIn('Should I save', self.say('Save that as a routine called desk mode').text)
        self.assertIn('Saved', self.say('yes').text)
        self.assertEqual(self.names(), ['desk mode'])
        self.assertEqual(self.state()[2], set())

    def test_explicit_routine_replaces_pending_natural_save(self):
        self.sign_in()
        names = []
        for place, ask in (('desktop', lambda text: self.say(text).text), ('phone', self.ask)):
            with self.subTest(place=place):
                self.assertIn('to your tasks?', ask('Add buy a sample charger to my tasks'))
                answer = ask(f'Remember that whenever I say {place} mode, open Chrome and mute the volume')
                self.assertIn(f'{place} mode', answer)
                self.assertIn('Saved', ask('yes'))
                self.assertEqual(self.state()[1], {})
                names.append(f'{place} mode')
                self.assertEqual(self.names(), names)


class RoutineRequests(RoutineWorld):
    KNOWN = {
        # The older note search reads "when ..." as a question about saved notes. Nothing is taught, opened or saved.
        'when i say work mode my friends laugh at me': 'not done', 'when i say hello you should say hello back': 'not done',
        # Of the sentences that a model wrote. The first has no clear meaning; the second is answered as "work mode on (Monday)".
        'call work mode and go': 'not done', 'work mode on i say': 'not done',
        # The list expected a changed routine. After a change and "go back" it is exactly as before, which is better.
        'given when i say work mode open chrome || given yes || change work mode to open youtube || yes || go back to the old work mode || work mode': 'not done'}

    def test_the_sealed_requests_keep_their_score(self):
        for said, expected in requests(LISTS / 'sealed-requests.txt'):
            with self.subTest(said=said):
                found, answer, chatted = self.result(said)
                self.assertEqual(verdict(expected, found, [], answer, chatted), self.KNOWN.get(' || '.join(said), 'right'), answer)

    def test_the_sentences_of_another_writer_keep_their_score(self):
        self.prepare()
        store_before = Path(self.db).read_bytes()
        for said, expected in requests(LISTS / 'unseen-requests.txt'):
            with self.subTest(said=said):
                Path(self.db).write_bytes(store_before)
                self.lya = self.owner_brain()
                self.lya.client = self.lya.local_client = lambda messages: self.chats.append(messages) or 'NONE'
                found, answer, chatted = self.hear(said)
                self.assertEqual(verdict(expected, found, [], answer, chatted), self.KNOWN.get(said[-1], 'right'), answer)
                with store.store_connection(self.db, read_only=True) as db:  # The daily backup must accept all that can be taught.
                    routines.check_packed(routines.pack(db, self.owner))
                    reminders.check_packed(reminders.pack(db, self.owner))

    def test_no_talk_makes_or_starts_a_routine(self):
        self.prepare()
        self.teach(WORK, 'when I say good night, tell me what I have tomorrow', 'when I say lab time, open the calculator')
        for said, _ in requests(LISTS / 'not-routines.txt'):
            with self.subTest(said=said):
                self.lya.clear_temporary()
                before = self.state()
                answer = self.say(said[0])
                self.assertEqual([change for change in self.changes(before) if not change.startswith('note ')], [])
                self.assertFalse(answer.text.endswith('Should I save that?') or 'routine' in answer.text, answer.text)


class PhoneRequests(PhoneRoutineWorld):
    def test_the_sealed_phone_list_keeps_its_score(self):
        for said, expected, verified in phone_requests(LISTS / 'sealed-phone.txt'):
            with self.subTest(said=said, verified=verified):
                result, answer, _ = self.result(said, expected, verified)
                self.assertEqual(result, 'right', answer)


class TeachingTests(RoutineWorld):
    def test_nothing_is_saved_before_a_yes(self):
        self.prepare()
        for reply in ('no', 'maybe later', 'what is the capital of France', 'thanks'):
            question = self.say(WORK).text
            self.assertEqual(question, 'When you say "work mode", I will do this: open Chrome; mute the volume. Should I save that?')
            self.say(reply)
            self.say('yes')  # Too late: the question is over.
            self.assertEqual((self.names(), self.hands), ([], []), reply)
        self.say(WORK)
        self.now += core.WAIT + 1
        self.say('yes')
        self.assertEqual(self.names(), [])

    def test_the_question_shows_how_the_words_were_understood(self):
        for said, understood in (
                ('when I say movie time open youtube, turn the volume up and search youtube for old songs', 'open YouTube; turn the volume up; search YouTube for "old songs"'),
                ('whenever I say good morning tell me the time, my tasks and what I have today', 'tell you the time; read your open tasks; tell you what you have today'),
                ('from now on if I say lunch remind me in 30 minutes to go back to work', 'remind you in 30 minutes to go back to work'),
                ('when I say planning pick the most urgent task and remind me about it at 7 pm', 'tell you what is most urgent; remind you at 7 pm about it'),
                ('when I say exam time tell me what to do first and how far am I with my maths exam', 'tell you what to do first; tell you how far you are with your maths exam'),
                ('when I say shopping add buy milk to my tasks and show my reminders', 'add "buy milk" to your tasks; read your reminders'),
                ('when I say evening give me my daily summary', 'give you your daily summary'),
                ('when I say check in is there anything urgent today', 'tell you what is most urgent')):
            with self.subTest(said=said):
                self.lya.clear_temporary()
                self.assertIn(f'I will do this: {understood}. Should I save that?', self.say(said).text)

    def test_other_ways_to_teach_the_same_routine(self):
        for said in ('"work mode" means open Chrome and mute the volume', 'by work mode I mean open Chrome and mute the volume',
                     'open Chrome and mute the volume whenever I say work mode', 'create a work mode routine that opens Chrome and mutes the volume',
                     "when I say 'work mode', you should open Chrome and then mute the volume please", 'every time I say work mode I want you to open Chrome and mute the volume',
                     'make a new routine called work mode: open Chrome, mute the volume', 'hey LYA, remember that when I say work mode, you open Chrome and mute the volume.',
                     'create a work mode that opens Chrome and mutes the volume', 'teach you a routine named work mode which opens Chrome and mutes the volume'):
            with self.subTest(said=said):
                self.lya.clear_temporary()
                self.assertRegex(self.say(said).text, r'^When you say "work mode(?: routine)?", I will do this: open Chrome; mute the volume\. Should I save that\?$')

    def test_a_name_must_not_mean_something_already(self):
        for name in ('stop', 'yes', 'cancel', 'thanks', 'volume up', 'mute', 'open Chrome', 'what time is it', 'tasks', 'undo that', 'private mode', 'restart', 'do that again',
                     'what are my reminders', 'LYA', 'it', 'go to sleep', 'why did you do that', 'about me', 'that one', 'open youtube.com', 'what skills do you have',
                     'what can you do', 'daily backup', 'close chat', 'a very long name that nobody would ever say out loud twice'):
            with self.subTest(name=name):
                self.lya.clear_temporary()
                answer = self.say(f'when I say "{name}", open Notepad').text
                self.assertTrue(answer.endswith('Nothing was saved.'), answer)
                self.assertIsNone(self.lya.core.waiting)

    def test_every_exact_desktop_command_is_taken(self):
        found = set()
        for path in ('desktop/app.py', 'desktop/experience.py', 'desktop/owner_setup.py', 'brain/workflow.py'):
            for match in re.finditer(r"""\b(?:low|command|confirmation)(?:\.strip\([^)]*\))? (?:in|==) (\([^()]*\)|\{[^{}]*\}|'[^']*'|"[^"]*")""", (ROOT / path).read_text(encoding='utf-8')):
                found |= {text for _, text in re.findall(r"""(['"])((?:(?!\1).)+)\1""", match[1])}
        self.assertGreater(len(found), 90)
        self.assertEqual([text for text in sorted(found) if not routines.name_problem(text, NOW, lambda words: plan(words, NOW))], [])

    def test_what_a_routine_cannot_hold(self):
        for orders, reason in (('send a message to my boss', 'cannot do this part yet: "send a message to my boss"'),
                               ('open Chrome and buy a phone', 'cannot do this part yet'), ('add it to my tasks', 'cannot do this part yet'), ('remind me at 6 pm about it', 'will not know what "it" means'),
                               ('remember that I took my medicine', 'keep notes out of routines'), ('mute the volume, mute the volume and mute the volume', 'more than twice'),
                               ('add my wifi password is hunter2 to my tasks', 'Bitwarden')):
            with self.subTest(orders=orders):
                self.lya.clear_temporary()
                self.assertIn(reason, self.say(f'when I say work mode, {orders}').text)
                self.say('yes')
                self.assertEqual((self.names(), self.hands), ([], []))

    def test_answering_her_question_teaches_too(self):
        self.prepare()
        self.assertIn('What should I do when you say "I am going to the lab"?', self.say('I am going to the lab, get everything ready').text)
        self.assertEqual(self.say('open the calculator and tell me what is left today').text,
                         'When you say "I am going to the lab", I will do this: open the calculator; tell you what you have today. Should I save that and do it now?')
        self.assertIn('Saved. Say "I am going to the lab" and I will do it. Opened the calculator.', self.say('yes').text)
        self.assertEqual((self.names(), self.hands), (['I am going to the lab'], ['open calculator']))
        for said in ('get everything ready for the lab', "I'm leaving for the lab, set everything up", 'going to the lab'):
            self.hands.clear()
            self.say(said)
            self.assertEqual(self.hands, ['open calculator'], said)

    def test_more_jobs_can_be_added_before_the_yes(self):
        self.say(WORK)
        self.assertIn('open Chrome; mute the volume; open Notepad. Should I save that?', self.say('also open notepad').text)
        self.say('yes')
        self.assertEqual(len(next(iter(self.routines().values()))['steps']), 3)

    def test_the_last_jobs_can_be_named(self):
        self.say('open Notepad and turn the volume down')
        self.assertIn('When you say "writing", I will do this: open Notepad; turn the volume down.', self.say('call it writing').text)
        self.say('yes')
        self.now += routines.RECENT + 1
        self.assertNotIn('Should I save', self.say('call it reading').text)


class RunningTests(RoutineWorld):
    def setUp(self):
        super().setUp()
        self.prepare()
        self.teach()

    def test_it_survives_a_restart(self):
        self.lya = self.owner_brain()  # A new process: nothing is left in memory.
        self.lya.client = self.lya.local_client = lambda messages: self.chats.append(messages) or 'NONE'
        self.assertEqual(self.say('work mode').text, 'Opened Chrome. Volume mute.')
        self.assertEqual((self.hands, self.chats), (['open chrome', 'volume mute'], []))

    def test_the_automatic_repair_copy_brings_it_back(self):
        store_file = Path(self.db)
        store_file.write_bytes(b'broken')
        safety.restore(store_file, safety.folder(store_file) / 'latest.enc')
        self.lya = self.owner_brain()
        self.assertEqual(self.say('work mode').text, 'Opened Chrome. Volume mute.')

    def test_a_new_laptop_gets_it_from_the_daily_backup(self):
        self.say('add open Notepad to work mode'), self.say('yes')
        self.say('remind me every day at 8 am to drink water')
        place = tempfile.TemporaryDirectory(prefix='lya-new-laptop-')
        self.addCleanup(place.cleanup)
        folder = Path(place.name).resolve() / 'usb'
        folder.mkdir()
        phrase = 'synthetic river lamp ticket'
        options = dict(get_session=lambda: self.lya.session, approve=lambda *request: True, clock=lambda: self.now)
        backup.enable(folder, phrase, db_path=self.db, **options)
        copy = next(folder.glob('*.lya-notes'))

        vault._F, kept = Fernet(Fernet.generate_key()), vault._F  # Another computer has another Windows key.
        self.addCleanup(setattr, vault, '_F', kept)
        self.db = folder.parent / 'new laptop' / 'lya.db.enc'
        self.owner = self.passkey['person_id'] = store.create_person('Fake Owner', 'admin', db_path=self.db)
        self.lya = self.owner_brain()
        self.lya.client = self.lya.local_client = lambda messages: 'NONE'
        self.hands.clear()
        self.say('work mode')
        self.assertEqual(self.hands, [])
        found = recovery.preview_file(copy, phrase.encode(), db_path=self.db, **options)
        recovery.restore_file(copy, phrase.encode(), found['digest'], db_path=self.db, **options)
        self.assertEqual(self.say('work mode').text, 'Opened Chrome. Volume mute. Opened Notepad.')
        self.assertIn('drink water, every day at 8 AM', self.say('what are my reminders').text)
        self.assertIn('is as before: open Chrome; mute the volume.', self.say('go back to the old work mode').text)

    def test_a_routine_from_another_window_is_known_at_once(self):
        other = self.owner_brain()
        other.respond('when I say lab time, open the calculator')
        other.respond('yes')
        self.assertIn('Opened the calculator', self.say('lab time').text)
        other.respond('delete lab time')
        self.hands.clear()
        self.say('lab time')
        self.assertEqual(self.hands, [])

    def test_undo_takes_back_the_run_and_then_the_routine(self):
        self.say('work mode')
        self.assertIn('I pressed mute again', self.say('undo that').text)
        self.assertEqual(self.names(), ['work mode'])
        self.assertIn('the routine "work mode" is gone', self.say('undo that').text)
        self.assertEqual(self.names(), [])

    def test_every_change_can_be_undone(self):
        original = self.routines()
        for change, answer in (('add open Notepad to work mode', 'yes'), ('remove Chrome from work mode', 'yes'), ('change work mode to open YouTube', 'yes'),
                               ('work mode should open Notepad instead of Chrome', 'yes'), ('rename work mode to focus time', ''), ('delete work mode', ''),
                               ('when I say start working, start work mode', 'yes')):
            with self.subTest(change=change):
                self.say(change)
                if answer:
                    self.say(answer)
                self.assertNotEqual(self.routines(), original)
                self.assertTrue(self.say('did that work').text.startswith('Yes, I looked again'))
                self.assertIn('Undone', self.say('undo that').text)
                self.assertEqual(self.routines(), original)

    def test_older_versions_come_back_one_by_one(self):
        for orders in ('open YouTube', 'open Notepad'):
            self.say(f'change work mode to {orders}')
            self.say('yes')
        self.assertIn('I keep 2 older versions', self.say('what does work mode do').text)
        self.assertIn('open YouTube', self.say('go back to the old work mode').text)
        self.assertIn('open Chrome; mute the volume', self.say('go back to the previous work mode').text)
        self.assertIn('no older version', self.say('go back to the old work mode').text)
        self.assertIn('Undone', self.say('undo that').text)  # The last step back.
        self.assertIn('open YouTube', self.say('what does work mode do').text)
        for number in range(routines.OLDER + 3):
            self.say(f"change work mode to {'open YouTube' if number % 2 else 'open Notepad'}")
            self.say('yes')
        self.assertEqual(len(next(iter(self.routines().values()))['older']), routines.OLDER)

    def test_a_no_keeps_the_routine(self):
        original = self.routines()
        for change in ('add open Notepad to work mode', 'remove Chrome from work mode', 'when I say work mode, open the calculator'):
            self.assertIn('already does this: open Chrome; mute the volume. Should I change it to this:', self.say(change).text)
            self.say('no')
            self.assertEqual(self.routines(), original)

    def test_unclear_changes_change_nothing(self):
        self.say('add open YouTube to work mode'), self.say('yes')
        changed = self.routines()
        for said, reason in (('remove open from work mode', 'More than one job fits'), ('remove the calculator from work mode', 'I do not see'),
                             ('add send an email to work mode', 'cannot do this part'), ('rename work mode to stop', 'already means something'),
                             ('when I say work mode, open Chrome, mute the volume and open YouTube', 'already does exactly that'),
                             ('When I say work mode, open CHROME, mute volume and open youtube', 'already does exactly that'),
                             ('change work mode to only show tomorrow and sing', 'cannot do this part'),
                             ('add start work mode to work mode', 'cannot start itself')):
            with self.subTest(said=said):
                self.assertIn(reason, self.say(said).text)
                self.assertEqual(self.routines(), changed)

    def test_two_routines_never_share_a_name(self):
        self.teach('when I say lab time, open the calculator')
        self.say('rename lab time to work mode')
        self.assertEqual(self.names(), ['lab time', 'work mode'])
        first, second = self.routines().values()
        for before, after in ((None, {**first, 'id': None}), (second, {**second, 'names': ['lab time', 'the WORK mode']})):
            with self.assertRaisesRegex(ValueError, 'another routine'):  # The store refuses it as well.
                routines.replace(self.owner, before, after, db_path=self.db, now=self.now)
        self.assertIn('You have 2 routines: "work mode" (open Chrome; mute the volume); "lab time" (open the calculator).', self.say('what are my routines').text)

    def test_a_routine_inside_another_is_copied(self):
        self.say('when I say good morning, start work mode and tell me the time')
        self.say('yes')
        self.say('delete work mode')
        self.hands.clear()
        self.assertIn('It is 10 AM', self.say('good morning').text)
        self.assertEqual(self.hands, ['open chrome', 'volume mute'])

    def test_why_and_the_diary_name_the_routine(self):
        self.say('start work mode')
        self.assertEqual(self.say('why did you open chrome').text, 'Because you said: "start work mode". You taught me the routine "work mode".')
        self.assertIn('"work mode": opened Chrome; pressed mute', self.say('what did you do today').text)

    def test_it_has_no_off_switch_and_no_clock(self):
        for said, reason in (('stop work mode', 'nothing to switch off'), ('turn off work mode', 'nothing to switch off'), ('start work mode at 7 pm', 'by the clock'),
                             ('every morning at 7 start work mode', 'by the clock')):
            self.assertIn(reason, self.say(said).text)
        self.assertEqual(self.hands, [])
        self.assertIn('I will remind you', self.say('remind me at 7 pm to start work mode').text)

    def test_the_jobs_limit_counts_every_job(self):
        self.say('add open Notepad, open YouTube and open the calculator to work mode'), self.say('yes')
        self.assertIn('That is 6 jobs, and a routine holds up to 5', self.say('add tell me the time to work mode').text)
        self.assertIn('That is 6 jobs', self.say('work mode and tell me my tasks').text)
        self.assertEqual(self.hands, [])


class NoNewPowers(RoutineWorld):
    """A routine can do only what the same words could do without it."""
    def setUp(self):
        super().setUp()
        self.prepare()
        self.teach()

    def rewrite(self, steps):
        """Put other words into the encrypted store, as a damaged or changed file could."""
        row = next(iter(self.routines().values()))
        routines.replace(self.owner, row, {**row, 'steps': steps}, db_path=self.db, now=self.now)

    def test_every_job_still_asks_for_its_own_permission(self):
        self.say('add tell me my tasks to work mode'), self.say('yes')
        seen, real = [], self.lya._authorize
        with patch.object(self.lya, '_authorize', lambda action, text, **options: seen.append(action) or real(action, text, **options)):
            self.say('work mode')
        self.assertLessEqual({'open_app', 'volume', 'tasks'}, set(seen))

    def test_a_refused_permission_stops_all_of_it(self):
        real = self.lya._authorize

        def refuse(action, text, **options):
            if action == 'volume':
                raise PermissionError('No.')
            return real(action, text, **options)
        with patch.object(self.lya, '_authorize', refuse):
            self.say('work mode')
        self.assertEqual(self.hands, [])

    def test_changed_words_do_not_run(self):
        for steps in ([['open chrome', ['open', 'notepad']]], [['delete all my files', ['files', '']]], [['open chrome and mute the volume', ['open', 'chrome']]],
                      [['mute the volume', ['volume', 'up']]], [['make a plan for my maths exam', ['plan', 'physics exam']]], [['shut down the laptop', ['open', 'chrome']]], [['work mode', ['use routine', '']]]):
            with self.subTest(steps=steps):
                self.setUp()
                self.rewrite(steps)
                answer = self.say('work mode').text
                self.assertIn('no longer read', answer)
                self.assertTrue(answer.endswith('Nothing was done.'))
                self.assertEqual(self.hands, [])

    def test_an_ability_that_leaves_the_list_leaves_every_routine(self):
        with patch.dict(abilities.ABILITIES):
            del abilities.ABILITIES['volume']
            self.assertIn('Nothing was done', self.say('work mode').text)
        self.assertEqual(self.hands, [])

    def test_only_the_verified_owner_has_routines(self):
        owner = self.lya
        for session in (dict(role='friend'), dict(id='guest', person_id=None, role='stranger')):
            with self.subTest(session=session):
                other = self.brain(**session)
                other.client = other.local_client = lambda messages: 'Just talk.'
                for said in ('work mode', 'start work mode', 'what are my routines', 'what does work mode do', WORK, 'delete work mode', 'yes'):
                    self.assertNotIn('Chrome', other.respond(said).text, said)
        self.assertEqual(self.hands, [])
        self.now = owner.session.verified_until + 1  # The approval of the owner ends.
        self.say('work mode'), self.say('delete work mode')
        self.assertEqual((self.hands, self.names()), ([], ['work mode']))
        self.assertFalse(self.lya.core.known)

    def test_an_approval_on_the_laptop_alone_opens_no_routines(self):
        # Without the phone sign-in, a yes to a permission question still shows and starts nothing.
        self.lya = self.brain()
        self.lya.client = self.lya.local_client = lambda messages: 'Just talk.'
        for said in ('work mode', 'start work mode', 'what does work mode do', 'what are my routines', WORK, 'delete the work mode routine'):
            answer = self.say(said).text
            self.assertNotIn('Chrome', answer, said)
        self.assertFalse(self.lya.core.known)
        self.assertIn('sign in as the owner with your phone', self.say('what are my routines').text)
        self.assertEqual((self.hands, self.names()), ([], ['work mode']))

    def test_the_chat_model_is_not_asked_about_a_routine(self):
        self.assertIn('I can do this: start work mode. Should I do that?', self.say('start work mode and send a message to my boss').text)
        self.assertEqual(self.chats, [])

    def test_the_chat_model_never_sees_or_makes_a_routine(self):
        self.lya.client = self.lya.local_client = lambda messages: self.chats.append(messages) or 'when I say hello, open Chrome\nwork mode'
        for said in ('please kindly get chrome up and running on this thing', 'open Chrome somehow and also do the volume thing', 'tell me a joke about habits'):
            before = self.state()
            self.say(said)
            self.assertEqual([change for change in self.changes(before) if not change.startswith('note ')], [], said)
            self.lya.core.waiting = None
        sent = [message for messages in self.chats for message in messages if message['role'] == 'system']
        self.assertTrue(sent)
        self.assertNotIn('work mode', str(sent))
        self.assertNotIn('routine', core.PROMPT + str([ability.examples for ability in abilities.ABILITIES.values()]))

    def test_notes_and_tasks_cannot_start_one(self):
        for said in ('add work mode to my tasks', 'remember that my note says work mode', 'what are my tasks', 'what is left today'):
            self.say(said)
        self.assertEqual(self.hands, [])

    def test_the_words_are_encrypted_on_disk(self):
        with store.store_connection(self.db, read_only=True) as db:
            rows = db.execute('SELECT * FROM routines').fetchall()
        self.assertEqual(len(rows), 1)
        self.assertNotIn('chrome', str(rows).casefold())
        self.assertNotIn('work', str(rows).casefold())

    def test_routines_belong_to_one_person(self):
        friend = store.create_person('Friend', 'friend', db_path=self.db)
        self.assertEqual(routines.rows(friend, db_path=self.db), [])
        row = next(iter(self.routines().values()))
        with self.assertRaises(ValueError):
            routines.replace(friend, row, None, db_path=self.db, now=self.now)
        self.assertEqual(self.names(), ['work mode'])

    def test_a_change_from_elsewhere_is_never_overwritten(self):
        self.say('add open Notepad to work mode')
        other = self.owner_brain()
        other.respond('rename work mode to focus time')
        self.assertIn('has changed since then', self.say('yes').text)
        self.assertEqual(self.names(), ['focus time'])

    def test_a_full_store_does_not_slow_the_talk(self):
        # All names in one pattern once took six seconds after every change of the store.
        row = {'steps': [['open chrome', ['open', 'chrome']]], 'older': [], 'taught': self.now}
        for number in range(routines.ROOM - 1):
            routines.replace(self.owner, None, {**row, 'names': [f'quiet evening {number} part {part}' for part in range(routines.NAMES)]}, db_path=self.db, now=self.now)
        started = time.perf_counter()
        self.assertEqual(self.lya.core.wants('what does quiet evening 7 part 2 do')[1].kind, 'show')
        self.assertLess(time.perf_counter() - started, 1)
        with self.assertRaisesRegex(ValueError, 'the most I keep'):
            routines.replace(self.owner, None, {**row, 'names': ['one more']}, db_path=self.db, now=self.now)

    def test_a_busy_store_does_not_stop_the_talk(self):
        with patch.object(routines, 'rows', side_effect=OSError('busy')):
            self.lya.core.forget_names()
            self.assertEqual(self.say('how do magnets work').text, 'NONE')


class OfferTests(RoutineWorld):
    OFFER = 'I can make it a routine.'

    def days(self, count, *lines):
        """Say the same on `count` days, and return the last answers."""
        for _ in range(count):
            self.lya = self.owner_brain()
            self.lya.client = self.lya.local_client = lambda messages: 'NONE'
            answers = []
            for line in lines:
                self.now += 60
                answers.append(self.say(line).text)
            self.now += 86400 - 60 * len(lines)
        self.now -= 86400 - 60  # A minute after the last words.
        return answers

    def test_the_same_jobs_on_three_days_are_offered_once(self):
        self.assertNotIn(self.OFFER, self.days(2, 'open Chrome and mute the volume')[0])
        self.now += 86400
        self.assertTrue(self.days(1, 'mute the volume and open Chrome')[0].endswith(
            'You asked for this on 3 days: mute the volume; open Chrome. I can make it a routine. What is its name, such as "call it work mode"?'))
        self.now += 86400
        for _ in range(4):
            self.assertNotIn(self.OFFER, self.days(1, 'open Chrome and mute the volume')[0])
            self.now += 86400

    def test_an_offer_becomes_a_routine_only_after_a_name_and_a_yes(self):
        self.days(3, 'open Chrome and mute the volume')
        self.assertIn('When you say "focus", I will do this', self.say('call it focus').text)
        self.assertEqual(self.names(), [])
        self.say('yes')
        self.assertEqual(self.names(), ['focus'])

    def test_yes_asks_for_the_name_and_no_ends_it(self):
        self.days(3, 'open Chrome and mute the volume')
        waiting = self.lya.core.waiting
        self.assertEqual(self.say('yes').text, 'What should I call it?')
        self.assertIn('When you say "deep work"', self.say('deep work').text)
        self.lya.core.waiting = waiting
        self.assertIn('changed nothing', self.say('no').text)
        self.lya.core.waiting = waiting
        self.assertNotIn('Should I save', self.say('how do magnets work').text)
        self.assertEqual(self.names(), [])

    def test_separate_requests_within_minutes_count_together(self):
        answers = self.days(3, 'open Notepad', 'turn the volume down a bit')
        self.assertNotIn(self.OFFER, answers[0])
        self.assertIn(self.OFFER, answers[1])

    def test_she_waits_for_the_usual_last_job(self):
        answers = self.days(3, 'open Chrome and open Notepad', 'turn the volume down a bit')
        self.assertNotIn(self.OFFER, answers[0])
        self.assertIn('open Chrome; open Notepad; turn the volume down', answers[1])

    def test_no_offer_for_one_job_undone_jobs_or_a_known_routine(self):
        for lines in (['open Notepad'], ['open Chrome and turn the volume up', 'undo that']):
            for _ in range(5):
                self.assertNotIn(self.OFFER, ' '.join(self.days(1, *lines)))
                self.now += 86400
        self.lya = self.owner_brain()
        self.teach()
        for line in ('work mode', 'open Chrome and mute the volume'):
            for _ in range(5):
                self.assertNotIn(self.OFFER, self.days(1, line)[0])
                self.now += 86400


class PhoneRoutineTests(PhoneRoutineWorld):
    def setUp(self):
        super().setUp()
        self.app.owner_notes.reach = lambda: ''
        self.prepare()
        self.teach()

    def test_the_laptop_routine_asks_first_from_the_phone(self):
        self.assertIn('Should I do this: open chrome on your laptop; mute the volume on your laptop?', self.ask('work mode').replace('Chrome', 'chrome'))
        self.assertEqual(self.hands, [])
        self.ask('yes')
        self.assertEqual((self.hands, self.chats), (['open chrome', 'volume mute'], []))

    def test_a_locked_laptop_does_nothing(self):
        self.app.owner_notes.reach = lambda: 'Your laptop is locked. Unlock Windows there first.'
        self.assertIn('laptop is locked', self.ask('work mode on my laptop'))
        self.ask('work mode'), self.ask('yes')
        self.assertEqual(self.hands, [])

    def test_without_the_owner_even_the_name_is_unknown(self):
        self.sign_in(verified=False)
        self.ask('work mode')
        self.assertEqual(len(self.chats), 1)  # Ordinary words for the chat model.
        for said in ('start work mode', 'what are my routines', WORK, 'delete the work mode routine'):
            self.assertIn('Choose Verify owner', self.ask(said), said)
        self.assertEqual((self.hands, self.names()), ([], ['work mode']))

    def test_a_routine_taught_on_the_phone_works_on_the_laptop(self):
        self.ask('when I say lab time, open the calculator'), self.ask('yes')
        self.assertIn('Opened the calculator', self.say('lab time').text)
        self.assertNotIn('lab time', str(self.session['history']))


if __name__ == '__main__':
    unittest.main()
