"""LYA's advice: what first, the summary, plans for exams and projects. Fake people, clocks and stores."""
import datetime
from itertools import zip_longest
import random
import re
import unittest
from unittest.mock import patch

from test_jarvis_core import NOW, REVIEW, World, approve_fixture_save, judge, requests
from test_jarvis_phone import VERIFY, PhoneWorld
from brain import advice, core, tasks
from security.policy import Session

LISTS = REVIEW.with_name('2026-12-24-jarvis-advice')
TODAY = datetime.date.fromtimestamp(NOW)  # Tuesday, 5 January 2027.


def verdict(expected, found, renamed, answer, chatted):
    """Like judge(), with "talk" for sentences that belong to the chat model and "~task" for new words of a task."""
    parts = [part.strip().replace('+note', 'note') for part in expected.split(';')]
    if 'talk' in parts:
        did = [change for change in found if not change.startswith('note ')]
        return 'wrong action' if did else 'right' if chatted else 'not done'
    return judge('; '.join(parts), [*found, *(f'~task {text}' for text in renamed)], answer)


class AdviceWorld(World):
    def renamed(self, before):
        now = self.state()[1]
        return [now[number]['text'] for number, row in before[1].items() if number in now and now[number]['text'] != row['text']]

    def result(self, said):
        """(changes, renamed tasks, last answer, whether the chat model was asked last)."""
        self.setUp()
        self.prepare()
        for line in said:
            if line.startswith('given '):
                self.say(line.removeprefix('given '))
                if approve_fixture_save(self.lya.core, ''):
                    self.say('yes')
        if said[0].startswith('given '):
            self.lya.clear_temporary()
        before = self.state()
        turns = [line for line in said if not line.startswith('given ')]
        for line, next_line in zip_longest(turns, turns[1:], fillvalue=''):
            self.chats.clear()
            answer = self.say(line).text
            if approve_fixture_save(self.lya.core, next_line):
                answer = self.say('yes').text
        return self.changes(before), self.renamed(before), answer, bool(self.chats)

    def open_tasks(self):
        return [row['text'] for row in tasks.list_tasks(self.owner, db_path=self.db)]


class AdviceRequests(AdviceWorld):
    KNOWN = {
        # The plan now also saves the exam itself as its last task, when its date is not saved anywhere else.
        'make a plan for my chemistry exam || it is on 18 january || organic and inorganic || yes': 'wrong action'}

    def test_the_sealed_requests_keep_their_score(self):
        for said, expected in requests(LISTS / 'sealed-requests.txt'):
            with self.subTest(said=said):
                found, renamed, answer, chatted = self.result(said)
                self.assertEqual(verdict(expected, found, renamed, answer, chatted), self.KNOWN.get(' || '.join(said), 'right'), answer)


class TrueReasons(AdviceWorld):
    """Random days. A reader that knows only what was saved checks every reason LYA gives."""
    JOBS = ('paint the fence', 'wash the car', 'email the landlord', 'fix the bicycle', 'order new glasses', 'clean the oven', 'renew the passport',
            'sort the photos', 'sharpen the knives', 'water the cactus', 'repair the radio', 'iron the shirts')
    EXAMS = ('physics exam', 'biology test', 'history viva')

    @staticmethod
    def day(number):
        """The words LYA must use for a day, worked out here again."""
        day = TODAY + datetime.timedelta(days=number)
        return {-1: 'yesterday', 0: 'today', 1: 'tomorrow'}.get(number, f'on {day:%A}, {day.day} {day:%B}')

    def build(self, dice):
        """Save a random day. Return {task: (days until it matters or None, its allowed reasons)} and the exams."""
        self.setUp()
        jobs, truth, exams = list(self.JOBS), {}, {}
        dice.shuffle(jobs)
        self.now = NOW - 4 * 86400
        self.sign_in_again()
        for text in jobs[:dice.randint(1, 6)]:
            kind, ahead = dice.choice(('plain', 'plain', 'due', 'due', 'late', 'reminder', 'urgent', 'high')), dice.randint(0, 9)
            day = TODAY + datetime.timedelta(days=ahead)
            if kind == 'late':
                day = TODAY - datetime.timedelta(days=1)
                text, truth_of = f'{text} by {day.day} {day:%B}', (-1, {'it was due yesterday'})
            elif kind == 'due':
                text, truth_of = f'{text} by {day.day} {day:%B}', (ahead, {f'it is due {self.day(ahead)}'})
            elif kind == 'reminder':
                ahead = max(1, ahead)
                day = TODAY + datetime.timedelta(days=ahead)
                truth_of = ahead, {f'you have a reminder for it {self.day(ahead)}'}
                self.say(f'remind me on {day.day} {day:%B} at 5 pm to {text}')
            elif kind == 'urgent':
                text, truth_of = f'{text} urgent', (0, {'you called it urgent'})
            elif kind == 'high':
                text, truth_of = f'[20m] [high] {text}', (None, {'you marked it high'})
            else:
                truth_of = None, set()
            tasks.add(self.owner, text, now=self.now + len(truth), db_path=self.db)
            truth[re.sub(r'^\[20m\] \[high\] ', '', text)] = truth_of
        if len(truth) > 1 and dice.random() < .4:  # One task that waits for another.
            first = dice.choice(list(truth))
            plain = re.sub(r' (?:by .*|urgent)$', '', first)
            late, ahead = f'call the shop by {(TODAY + datetime.timedelta(days=2)).day} January after you {plain}', 2
            tasks.add(self.owner, late, now=self.now + 50, db_path=self.db)
            truth[late] = ahead, {f'it is due {self.day(ahead)}'}
            if truth[first][0] is None or truth[first][0] > ahead:
                truth[first] = ahead, {f'"{late}" has to wait for it, and it is due {self.day(ahead)}'}
        for name in dice.sample(self.EXAMS, dice.randint(0, 2)):
            ahead = dice.randint(1, 12)
            day = TODAY + datetime.timedelta(days=ahead)
            self.say(f'remember that my {name} is on {day.day} {day:%B}')
            self.say('yes')
            exams[f'prepare for your {name}'] = ahead - 1, {f'it is {self.day(ahead)}, and none of your tasks is about it'}
        self.now = NOW
        self.sign_in_again()
        self.lya.clear_temporary()
        return truth, exams

    def sign_in_again(self):
        self.lya = self.owner_brain()
        self.lya.client = self.lya.local_client = lambda messages: self.chats.append(messages) or 'NONE'

    def test_every_reason_is_true_and_the_soonest_comes_first(self):
        dice = random.Random(24)
        for number in range(60):
            with self.subTest(world=number):
                truth, exams = self.build(dice)
                everything = truth | exams
                soonest = min((day for day, _ in everything.values() if day is not None), default=None)
                answer = self.say('what should i do first today').text
                first = re.match(r'First: (.+?), because (.+?)\.(?: After that: (.+?)\.)?(?: Later| Should|$)', answer)
                if first:
                    self.assertIn(first[2], everything[first[1]][1], answer)
                    self.assertEqual(everything[first[1]][0], soonest, answer)
                else:
                    self.assertFalse([reasons for _, reasons in everything.values() if reasons], answer)
                    oldest = next(iter(truth))
                    self.assertTrue(f'this is only a guess: {oldest}, because it has waited longest' in answer
                                    or len(truth) == 1 and answer == f'You have only one open task: {oldest}.', answer)
                self.listed(self.say('what order should i do my tasks').text, truth)
                self.brief(self.say('give me my daily summary').text, everything)
                self.assertEqual(self.chats, [])

    def listed(self, answer, truth):
        body = re.match(r'In this order: (.+?)\.(?: The last| None of them|$)', answer)[1]
        items = [re.fullmatch(r'(.+?)(?: \(([^()]+)\))?', item) for item in body.split('; ') if not item.startswith('and ')]
        for item in items:
            self.assertTrue(item[2] in truth[item[1]][1] if item[2] else not truth[item[1]][1], answer)
        days = [truth[item[1]][0] for item in items if truth[item[1]][0] is not None]
        self.assertEqual(days, sorted(days), answer)
        self.assertEqual(len(items), min(len(truth), 6), answer)

    def brief(self, answer, everything):
        self.assertTrue(answer.startswith('Good morning. It is Tuesday, 5 January.'), answer)
        if start := re.search(r'Start with: (.+?), because (.+?)\.(?: Also| You have| Coming|$)', answer):
            self.assertIn(start[2], everything[start[1]][1], answer)
        for text in re.findall(r'Also late: (.+?)\.', answer):
            self.assertTrue(all(everything[item][0] < 0 for item in text.split('; ')), answer)


class PlanTests(unittest.TestCase):
    def test_every_part_gets_a_day_in_order_and_in_time(self):
        for count in range(1, 41):
            for length in range(1, 60):
                parts = [f'part {number}' for number in range(count)]
                days = [TODAY + datetime.timedelta(days=number) for number in range(length)]
                rows = advice.spread(parts, days, 9)
                self.assertEqual([part for _, group in rows for part in group], parts)
                self.assertEqual([day for day, _ in rows], sorted({day for day, _ in rows}))
                self.assertLessEqual(len(rows), 9)
                self.assertEqual(rows[-1][0], days[-1])
                sizes = [len(group) for _, group in rows]
                self.assertLessEqual(max(sizes) - min(sizes), 1)

    def test_the_parts_the_owner_names(self):
        for text, wanted in (
                ('chapters 1 to 3', ['chapter 1', 'chapter 2', 'chapter 3']), ('chapters one to three', ['chapter 1', 'chapter 2', 'chapter 3']),
                ('it covers units 1, 2 and 4', ['unit 1', 'unit 2', 'unit 4']), ('there are 3 units', ['unit 1', 'unit 2', 'unit 3']),
                ('three chapters', ['chapter 1', 'chapter 2', 'chapter 3']), ('chapter 2-4 and optics', ['chapter 2', 'chapter 3', 'chapter 4', 'optics']),
                ('Motion, heat and light', ['Motion', 'heat', 'light']), ('thermodynamics', ['thermodynamics']), ('the topics are cells, plants', ['cells', 'plants']),
                ('i need to buy motors and print the arm', ['buy motors', 'print the arm']), ("I don't know", []), ('no idea', []), ('everything', []),
                ('i am tired', None), ('what is that', None), ('chapters 1 to 3?', None), ('ok thanks', None), ('hello lya', None), ('', None),
                ('it will rain and i have no umbrella', None), ('my brother is home, he is hungry', None), ('open chrome', None)):
            with self.subTest(text=text):
                self.assertEqual(advice.topics(text), wanted)

    def test_days_in_the_owners_words(self):
        for text, day in (('on friday', 8), ('on the 14th', 14), ('14 january', 14), ('january 20', 20), ('tomorrow', 6), ('in two weeks', 19), ('on the 3rd', None),
                          ('next week', None), ('in january', None), ('this month', None), ('soon', None), ('before christmas', None)):
            with self.subTest(text=text):
                found = advice.day_in(text, TODAY)[0]
                self.assertEqual(found, datetime.date(2027, 2, 3) if '3rd' in text else day and datetime.date(2027, 1, day))

    def test_what_asks_for_advice_and_what_does_not(self):
        def names(text):
            return [step.name for step in core.plan(text, NOW) or ()]
        for text, wanted in (
                ('What should I do first?', ['first']), ('hey lya, what should i work on now', ['first']), ('volume down and tell me what to do next', ['volume', 'first']),
                ('brief me', ['brief']), ('good morning lya, give me my morning summary', ['brief']), ('summarise my day', ['brief']),
                ('make me a study plan for my maths exam', ['plan']), ('plan my robot project, buy motors and print the arm', ['plan']),
                ('how far am i with my thesis', ['progress']), ('how many days are left until my exam', ['progress']),
                ('remind me at 6 to eat and prepare for my exam', ['reminder']),
                ('what should i do', []), ('what should i cook today', []), ('what should i wear to my interview', []), ('make a plan for my wedding', []),
                ('make a plan', ['plan']), ('plan my day', []), ('plan my day for 90 minutes', []), ('brief me on project atlas', []), ('plan a session for project atlas for 60 minutes', []),
                ('how do i make a plan for my exam in excel', []), ('make a plan for my exam that is not boring', []), ('summarise the news', []),
                ('give me a summary of the book', []), ('how far is my school', []), ('how many days are in february', []), ('good morning', [])):
            with self.subTest(text=text):
                self.assertEqual(names(text), wanted)

    def test_talk_about_exams_and_projects_is_left_to_the_chat_model(self):
        for text in (LISTS / 'not-advice.txt').read_text(encoding='utf-8').splitlines():
            with self.subTest(text=text):
                steps = core.plan(text, NOW) or core.plan((core.asked(text) or ('', ''))[1], NOW) or ()
                self.assertEqual([step.name for step in steps], [])

    def test_no_words_can_save_a_plan_without_the_question(self):
        self.assertEqual(core.ABILITIES['plan save'].examples, ())
        for text in ('plan save', 'save the plan', 'add the plan to my tasks'):
            self.assertNotIn('plan save', [step.name for step in core.plan(text, NOW) or ()])


class ConversationTests(AdviceWorld):
    def setUp(self):
        super().setUp()
        self.prepare()
        self.before = self.state()

    def talk(self, *lines):
        for line in lines:
            self.chats.clear()
            answer = self.say(line).text
        return answer

    def test_a_note_that_says_what_the_exam_covers_is_used(self):
        self.talk('remember that my exam covers chapters 1 to 4', 'yes')
        answer = self.talk('make a plan for my exam')
        self.assertIn('chapter 3 and chapter 4', answer)
        self.assertIn('Your note says: my exam covers chapters 1 to 4', answer)

    def test_yes_to_the_offer_leads_to_a_plan(self):
        self.assertTrue(self.talk('what should i do first').endswith('Should I make a plan for your exam?'))
        self.assertIn('What does it cover?', self.talk('yes'))
        self.assertIn('Should I add these 3 to your tasks?', self.talk('motion, heat, light and sound'))
        self.assertEqual(self.changes(self.before), [])
        self.talk('yes')
        self.assertEqual(self.open_tasks()[3:], ['study motion and heat for the exam by 5 January', 'study light and sound for the exam by 6 January',
                                                 'revise everything for the exam by 7 January'])
        self.assertIn('Yes, I looked again: 3 of 3', self.talk('did it work'))
        self.assertIn('planned the exam in 3 tasks', self.talk('what did you do today'))
        self.assertIn('study motion and heat for the exam by 5 January, because it is due today', self.talk('what should i do first'))

    def test_a_new_plan_moves_only_what_is_still_open(self):
        self.talk('make a plan for my maths exam on 20 january', 'units 1 to 4', 'yes', 'mark the unit 1 task as done')
        done = self.state()[1]
        self.now += 7 * 86400
        self.lya = self.owner_brain()
        self.assertIn('Should I write these', self.talk('make a new plan for my maths exam'))
        self.talk('yes')
        texts = self.open_tasks()
        self.assertEqual(sum('unit' in text for text in texts), 3)
        self.assertIn('take the maths exam on 20 January', texts)
        self.assertEqual({row['text'] for row in self.state()[1].values() if row['done']}, {row['text'] for row in done.values() if row['done']})
        self.talk('undo that')
        self.assertEqual({number: row['text'] for number, row in self.state()[1].items()}, {number: row['text'] for number, row in done.items()})

    def test_undo_leaves_finished_work_alone(self):
        self.talk('make a plan for my exam', 'chapters 1 to 3', 'yes')
        self.say('task done ' + str(max(self.state()[1])))
        entry = self.lya.core.done[0]
        self.lya.core.done = [entry]
        self.assertIn('except 1 that is done or changed', self.talk('undo that'))
        self.assertEqual(sum(row['done'] for row in self.state()[1].values()), 1)
        self.assertEqual(len(self.open_tasks()), 3)

    def test_two_exams_are_never_mixed(self):
        self.talk('make a plan for my maths exam on 20 january', 'units 1 to 4', 'yes')
        answer = self.talk('what should i do first')
        self.assertTrue(answer.startswith('First: prepare for your exam, because it is on Friday, 8 January'), answer)
        self.assertEqual(self.talk('how is my exam going'), 'Your exam on Friday, 8 January: 3 days left; Your maths exam on Wednesday, 20 January: 15 days left.')
        self.assertIn('None of the 6 tasks', self.talk('how is my maths exam going'))

    def test_the_question_is_dropped_by_other_talk(self):
        self.talk('make a plan for my exam')
        for line in ('what time is it', 'i am really tired today', 'show my tasks'):
            self.talk(line)
            self.talk('make a plan for my exam', line, 'yes')
            self.assertEqual(self.changes(self.before), [], line)
        self.talk('make a plan for my exam')
        self.now += core.WAIT + 1
        self.talk('chapters 1 to 3')
        self.assertTrue(self.chats)

    def test_secrets_never_become_a_plan(self):
        answer = self.talk('make a plan for my exam', 'my password is hunter2 and my pin is 4821')
        self.assertIn('password', answer)
        self.assertEqual((self.chats, self.changes(self.before)), ([], []))

    def test_a_problem_in_the_talk_goes_to_the_chat_model(self):
        for trouble in ('my laptop is not starting', 'how do i fix a flat tyre', 'the soldering iron is stuck'):
            with self.subTest(trouble=trouble):
                self.talk(trouble, 'what should i do first')
                self.assertTrue(self.chats)
                self.talk(trouble, 'what should i do first today')
                self.assertEqual(self.chats, [])
        self.talk('i had a nice lunch', 'what should i do first')
        self.assertEqual(self.chats, [])

    def test_why_and_after_that_follow_only_the_advice(self):
        self.assertIn('Your note says: My exam is on Friday', self.talk('what should i do first', 'why'))
        self.assertIn('finish the lab report by Monday', self.talk('and after that'))
        self.assertEqual(self.talk('what next'), 'After that: buy solder wire.')
        self.assertEqual(self.talk('something else', 'what next'), 'That was everything I know of.')
        self.talk('tell me a joke', 'why')
        self.assertTrue(self.chats)

    def test_the_advised_task_is_what_it_means(self):
        self.talk('which task should i do first', 'remind me about it at 7 pm', 'mark it as done')
        found = self.changes(self.before)
        self.assertEqual(found, ['+reminder finish the lab report by Monday @ 5 19:00', 'done finish the lab report by Monday'])

    def test_a_busy_day_and_the_day_before_stay_free(self):
        self.talk('remember that my cousin wedding is on 11 january', 'yes')
        answer = self.talk('plan my chemistry project for 13 january', 'buy the chemicals, do the experiment and draw the graphs')
        self.assertIn('Wednesday, 13 January stays free for problems', answer)
        self.assertIn('Monday, 11 January free, because of this: my cousin wedding is on 11 january', answer)
        self.assertNotIn('by Monday, 11 January', answer)

    def test_a_project_without_another_name(self):
        self.talk('remember that my project deadline is on 20 january', 'yes')
        self.assertIn('due on Wednesday, 20 January', self.talk('make a plan for my project'))
        self.talk('buy the motors and print the arm', 'yes')
        self.assertEqual(self.open_tasks()[3:], ['buy the motors for the project by 12 January', 'print the arm for the project by 19 January'])
        self.assertIn('None of the 2 tasks', self.talk('how is my project going'))

    def test_only_a_date_of_its_own_makes_a_task_late(self):
        self.now -= 3 * 86400
        for text in ('paint the fence', 'call the shop by 4 January after you paint the fence'):
            tasks.add(self.owner, text, now=self.now, db_path=self.db)
        self.now += 3 * 86400
        answer = self.talk('give me my daily summary')
        self.assertIn('Start with: paint the fence, because "call the shop by 4 January after you paint the fence" has to wait for it, and it was due yesterday.', answer)
        self.assertIn('Also late: call the shop by 4 January after you paint the fence.', answer)
        tasks.add(self.owner, 'wash the car by 4 January', now=self.now - 86400 * 4, db_path=self.db)
        self.assertIn('Start with: wash the car by 4 January, because it was due yesterday. Also late: call the shop', self.talk('give me my daily summary'))

    def test_time_that_fits(self):
        self.talk('add [20m] clean the desk to my tasks', 'yes')
        self.assertTrue(self.talk('i have half an hour, what should i do').startswith('First: clean the desk, because it fits: you wrote that it takes 20 minutes.'))
        self.assertIn('None of your tasks says that it fits', self.talk('i have 10 minutes, what should i do'))

    def test_a_visitor_still_gets_the_chat_model(self):
        self.lya.bind_session(Session(id='guest'))
        for line in ('what should i do first', 'make a plan for my exam', 'how far am i with my project'):
            self.chats.clear()
            self.say(line)
            self.assertTrue(self.chats, line)

    def test_a_full_list_and_a_broken_save_change_nothing(self):
        self.talk('make a plan for my exam', 'chapters 1 to 3')
        with patch.object(tasks.vault, 'encrypt_text', side_effect=[OSError('disk')]):
            self.assertIn('could not finish', self.talk('yes'))
        self.assertEqual(self.changes(self.before), [])
        for number in range(96):
            tasks.add(self.owner, f'filler {number}', now=self.now, db_path=self.db)
        self.assertIn('almost full', self.talk('make a plan for my exam', 'chapters 1 to 3'))


class TaskChangeTests(AdviceWorld):
    def test_all_or_nothing(self):
        self.prepare()
        rows = tasks.list_tasks(self.owner, db_path=self.db)
        first, second = rows[0], rows[1]
        for wrong in (dict(new=['good', '']), dict(new=['good'], renamed=[(first['id'], 'other words', 'new')]), dict(new=['good'], removed=[(999, 'x')]),
                      dict(renamed=[(first['id'], first['text'], 'x' * 301)], removed=[(second['id'], second['text'])])):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                tasks.change(self.owner, now=self.now, db_path=self.db, **wrong)
            self.assertEqual(tasks.list_tasks(self.owner, db_path=self.db), rows)
        with self.assertRaises(PermissionError):
            tasks.change('somebody', new=['x'], db_path=self.db)
        added = tasks.change(self.owner, new=['a', 'b'], renamed=[(first['id'], first['text'], 'new words')], removed=[(second['id'], second['text'])],
                             now=self.now, db_path=self.db)
        now = {row['id']: row['text'] for row in tasks.list_tasks(self.owner, db_path=self.db)}
        self.assertEqual((now[added[0]], now[added[1]], now[first['id']], second['id'] in now), ('a', 'b', 'new words', False))


class PhoneAdviceTests(PhoneWorld):
    def test_status_and_advice_are_read_only_on_both_clients(self):
        number = tasks.add(self.owner, 'finish the lab report', db_path=self.db, now=self.now)
        before = self.state()
        for ask in (lambda text: self.say(text).text, self.ask):
            for question in ('Can you check if the lab report is done?',
                             'Check whether the lab report is finished',
                             'Did I finish the lab report?', f'Is task #{number} still open?',
                             'Have I checked off the lab report?',
                             'Did I mark the lab report as done?',
                             'Tell me whether I ticked the lab report off'):
                with self.subTest(question=question):
                    self.assertIn('still open', ask(question))
            self.assertIn('lab report', ask('Which one of my saved tasks should I do right now?'))
            self.assertIn('1 open task', ask("Give me a quick update on today's schedule"))
            self.assertEqual(self.changes(before), [])
        self.sign_in(verified=False)
        self.assertIn(VERIFY, self.ask('Is the lab report done?'))
        self.sign_in()
        self.assertIn('Done:', self.ask('Check off the lab report'))
        self.assertIn('marked done', self.say('Is the lab report done?').text)
        self.assertIn('marked done', self.ask(f'Is task #{number} done?'))
        self.assertEqual(self.chats, [])

    def test_status_asks_for_ambiguous_or_missing_tasks(self):
        for name in ('physics report', 'chemistry report'):
            tasks.add(self.owner, name, db_path=self.db, now=self.now)
        before = self.state()
        self.assertIn('still open', self.ask('Is the physics report done?'))
        self.assertIn('Which task', self.ask('Check if the report is done'))
        self.assertIn('Which task', self.ask('Mark it done'))
        self.assertIn('could not match', self.say('Is the art assignment finished?').text)
        self.assertEqual(self.changes(before), [])
        self.assertEqual(self.chats, [])

    def test_advice_and_a_plan_on_the_phone(self):
        self.prepare()
        self.sign_in()
        before = self.state()
        self.assertIn('prepare for your exam', self.ask('what should i do first'))
        self.assertIn('What does it cover?', self.ask('yes'))
        self.assertIn('Should I add these 3', self.ask('chapters 1 to 3'))
        self.assertEqual(self.changes(before), [])
        self.assertIn('Added 3 tasks', self.ask('yes'))
        self.assertIn('I took back the plan', self.ask('undo that'))
        self.assertEqual(self.changes(before), [])
        self.assertIn('Good morning', self.ask('give me my morning summary'))
        self.assertEqual(self.chats, [])

    def test_nothing_private_without_verify_owner(self):
        self.prepare()
        self.sign_in(verified=False)
        for text in ('what should i do first', 'make a plan for my exam', 'give me my morning summary', 'how far am i with my exam'):
            with self.subTest(text=text):
                self.assertIn(VERIFY, self.ask(text))
        self.assertEqual(self.chats, [])


if __name__ == '__main__':
    unittest.main()
