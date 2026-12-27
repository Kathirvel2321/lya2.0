"""The one list of things LYA can do by herself for the owner.

Each ability says which words ask for it, which permission it needs, how to do it,
how to look at the real result and how to take it back. Anything that is not in
ABILITIES cannot be planned, by the rules here or by a chat model.
"""
from dataclasses import dataclass, field
import datetime
import re
from typing import Callable

from brain import about_me, filing, librarian, notes, retention, spoken_memory, tasks
from brain.capabilities import matches, volume_action
from skills import apps, reminders, when

SAID = 6  # Items read aloud from one list.


@dataclass
class Step:
    name: str              # The ability.
    words: str             # The part of the sentence that asked for it.
    args: dict = field(default_factory=dict)


@dataclass
class Outcome:
    text: str              # What LYA says.
    state: str = 'done'    # 'done', 'unsure', 'asked', 'failed', or 'other' when another part of LYA should answer.
    did: str = ''          # For the diary, such as 'closed the task "buy glue"'. Empty when nothing changed.
    undo: dict | None = None
    words: str = ''        # The same order without "it", so that it can be repeated later.


@dataclass
class Seen:
    """What "it" and "the second one" mean. Forgotten after a few minutes."""
    at: float = 0
    item: str = ''
    task: int = 0
    listed: list = field(default_factory=list)
    reason: str = ''


@dataclass
class Turn:
    brain: object
    person: str
    now: float
    check: Callable
    seen: Seen
    last: Step | None = None  # The last step of this request. Only that one may end with a question.

    @property
    def store(self):
        return {'db_path': self.brain.db_path}

    @property
    def today(self):
        return datetime.date.fromtimestamp(self.now)

    def notice(self, item, task=0):
        self.seen.at, self.seen.item, self.seen.task = self.now, item, task


@dataclass(frozen=True)
class Ability:
    name: str
    examples: tuple      # Orders in words the rules read. A chat model sees only these.
    actions: tuple       # The permissions, as named in security/policy.py. "chat" and "time" are open to everyone.
    changes: bool        # False when it only looks.
    find: Callable       # (words, now, steps before it) -> arguments, or None.
    run: Callable        # (turn, step) -> Outcome
    undo: Callable = None   # (turn, undo) -> what was taken back. ValueError explains why it cannot be.
    prove: Callable = None  # (turn, undo) -> (True, False or None, what was seen)


# ---------------------------------------------------------- words

JOB = r"(?:(?:to-?do |to do )?tasks?(?: list)?|to-?dos?(?: list)?|to do(?: list)?|work list)"
OPEN = r"(?:(?:open|pending|remaining|current|unfinished|saved) )?"
DAY = r"(?P<day>today|tonight|this (?:morning|afternoon|evening)|tomorrow|(?:on |this )?" + when.WEEKDAY + ")"
NOW = r"(?: (?:for )?(?:today|now|right now))?"
TOP = r"(?:most|top) (?:urgent|important|pressing|priority)"
SHOW = r"(?:show|list|read(?: out)?|tell|check|see|give|look at|go through|say|open|get)(?: me)?(?: again)?"
IT = r"(?:it|this|that|them|those|this one|that one|the task|that task|this task)"
ORDINAL = r"(?:the )?(?P<nth>first|second|third|fourth|fifth|last|\d{1,3}(?:st|nd|rd|th))(?: (?:one|task))?"

TASKS = [re.compile(pattern, re.I) for pattern in (
    rf"(?P<verb>{SHOW}|what(?:'s| is| are)?|which)(?: all)?(?: of)?(?: my| the| our)? {OPEN}{JOB}"
    r"(?: (?:do i (?:still )?have|have i got|i (?:still )?have|are there|are|is|on it|on (?:my|the) list|left|open|pending|remaining|to do|now|still))*",
    r"what (?:do i|i) (?:still )?(?:have|need)(?: left)? to do", r"what(?:'s| is| else is)(?: still)? (?:left|pending|remaining)(?: to do)?",
    r"what(?:'s| is) on my (?:to-?do |to do |task )list", rf"(?P<count>how many) {OPEN}{JOB}(?: (?:do i (?:still )?have|are there|are|left|open|pending))*",
    rf"(?:do i (?:still )?have|have i got|are there|is there)(?: any| a)? {OPEN}{JOB}(?: (?:left|open|pending|to do))?",
    rf"(?:my )?{OPEN}tasks(?: please)?")]
# A new order inside free text, such as "search for shoes, and add that to my tasks". The text ends before it.
ORDER = (r"(?:open|launch|start|run|close|add|put|set|create|make|cancel|delete|remove|move|change|show|tell|list|read|check|pick|choose|finish|complete|"
         r"mark|tick|remind|search|google|look up|turn|mute|play|send|increase|decrease|lower|raise)\b")
AND_ORDER = re.compile(rf"(?:[,;.]\s*|\s)(?:(?:and|then|also|plus)\s+)+{ORDER}|[,;.]\s+{ORDER}", re.I)
THEN_ORDER = re.compile(rf"[,;.]\s+(?:(?:and|then|also|plus)\s+)*{ORDER}", re.I)
LISTED = re.compile(rf"{SHOW} (?:the|my) (?:new |updated |full )?list|{SHOW} (?:it|them)|what(?:'s| is) (?:on it|in it|left)(?: now)?", re.I)
AGENDA = [re.compile(pattern, re.I) for pattern in (
    rf"what(?:'s| is| all is| else is) (?:still )?(?:on(?: (?:my (?:plate|schedule|agenda|calendar|list)|for))?|left|pending|planned|scheduled|due|coming up|happening)"
    rf"(?: for me)?(?: to do)?(?: for| on)? {DAY}",
    rf"what (?:do i|i) (?:still )?have(?: to do| left| planned| scheduled| on| going on)*(?: for| on)? {DAY}",
    rf"what(?: {OPEN}{JOB})(?: (?:do i (?:still )?have|have i got|are|is|left|due|planned|scheduled))*(?: for| on)? {DAY}",
    rf"(?:do i have|have i got|is there|are there)(?: any| a)? (?:anything|something|work|plans?|{JOB})(?: to do| planned| on| left| due| scheduled)*(?: for| on)? {DAY}",
    rf"(?:anything|any {JOB}) (?:to do |planned |left |due |on )*(?:for |on )?{DAY}",
    rf"(?:{SHOW} |what are )(?:all )?(?:of )?(?:my |the )?{OPEN}{JOB}(?: (?:that )?(?:i have|are due|due|are planned|planned|left))*(?: for| on)? {DAY}",
    rf"(?:{SHOW} |what(?:'s| is) )?my (?:day|schedule|agenda|calendar)(?: (?:look )?like)?(?: for)?(?: {DAY})?",
    rf"(?:{SHOW} |what(?:'s| is| are) )?(?P<day>today|tomorrow)'s (?:schedule|plans?|agenda|{JOB}|reminders)",
    rf"what does my day look like(?: {DAY})?", rf"how(?:'s| is| does) my day(?: look(?:ing)?)?(?: {DAY})?")]
# These mean today only beside another order. Alone, "what's happening" is small talk and "what's planned" asks for a saved plan.
DAYLESS = re.compile(rf"(?:{SHOW} )?(?:what(?:'s| is| i have)|everything(?: i have)?|anything) (?:planned|scheduled|due|happening|coming up|next|on my (?:calendar|schedule|agenda|plate))"
                     r"(?: for me)?", re.I)
ALARMING = re.compile(rf"(?:(?:is there|are there|do i have|have i got) )?any ?(?:thing|{JOB}) (?:really |very )?(?:urgent|important|due)(?: left| pending| to do| for me)*"
                      rf"(?: (?:right )?now| {DAY})?", re.I)
URGENT = [re.compile(pattern, re.I) for pattern in (
    rf"(?:what|which)(?: one| about)?(?: of (?:my {OPEN}{JOB}|them|these|those))?(?: is| are|'s)?(?: my| the)? {TOP}(?: (?:one|{JOB}|thing|job))?(?: of (?:them|all))?(?: (?:for me |(?:that )?i (?:need|have) )?to do)?{NOW}",
    rf"what(?:'s| is) (?:the )?(?:most |really )?urgent{NOW}",
    rf"(?:what|which)(?: of (?:my|the))? {JOB} (?:is|are)(?: the)?(?: most| really)? (?:urgent|important){NOW}",
    rf"which(?: of (?:my|the))? {JOB} (?:is|should be)(?: the)? {TOP}",
    rf"(?:pick|choose|find|select|take|{SHOW}|identify)(?: out)? (?:me )?(?:the|my) (?:one |single )?{TOP}(?: (?:one|{JOB}|thing|job))?(?: (?:from|of|in|out of) (?:them|it|all|these|(?:my|the|today's) (?:{OPEN}{JOB}|list)))?(?: (?:for me |(?:that )?i (?:need|have) )?to do)?{NOW}")]
THE_URGENT = re.compile(rf"(?:the|my) {TOP}(?: (?:one|{JOB}|thing|job))?", re.I)
ADD = [re.compile(pattern, re.I) for pattern in (
    r"(?:add|put|write|note|include|save)(?: down)? (?P<text>.+?) (?:to|on|in|into|onto|as) (?:(?:(?:my|the|our|(?P<day>today|tomorrow|" + when.WEEKDAY + r")(?:'s)?) )?(?:to-?do list|to do list|task list|tasks(?: list)?|to-?dos|to do|(?P<list>list))|(?:a|another|my) (?:new )?task)",
    r"(?:add|create|make|save)(?: me)? (?:a |another |one more )?(?:new )?task(?: (?:to|called|named|saying)|[:,]| -) (?P<text>.+)",
    r"add (?:a |another |new )*to[- ]?do(?: item)?:? (?!list\b)(?P<text>.+)",
    r"add (?:a |another |one more )?(?:new )?task (?!list\b|manager\b|app\b|bar\b|to\b|in\b|for\b)(?P<text>.+)")]
DONE = [re.compile(pattern, re.I) for pattern in (
    r"(?:mark|set|tick|check|cross|put)(?: off)? (?P<text>.+?)(?: (?:as )?(?:done|completed?|finished|closed)| off(?: (?:from |of )?(?:my|the) (?:to-?do |to do |task )?(?:list|tasks))?)",
    r"(?:tick|check|cross|strike) off (?P<text>.+?)(?: (?:from|on|of) (?:my|the) (?:to-?do |to do |task )?(?:list|tasks))?",
    r"(?:complete|finish|close) (?P<text>(?:the |my |our )?.+? task)",
    r"i(?:'ve| have| am| 'm|'m)?(?: just| already| now)? (?:finished|done|completed)(?: with)? (?P<text>(?:the |my |our )?.+? tasks?)")]
FINISHED = re.compile(r"i(?:'ve| have| am|'m)?(?: just| already| now| finally)? (?:finished|done|completed|did) (?:with )?(?P<text>.+)", re.I)
APP = r"(?:the |my |a )?(?:(?P<app>calculator|calc|notepad|(?:google )?chrome|(?:web )?browser|(?:windows )?file explorer|explorer|youtube)(?: (?:app|window|browser))?)"
START = re.compile(rf"(?:open|launch|start|run|go to(?= youtube)|play(?= youtube))(?: up)? {APP}", re.I)
WEB = r"(?:google|chrome|the web|the internet|the browser|online|youtube)"
SEARCH = re.compile(rf"(?:search(?: up)?|look up|look for|find(?: me)?|google|check)(?: (?:on |in )?(?P<where>{WEB}))?(?: for| about)? (?P<query>.+?)(?: (?:on|in) (?:(?P<where2>{WEB})|it|there))?", re.I)
TIME = re.compile(r"(?:what(?:'s| is) the |(?:tell|show|give) me the )(?:current )?(?:time|date)|what day is (?:it|today)|what(?:'s| is) today's date", re.I)


def quoted(text):
    return f'"{text}"'


def joined(items, count=SAID):
    return '; '.join(items[:count]) + (f'; and {len(items) - count} more' if len(items) > count else '')


def stems(text):
    """The words that carry meaning, so "the lab report task" finds "finish the lab report"."""
    return {about_me.stem(word) for word in about_me.words(text)
            if word not in about_me.PLAIN and word not in ('task', 'tasks', 'job', 'one', 'by', 'our', 'finish', 'finished', 'done', 'doing')}


# ---------------------------------------------------------- dates and urgency

def due_day(text, said_on):
    """The first date in a sentence, read on the day it was said."""
    text = retention.clean(text)
    if retention.ALWAYS.search(text):
        return None  # A birthday or "every Monday" is not a deadline.
    found = [day for day in retention.dates(text, said_on)[0] if (day - said_on).days < 300]
    return min(found, default=None)


CALENDAR = re.compile('|'.join(re.sub(r'\?P<\w+>', '?:', pattern.pattern) for name, pattern in retention.DATES if name in ('iso', 'slash', 'named')), re.I)


def saved_dates(turn):
    """Coming dates in the owner's own notes, soonest first: (day, sentence)."""
    if not turn.brain._files_itself():
        return []  # Notes need their own permission, which only a phone-verified owner has given.
    from brain import obsidian
    found = []
    for row in notes.everyday(turn.person, now=turn.now, projects=True, **turn.store):
        exact = re.search(r'\(([^)]*\d[^)]*)\)', row['value'])
        day = due_day(exact[1], turn.today) if exact else None
        if not day and CALENDAR.search(row['value']):  # "14 January" is the same day whenever it was said.
            day = due_day(row['value'], turn.today)
        if not day and row['expires_at'] and retention.kind(row['value'], turn.today)[0] == 'event':
            day = datetime.date.fromtimestamp(row['expires_at'] - 1) - datetime.timedelta(days=retention.AFTER_EVENT)
            named = re.search(retention.WEEKDAY, row['value'], re.I)  # A longer or shorter limit moves the end.
            day = day if named and retention.DAYS[named[0].casefold()] == day.weekday() else None
        if day:
            found.append((day, about_me.text_of(row['key'], row['value'])))
    if obsidian.available():
        for source, lines, _ in obsidian.read_notes(obsidian._vault_root(), turn.check, turn.brain.librarian.files):
            rows, deadline = [librarian.ROW.fullmatch(line) for line in lines], None
            for row in filter(None, rows):
                said_on, kind, text = datetime.date.fromisoformat(row[1]), row[2].strip().capitalize(), row[3]
                if kind == 'Deadline':
                    deadline = due_day(text, said_on), text  # Only the newest deadline of a project is true.
                elif kind in ('Note', 'Plan') and retention.kind(text, said_on)[0] == 'event':
                    found.append((due_day(text, said_on), text))
            if deadline:
                found.append(deadline)
    seen, coming = set(), []
    for day, text in sorted((day, text.strip(' .!')) for day, text in found if day and day >= turn.today):
        text = re.sub(r' \([^)]*\d[^)]*\)', '', text)  # The date is said with it, so once is enough.
        if text.casefold() not in seen:
            seen.add(text.casefold())
            coming.append((day, text))
    return coming


def ranked(turn):
    """Open tasks, most urgent first: (day or None, task, why)."""
    known, dates = reminders.rows(turn.person, **turn.store), saved_dates(turn)
    found = []
    for task in tasks.list_tasks(turn.person, **turn.store):
        said_on = datetime.date.fromtimestamp(task['created'])
        about = stems(task['text'])
        options = [(due_day(task['text'], said_on), 'it is due')]
        options += [(datetime.date.fromtimestamp(row['due']), 'you have a reminder for it') for row in known
                    if about and about <= stems(row['text'])]
        options += [(day, 'your notes give it a date:') for day, text in dates if len(about & stems(text)) >= 2]
        day, why = min(((day, why) for day, why in options if day), default=(None, ''))
        if re.search(r'\b(?:urgent|asap|immediately)\b', task['text'], re.I) and (day is None or day > turn.today):
            day, why = turn.today, 'you called it urgent'
        elif day:
            why = f'{why} {named_day(day, turn.today)}' if day >= turn.today else f'it was due {named_day(day, turn.today)}'
        found.append((day, task, why))
    return sorted(found, key=lambda row: (row[0] or datetime.date.max, row[1]['created'], row[1]['id']))


def named_day(day, today):
    def noon(value):
        return datetime.datetime.combine(value, datetime.time(12)).timestamp()
    return when.say_day(noon(day), noon(today))


# ---------------------------------------------------------- looking

def find_tasks(words, now, before):
    for pattern in TASKS:
        if match := pattern.fullmatch(words):
            part = match.groupdict()
            quiet = re.match(r'(?:check|look at|go through|see|get|open)\b', part.get('verb') or '', re.I)
            return {'count': bool(part.get('count')), 'quiet': bool(quiet)}
    if before and before[-1].name in ('tasks', 'task add', 'task done') and LISTED.fullmatch(words):
        return {}
    return None


def run_tasks(turn, step):
    rows = tasks.list_tasks(turn.person, **turn.store)
    turn.seen.listed, turn.seen.at = [row['id'] for row in rows], turn.now
    if not rows:
        return Outcome('You have no open tasks.')
    texts = [row['text'] for row in rows]
    if len(texts) == 1:
        turn.notice(texts[0], rows[0]['id'])
    return Outcome(f"You have {len(texts)} open task{'s' * (len(texts) > 1)}: {joined(texts)}.")


def find_agenda(words, now, before):
    if DAYLESS.fullmatch(words):
        return {'day': 'today', 'beside': True}
    for pattern in AGENDA:
        if match := pattern.fullmatch(words):
            return {'day': re.sub(r'^(?:on|this) (?=\w+day)', '', (match.groupdict().get('day') or 'today').casefold())}
    return None


def on_day(turn, day):
    return [row for row in reminders.rows(turn.person, **turn.store)
            if datetime.date.fromtimestamp(row['due']) == day or day == turn.today and row['due'] <= turn.now
            or row['repeat'] and when.happens(row['repeat'].partition('@')[0], day)]


def reminder_said(row, now):
    return f"{row['text']}, {'waiting for you now' if row['due'] <= now else 'at ' + when.say_clock(row['due'])}"


def run_agenda(turn, step):
    word = step.args['day']
    ahead = 0 if word in ('today', 'tonight') or word.startswith('this ') else 1 if word == 'tomorrow' else \
        (retention.DAYS[word] - turn.today.weekday()) % 7
    day = turn.today + datetime.timedelta(days=ahead)
    name = {0: 'today', 1: 'tomorrow'}.get(ahead, 'on ' + word.capitalize())
    calls, dates, jobs = on_day(turn, day), saved_dates(turn), ranked(turn)
    due = [(when_due, task, why) for when_due, task, why in jobs if when_due and (when_due <= day if not ahead else when_due == day)]
    due = [row for row in due if not any(stems(row[1]['text']) <= stems(call['text']) for call in calls)]
    noted = [text for noted_on, text in dates if noted_on == day]
    said = []
    if calls:
        said.append(f"{name.capitalize()} you have {len(calls)} reminder{'s' * (len(calls) > 1)}: "
                    + joined([reminder_said(row, turn.now) for row in calls]) + '.')
    if due:
        said.append(('Tasks due: ' if ahead else 'Tasks that cannot wait: ') + joined([f"{task['text']} ({why})" for _, task, why in due]) + '.')
    if noted:
        said.append(f"Your notes for {name.removeprefix('on ')}: {joined(noted)}.")
    if not said:
        said.append(f'Nothing is saved for {name.removeprefix("on ")}.' if ahead else 'Nothing has a time today.')
    if not ahead:
        rest = [task for _, task, _ in jobs if task['id'] not in {row[1]['id'] for row in due}]
        if rest:
            said.append(f"{'Other open tasks' if due else 'Open tasks'}: {joined([task['text'] for task in rest])}.")
            turn.seen.listed, turn.seen.at = [task['id'] for task in rest], turn.now
        soon = [f'{text} ({retention.say(coming, turn.today)})' for coming, text in dates if 0 < (coming - turn.today).days <= 7]
        if soon:
            said.append(f'Coming up: {joined(soon, 3)}.')
    return Outcome(' '.join(said))


def find_urgent(words, now, before):
    if match := ALARMING.fullmatch(words):
        return {'any': True} if (match['day'] or 'today').casefold() in ('today', 'tonight') or 'now' in words.casefold() else None
    return {} if any(pattern.fullmatch(words) for pattern in URGENT) else None


def chosen_task(turn):
    """The most urgent open task and the true reason, or None."""
    jobs = ranked(turn)
    if not jobs:
        return None
    day, task, why = jobs[0]
    if not why:
        why = ('it is your only open task' if len(jobs) == 1 else
               f'none of your {len(jobs)} tasks has a date and this one has waited longest')
    turn.notice(task['text'], task['id'])
    turn.seen.reason = why
    return task, why


def run_urgent(turn, step):
    if not step.args.get('any'):
        found = chosen_task(turn)
        return Outcome(f'Most urgent: {found[0]["text"]}, because {found[1]}.' if found else 'You have no open tasks.')
    soon = turn.today + datetime.timedelta(days=1)
    items = [reminder_said(row, turn.now) for row in on_day(turn, turn.today)]
    items += [f"{task['text']} ({why})" for day, task, why in ranked(turn) if day and day <= soon]
    items += [f'{text} ({named_day(day, turn.today)})' for day, text in saved_dates(turn) if day <= soon]
    if items:
        return Outcome(f'Yes: {joined(items)}.')
    later = [f'{text} ({retention.say(day, turn.today)})' for day, text in saved_dates(turn)]
    later += [f"{task['text']} ({why})" for day, task, why in ranked(turn) if day]
    return Outcome('No, nothing is due today or tomorrow.' + (f' Next: {later[0]}.' if later else ''))


def find_time(words, now, before):
    return {} if TIME.fullmatch(words) or matches('time', words.casefold()) else None


def run_time(turn, step):
    moment = datetime.datetime.fromtimestamp(turn.now)
    return Outcome(f"It is {when.say_clock(turn.now)} on {moment:%A}, {moment.day} {moment:%B}.")


# ---------------------------------------------------------- tasks

def find_add(words, now, before):
    for pattern in ADD:
        if (match := pattern.fullmatch(words)) and not THEN_ORDER.search(match['text']):
            if re.fullmatch(IT, match['text'], re.I) and not before:
                return None
            part = match.groupdict()
            return {'text': match['text'].strip(' :,-"'), 'open': words.endswith(match['text']), 'day': (part.get('day') or '').casefold(),
                    'beside': bool(part.get('list') and not part.get('day'))}
    return None


def task_title(text, day):
    if day in ('', 'today'):
        return text
    suffix = 'tomorrow' if day == 'tomorrow' else 'on ' + day.capitalize()
    return f'{text} {suffix}'


def run_add(turn, step):
    text = step.args['text']
    if re.fullmatch(IT, text, re.I):
        text = turn.seen.item
        if not text:
            return Outcome('What should I add to your tasks?', 'asked')
    if filing.SECRET.search(text) or spoken_memory.CREDENTIAL.search(text):
        return Outcome('I will not keep a password, PIN, key or card number in a task. Use Bitwarden for that.', 'failed')
    title = task_title(text, step.args['day'])
    if any(row['text'].casefold() in (text.casefold(), title.casefold())
           for row in tasks.list_tasks(turn.person, **turn.store)):
        turn.notice(text)
        return Outcome(f'{quoted(text)} is already in your tasks.')
    text = title
    guard = {'check': turn.check} if step.args.get('confirmed') else {}
    number = tasks.add(turn.person, text, now=turn.now, **turn.store, **guard)
    undo = {'task': number, 'added': True, 'text': text}
    turn.notice(text, number)
    if not prove_task(turn, undo)[0]:
        return Outcome(f'I tried to add {quoted(text)}, but I could not confirm it.', 'unsure', f'tried to add the task {quoted(text)}', undo)
    return Outcome(f'Added to your tasks: {text}.', did=f'added the task {quoted(text)}', undo=undo)


STATUS_END = r"(?:already |still |marked as )?(?:done|complete[d]?|finished|closed|open|pending)(?: yet)?"
STATUS_QUESTIONS = [re.compile(pattern, re.I) for pattern in (
    rf"(?:check|see|tell me|confirm|find out) (?:if|whether) (?P<text>.+?) (?:is|was|has been) {STATUS_END}",
    rf"(?:is|was) (?P<text>.+?) {STATUS_END}",
    rf"has (?P<text>.+?) been {STATUS_END}",
    r"(?:(?:check|see|tell me|confirm) (?:if|whether) i|did i|have i) (?:already )?(?:finish(?:ed)?|complete[d]?|check(?:ed)? off) (?P<text>.+?)(?: yet)?",
    r"(?:(?:check|see|tell me|confirm) (?:if|whether) i|did i|have i) (?:already )?(?:mark(?:ed)?|tick(?:ed)?) (?P<text>.+?) (?:as )?(?:done|complete|off)(?: yet)?",
    r"(?:check|show me|what's|what is) (?:the )?(?:task )?status (?:of|for|on) (?P<text>.+)")]


def find_task_color(words, now, before):
    match = re.fullmatch(
        r"(?:tell me )?(?:what|which)(?: is| was|'s)? (?:the )?colou?r (?:of |is |was )?"
        r"(?:(?:the|teh|my) )?([a-z]+)(?: (?:that )?i (?:mentioned|added|saved))?", words, re.I)
    if match:
        from brain.typed_requests import correct_word
        item = re.sub('[a-z]+', correct_word, match[1].lower())
        if (re.search(r'\bi (?:mentioned|added|saved)$|\bmy\b', words, re.I)
                or item in ('notebook', 'pencil', 'charger', 'laptop', 'keyboard', 'textbook')):
            return {'text': item}


def run_task_color(turn, step):
    item = step.args['text']
    rows = tasks.list_tasks(turn.person, **turn.store)
    found = [row for row in rows if re.search(rf'\b{re.escape(item)}\b', row['text'], re.I)]
    if len(found) != 1:
        turn.notice('')
        if not found:
            return Outcome(f'I couldn’t find {item} in your open tasks. Which task did you mean?', 'asked')
        return Outcome('Which task do you mean? ' + joined([row['text'] for row in found], 3), 'asked')
    task = found[0]
    turn.notice(task['text'], task['id'])
    color = re.search(rf'\b(red|blue|green|black|white|yellow|pink|purple|orange|brown|gr[ae]y|teal|navy) {re.escape(item)}\b',
                      task['text'], re.I)
    source = f"Your task says {quoted(task['text'])}."
    if color and not re.search(r'\b(?:not|no|or|and|instead|except)\b|[-/]', task['text'], re.I):
        return Outcome(f'{color[1].capitalize()}. {source}')
    return Outcome(source)


def find_status(words, now, before):
    if re.search(r'\b(?:open|closed)(?: yet)?$', words, re.I) and not re.search(r'\btask\b', words, re.I):
        return None
    if re.search(r'\bstatus\b', words, re.I) and not re.search(r'\btask\b', words, re.I):
        return None  # General project status belongs to saved notes.
    match = next((m for pattern in STATUS_QUESTIONS if (m := pattern.fullmatch(words))), None)
    if match and not THEN_ORDER.search(match['text']):
        return {'text': match['text']}


def named_tasks(rows, text):
    wanted = stems(text)
    exact = [row for row in rows if wanted and stems(row['text']) == wanted]
    return exact or [row for row in rows if wanted and wanted <= stems(row['text'])]


def run_status(turn, step):
    text = step.args['text']
    rows = tasks.list_tasks(turn.person, include_done=True, **turn.store)
    number = re.fullmatch(r'(?:the )?(?:task )?(?:number |#)?(\d{1,6})', text, re.I)
    if number:
        found = [row for row in rows if row['id'] == int(number[1])]
    elif re.fullmatch(IT, text, re.I):
        found = [row for row in rows if row['id'] == turn.seen.task and 0 <= turn.now - turn.seen.at < reminders.FOLLOW_UP]
    else:
        found = named_tasks(rows, text)
    if len(found) != 1:
        turn.notice('')  # A later "mark it done" must not close an earlier task.
    if not found:
        return Outcome('I could not match that to a saved task. Which task do you mean?', 'asked')
    if len(found) > 1:
        choices = joined([f"#{row['id']} {row['text']}" for row in found], 3)
        return Outcome(f'Which task do you mean? {choices}.', 'asked')
    task = found[0]
    turn.notice(task['text'], task['id'])
    state = 'marked done' if task['done'] else 'still open'
    return Outcome(f"{quoted(task['text'])} is {state}.")


def find_done(words, now, before):
    if re.match(r'check (?:if|whether)\b', words, re.I):
        return None
    match = next((found for pattern in DONE if (found := pattern.fullmatch(words))), None)
    if not match or THEN_ORDER.search(match['text']) or re.fullmatch(rf'(?:my |the |our )?(?:{OPEN}{JOB})', match['text'], re.I):
        return None
    return {'text': match['text'].strip(' "'), 'told': before[-1].args['text'] if before and before[-1].name == 'told' else ''}


def find_told(words, now, before):
    """ "I finished X" by itself is news, not an order. It only tells what a following "tick it off" means."""
    match = FINISHED.fullmatch(words)
    return {'text': match['text']} if match else None


def meant(turn, text, told=''):
    """The open tasks these words mean: a list, or ValueError with a short question."""
    rows = tasks.list_tasks(turn.person, **turn.store)
    fresh = 0 <= turn.now - turn.seen.at < reminders.FOLLOW_UP
    if re.fullmatch(rf'{IT}|one', text, re.I):
        if not told:
            found = [row for row in rows if fresh and row['id'] == turn.seen.task]
            if not found:
                raise ValueError('Which task do you mean?')
            return found
        text = told
    if re.fullmatch(r'(?:all|every(?:thing)?)(?: of)?(?: (?:my|the|them|open|tasks?))*', text, re.I):
        return rows
    if THE_URGENT.fullmatch(text):
        found = chosen_task(turn)
        return [found[0]] if found else []
    if match := re.fullmatch(ORDINAL, text, re.I):
        listed = turn.seen.listed if fresh and turn.seen.listed else [row['id'] for row in rows]
        word = match['nth'].casefold()
        at = -1 if word == 'last' else ('first', 'second', 'third', 'fourth', 'fifth').index(word) if word.isalpha() else int(re.match(r'\d+', word)[0]) - 1
        return [row for row in rows if -1 <= at < len(listed) and row['id'] == listed[at]]
    if match := re.fullmatch(r'(?:the )?(?:task )?(?:number |#)?(\d{1,6})', text, re.I):
        return [row for row in rows if row['id'] == int(match[1])]
    found = named_tasks(rows, text)
    if not found and re.search(r' and |, ', text):
        parts = [meant(turn, part) for part in re.split(r',? and |, ', text) if part.strip()]
        return [row for part in parts for row in part] if all(parts) else []
    if len(found) > 1:
        raise ValueError(f"Which one? {joined([row['text'] for row in found])}.")
    return found


def run_done(turn, step):
    try:
        found = meant(turn, step.args['text'], step.args.get('told', ''))
    except ValueError as question:
        return Outcome(str(question) + ' Nothing was marked.' * str(question).startswith('Which one'), 'asked')
    if not found:
        name = re.sub(r'^(?:the|my|our) | tasks?$', '', step.args.get('told') or step.args['text'], flags=re.I)
        return Outcome(f'I have no open task like {quoted(name)}, so I marked nothing.', 'failed')
    done = [row for row in found if tasks.complete(turn.person, row['id'], now=turn.now, **turn.store)]
    texts = joined([row['text'] for row in done])
    undo = {'task': [row['id'] for row in done], 'added': False, 'text': texts}
    turn.notice('')
    if not done or not prove_task(turn, undo)[0]:
        return Outcome(f'I tried to mark {texts or "it"} as done, but I could not confirm it.', 'unsure', f'tried to close {quoted(texts)}', undo)
    return Outcome(f'Done: {texts}.', did=f"marked as done: {quoted(texts)}", undo=undo, words=f"mark {' and '.join(row['text'] for row in done)} as done")


def undo_task(turn, undo):
    if undo['added']:
        if not tasks.remove(turn.person, undo['task'], **turn.store):
            raise ValueError(f"The task {quoted(undo['text'])} is no longer open, so I left it.")
        return f"I removed the task {quoted(undo['text'])}"
    if not [number for number in undo['task'] if tasks.reopen(turn.person, number, now=turn.now, **turn.store)]:
        raise ValueError(f"The task {quoted(undo['text'])} was already open.")
    return f"open again: {undo['text']}"


def prove_task(turn, undo):
    rows = {row['id']: row['done'] for row in tasks.list_tasks(turn.person, include_done=True, **turn.store)}
    if undo['added']:
        return undo['task'] in rows, f"{quoted(undo['text'])} is {'' if undo['task'] in rows else 'not '}in your tasks"
    good = all(rows.get(number) for number in undo['task'])
    return good, f"{quoted(undo['text'])} is {'marked as done' if good else 'still open'}"


# ---------------------------------------------------------- reminders

TO_REMINDERS = re.compile(rf"(?:add|put) (?P<text>.+?) (?:to|in|on|into) (?:my |the )?(?:(?P<day>today|tomorrow|{when.WEEKDAY})(?:'s)? )?reminders?(?: list)?(?P<rest> .+)?", re.I)
BY_COMMA = re.compile(r"[,;.]\s*(?:(?:and|then|also)\s+)*$", re.I)


CLOCK = r"(?:(?:today|tomorrow|tonight) )?(?:at )?(?:\d{1,2}(?:[:.]\d\d)? ?(?:[ap]\.?m\b\.?|o'?clock)|noon|midnight)(?: (?:today|tomorrow|tonight|on " + when.WEEKDAY + "))?"
SET_FOR = re.compile(rf"(?:set|create|add|make|put)(?: me)?(?: a| an| the)?(?: new)? (?:reminder|alarm) (?:to|for|about|that says) (?P<text>.+?) for (?P<when>{CLOCK})", re.I)
MOVE_TO = re.compile(rf"(?P<verb>move|change|shift|push|reschedule)(?: the| my)? reminder (?:to|for|about) (?P<text>.+?) to (?P<when>.+)", re.I)


def find_reminder(words, now, before):
    if match := SET_FOR.fullmatch(words):
        words = f"remind me {match['when'] if match['when'][0].isalpha() else 'at ' + match['when']} to {match['text']}"
    elif (match := MOVE_TO.fullmatch(words)) and not AND_ORDER.search(match['when']):
        words = f"move my {match['text']} reminder to {match['when']}"
    if (match := TO_REMINDERS.fullmatch(words)) and not THEN_ORDER.search(match['text']):
        words = f"remind me {match['day'] or ''}{match['rest'] or ''} to {match['text']}".replace('  ', ' ')
    request = reminders.find(words, now, {})
    if request is None:
        return None
    if request.action == 'add':
        # "Set a reminder for 5, open Chrome": after a bare comma, an order is not what the reminder says.
        start = words.casefold().find(request.text.casefold()) if request.text else -1
        first = re.split(r',\s|\sand\s', request.text)[0]
        if start > 0 and BY_COMMA.search(words[:start]) and (re.fullmatch(r'(?:cancel|delete|remove|move) .+ one', first, re.I) or any(
                ability.find(first, now, [Step('reminder', '', {'request': request})])
                for ability in ABILITIES.values() if ability.name not in ('note', 'told'))):
            return None
        if THEN_ORDER.search(request.text) and before:
            return None
    return {'request': request}


def complete(request, now):
    """True when a new reminder needs no further question."""
    if request.action != 'add' or not request.phrase or not request.text:
        return request.action != 'add'
    try:
        when.settle(when.read(request.phrase, bare=True), now)
        return True
    except when.Unclear:
        return False


def run_reminder(turn, step):
    from dataclasses import replace
    request, brain = step.args['request'], turn.brain
    fresh = 0 <= turn.now - turn.seen.at < reminders.FOLLOW_UP
    words = ''
    if request.action == 'add':
        text = request.text
        if THE_URGENT.fullmatch(text):
            found = chosen_task(turn)
            if not found:
                return Outcome('You have no open tasks, so I set no reminder.', 'failed')
            text = found[0]['text']
        elif re.fullmatch(IT, text, re.I):
            if not (fresh and turn.seen.item):  # Never set a reminder that only says "it".
                brain.skill_state.clear()
                brain.skill_state.update(ask='what', phrase=request.phrase, private=request.private, at=turn.now)
                return Outcome('What should I remind you about?', 'asked')
            text = turn.seen.item
        words = f"remind me {'privately ' * request.private}{request.phrase} to {text}" if request.phrase else ''
        request = replace(request, text=text)
    before = {row['id']: row for row in reminders.rows(turn.person, **turn.store)}
    text = reminders.run(request, turn.person, now=turn.now, state=brain.skill_state, check=turn.check, **turn.store)
    if request.action == 'list':
        return Outcome(text)
    after = {row['id']: row for row in reminders.rows(turn.person, **turn.store)}
    added = [row for number, row in after.items() if number not in before and request.action == 'add']
    gone = [row for number, row in before.items() if number not in after and request.action == 'cancel']
    moved = [[before[number], row] for number, row in after.items()
             if number in before and row != before[number] and request.action in ('move', 'snooze')]
    if added:
        turn.notice(added[0]['text'], turn.seen.task if added[0]['text'] == turn.seen.item else 0)
        return Outcome(text, did='set a reminder', undo={'added': added}, words=words)
    if gone:
        return Outcome(text, did='cancelled a reminder', undo={'gone': gone}, words=step.words)
    if moved:
        turn.notice(moved[0][1]['text'])
        return Outcome(text, did='moved a reminder', undo={'moved': moved}, words=step.words)
    return Outcome(text, 'asked' if text.rstrip('.').endswith('?') or text.startswith('Which one') or brain.skill_state.get('ask') else 'failed'
                   if not text.startswith(('I already', 'Okay')) else 'done')


def undo_reminder(turn, undo):
    known = {row['id']: row for row in reminders.rows(turn.person, **turn.store)}
    if undo.get('added'):
        row = undo['added'][0]
        if not reminders.remove([row['id']], check=turn.check, **turn.store):
            raise ValueError(f"The reminder {quoted(row['text'])} is already gone.")
        return f"I removed the reminder {quoted(row['text'])}"
    if undo.get('gone'):
        back = []
        for row in undo['gone']:
            due = when.next_time(row['repeat'], turn.now) if row['repeat'] and row['due'] <= turn.now else row['due']
            if due > turn.now and row['id'] not in known:
                reminders.save(turn.person, row['text'], when.When(due, row['repeat']), private=row['private'], now=turn.now,
                               check=turn.check, **turn.store)
                back.append(f"{row['text']}, {when.say(due, turn.now, row['repeat'])}")
        if not back:
            raise ValueError('The time of that reminder has passed. Tell me a new time.')
        return 'the reminder is back: ' + joined(back)
    earlier, later = undo['moved'][0]
    if known.get(later['id']) != later:
        raise ValueError(f"The reminder {quoted(later['text'])} has changed since then, so I left it.")
    if earlier['due'] <= turn.now:
        raise ValueError('The earlier time has passed. Tell me a new time.')
    reminders.reschedule(later['id'], earlier['due'], earlier['repeat'], check=turn.check, **turn.store)
    return f"{earlier['text']}, again {when.say(earlier['due'], turn.now, earlier['repeat'])}"


def prove_reminder(turn, undo):
    known = {row['id']: row for row in reminders.rows(turn.person, **turn.store)}
    if undo.get('gone'):
        left = [row for row in undo['gone'] if row['id'] in known]
        return not left, f"{joined([quoted(row['text']) for row in undo['gone']])} is {'still there' if left else 'gone'}"
    row = undo['added'][0] if undo.get('added') else undo['moved'][0][1]
    saved = known.get(row['id'])
    if saved:
        return True, f"{quoted(saved['text'])} is saved, {when.say(saved['due'], turn.now, saved['repeat'])}"
    return (True, f"{quoted(row['text'])} was saved, and its time has passed") if row['due'] <= turn.now else (
        False, f"{quoted(row['text'])} is not in your reminders now")


# ---------------------------------------------------------- the laptop

PC = r"(?:(?:my|the|our) )?(?:windows )?(?:laptop|pc|computer)"
ON_PC = re.compile(rf"^(?:on|in) {PC} | (?:on|in) {PC}$", re.I)
PC_VOLUME = re.compile(rf"\b{PC}(?:'s)? (?=(?:volume|sound|audio)\b)|(?<=^mute ){PC}$", re.I)


def off_pc(words):
    """The same order without "on my laptop"."""
    return ON_PC.sub('', words)


def find_volume(words, now, before):
    named = {'laptop': True} if ON_PC.search(words) or PC_VOLUME.search(words) else {}
    words = PC_VOLUME.sub(lambda match: 'the ' if match.end() < len(match.string) else 'volume', off_pc(words))
    words = re.sub(r'\b(the |my )?(?:sound|audio)\b', r'\1volume', re.sub(r' a (?:little )?(?:bit|little)$', '', words, flags=re.I), flags=re.I)
    words = re.sub(r'turn (?:the |my )?volume off|turn off (?:the |my )?volume', 'mute volume', words, flags=re.I)
    action = volume_action(words)
    if not action and (match := re.fullmatch(r'(?:turn |put )?it (up|down)|mute it', words, re.I)) and before and before[-1].name == 'volume':
        action = (match[1] or 'mute').casefold()
    return {'way': action, **named} if action else None


def run_volume(turn, step):
    from skills.device import volume
    way = step.args['way']
    text = volume(way)
    if text.startswith('Could not'):
        return Outcome(text, 'failed')
    return Outcome(text, did={'mute': 'pressed mute'}.get(way, f'turned the volume {way}'),
                   undo={'way': way}, words='mute volume' if way == 'mute' else f'volume {way}')


def undo_volume(turn, undo):
    from skills.device import volume
    text = volume({'up': 'down', 'down': 'up', 'mute': 'mute'}[undo['way']])
    if text.startswith('Could not'):
        raise ValueError(text)
    return 'I pressed mute again' if undo['way'] == 'mute' else f"the volume went {'down' if undo['way'] == 'up' else 'up'} again"


def find_open(words, now, before):
    if not (match := START.fullmatch(off_pc(words))):
        return None
    name = re.sub(r'^(?:google|web|windows) ', '', match['app'].casefold())
    return {'app': {'calc': 'calculator', 'browser': 'chrome', 'explorer': 'file explorer'}.get(name, name),
            **({'laptop': True} if ON_PC.search(words) else {})}


def find_search(words, now, before):
    words = re.sub(r' (?:so|because)(?: that)? (?:i|we)\b.*$', '', words, flags=re.I)
    named_pc = {'laptop': True} if ON_PC.search(words) else {}
    match = SEARCH.fullmatch(re.sub(rf'^(?:on|in) {PC} ', '', words, flags=re.I))
    if not match or re.fullmatch(IT, match['query'], re.I) or AND_ORDER.search(match['query']):
        return None
    opened = bool(before) and before[-1].name == 'open' and before[-1].args['app'] in apps.RESULTS
    named = (match['where'] or match['where2'] or '').casefold()
    if not opened and not named:
        return None  # "Search for X" by itself is public research, as before.
    browser = 'youtube' if named == 'youtube' else 'chrome' if named and named != 'online' or not opened else before[-1].args['app']
    return {'app': browser, 'query': match['query'].strip(' "'), 'beside': not opened and named not in ('youtube', 'chrome'), **named_pc}


def run_open(turn, step):
    name, query = step.args['app'], step.args.get('query', '')
    shown = apps.NAMES[name]
    if query:
        from brain.website_action import SECRET, UNSUPPORTED
        from cloud.web_research import private_query
        if turn.brain.private_mode:
            return Outcome('Private mode is on, so I did not search the web.', 'failed')
        if private_query(query) or SECRET.search(query) or filing.SECRET.search(query) or UNSUPPORTED.search(query) or len(query) > 240:
            return Outcome('I did not search. Give me just the public topic, up to 240 characters.', 'failed')
    turn.check()
    try:
        apps.start(name, query, turn.brain.website_opener)
    except (OSError, ValueError) as problem:
        reason = str(problem) if isinstance(problem, ValueError) else 'Windows could not start it.'
        return Outcome(f'I could not open {shown}. {reason}', 'failed')
    seen = apps.running(name, wait=2)
    doing = f'open {shown}' + (f' with the results for {quoted(query)}' if query else '')
    did = (f'opened {shown}' + (f' and searched for {quoted(query)}' if query else ''))
    undo, words = {'app': name}, f'open {name}' + (f' and search for {query}' if query else '')
    if query:
        turn.notice(query)
    if seen:
        return Outcome(did[0].upper() + did[1:] + '.', did=did, undo=undo, words=words)
    return Outcome(f"I asked Windows to {doing}{', but I do not see it running' if seen is False else ''}.", 'unsure',
                   f'asked Windows to {doing}', undo, words)


def undo_open(turn, undo):
    raise ValueError(f"I will not close {apps.NAMES[undo['app']]} for you, because you may have work in it.")


def prove_open(turn, undo):
    seen = apps.running(undo['app'])
    name = apps.NAMES[undo['app']]
    return seen, f'{name} is running' if seen else f'I do not see {name} running' if seen is False else f'I cannot see whether {name} is open'


# ---------------------------------------------------------- notes

def find_note(words, now, before):
    request = spoken_memory.parse(words, now)
    return {'request': request} if request and request.action == 'save' else None


def run_note(turn, step):
    def saved():
        return {row['id'] for row in notes.everyday(turn.person, now=turn.now, **turn.store)}
    before = saved()
    text, _ = spoken_memory.run(step.args['request'], turn.person, db_path=turn.brain.db_path, now=turn.now, check=turn.check)
    new = saved() - before
    # The diary never repeats what a note says.
    return Outcome(text, did='saved a note', undo={'note': new.pop()}) if new else Outcome(text)


def undo_note(turn, undo):
    from storage import store
    with store.store_connection(turn.brain.db_path, erase=True) as db:
        gone = db.execute("DELETE FROM memories WHERE id=? AND person_id=? AND project_id=''", (undo['note'], turn.person)).rowcount
    if not gone:
        raise ValueError('That note is already gone.')
    return 'I removed the note'


def prove_note(turn, undo):
    there = any(row['id'] == undo['note'] for row in notes.everyday(turn.person, now=turn.now, **turn.store))
    return there, 'the note is in your locked notes' if there else 'that note is not in your locked notes now'


# brain/advice.py adds what LYA can advise on.
ABILITIES = {item.name: item for item in (
    Ability('time', ('what is the time',), ('time',), False, find_time, run_time),
    Ability('agenda', ('what is left today', 'what do I have tomorrow'), ('tasks', 'reminders'), False, find_agenda, run_agenda),
    Ability('urgent', ('pick the most urgent task', 'is there anything urgent today'), ('tasks', 'reminders'), False, find_urgent, run_urgent),
    Ability('tasks', ('show my tasks', 'how many tasks do I have'), ('tasks',), False, find_tasks, run_tasks),
    Ability('task color', (), ('tasks',), False, find_task_color, run_task_color),
    Ability('task status', (), ('tasks',), False, find_status, run_status),
    Ability('task done', ('mark the WORDS task as done', 'mark it as done'), ('tasks',), True, find_done, run_done, undo_task, prove_task),
    Ability('task add', ('add WORDS to my tasks',), ('tasks',), True, find_add, run_add, undo_task, prove_task),
    Ability('note', ('remember that WORDS',), ('memory_write',), True, find_note, run_note, undo_note, prove_note),
    Ability('reminder', ('remind me TIME to WORDS', 'remind me TIME about it', 'cancel my WORDS reminder', 'move my WORDS reminder to TIME',
                         'what are my reminders'), ('reminders',), True, find_reminder, run_reminder, undo_reminder, prove_reminder),
    Ability('volume', ('volume up', 'volume down', 'mute volume'), ('volume',), True, find_volume, run_volume, undo_volume,
            lambda turn, undo: (None, 'I pressed the volume key, but I cannot read the level back, so please listen')),
    Ability('search', ('open chrome and search for WORDS', 'open youtube and search for WORDS'), ('open_app',), True, find_search, run_open, undo_open, prove_open),
    Ability('open', tuple(f'open {name}' for name in apps.NAMES), ('open_app',), True, find_open, run_open, undo_open, prove_open),
    Ability('told', (), ('chat',), False, find_told, lambda turn, step: Outcome('')),
)}
