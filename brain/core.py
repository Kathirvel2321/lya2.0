"""Plan, act, check: LYA's central loop for orders the owner gives in ordinary words.

Fixed rules split a sentence into steps from brain/abilities.py. If they cannot, the
chat model may rewrite the owner's words as such orders; the same rules then read its
lines, and nothing is changed before the owner says yes. Neither ever sees a task, a
reminder or a note while planning: the laptop fills those in while it does the steps.
Every change goes into the action diary, which answers "why did you do that" and "undo that".
"""
from collections import Counter
import datetime
import re

from brain import abilities, about_me, advice, diary, filing, librarian, routines
from brain.abilities import ABILITIES, IT, THE_URGENT, Outcome, Seen, Step, Turn, joined, quoted
from brain.capabilities import COMMANDS, matches, volume_action
from skills import reminders, when

MOST = 5            # Steps in one request.
TWICE = 2           # The same step never runs more often in one request.
LONGEST = 400       # Characters. A longer text is a story or a paste, not an order.
WAIT = 180          # Seconds in which "yes" still answers LYA's question.

JOIN = re.compile(r"[,;.?!]*\s+(?:(?:and|then|also|plus|so|after that|afterwards|finally)\b[ ,]*)+|\s*[,;?!]+\s*|\.\s+", re.I)
LEAD = re.compile(r"^(?:(?:and|also|then|first(?:ly)?|second(?:ly)?|finally|lastly|now|just|please|kindly|ok(?:ay)?|so|well|yes|yeah|hey|hi|hello|"
                  r"good (?:morning|afternoon|evening)|lya|laya|leya|liya|buddy|bro|after that|(?:can|could|would|will) you|i (?:want|need|would like) you to|go ahead and|"
                  r"i (?:want|need|would like) to (?=(?:see|know|hear|open|mark|add|check)\b)|let(?:'s| us)|help me|"
                  r"(?:tell me|show me|let me know|check|see) (?=(?:what|which|how many|is there|if there|do i have|if i have)\b)(?:if (?=there|i ))?)\b[ ,]*)+", re.I)
TRAIL = re.compile(r"(?:[ ,]+(?:please|thanks|thank you|ok(?:ay)?|buddy|bro|lya|for me|right now|now|quickly|too|as well|also|sir))+$", re.I)
# "I do not feel like typing - can you just open Chrome?" The story explains, the question orders.
ASKED = re.compile(r"(?P<story>[^?]*?[^?\s,;.!—–-])(?:\s*[—–]+\s*|\s+-+\s+|\s*[,;.!]+\s*|\s+)(?:(?:so|and|but)\s+)?(?P<order>(?:please |lya,? )?(?:can|could|would|will) you\b.+)", re.I)
REASON = re.compile(r"(?:\s*[,;.?!—–-]+\s*|\s+)(?:(?:so|because)(?: that)? (?:i|it|my|we|our|the|he|she|they|there)\b|(?:as|since) (?:i|it|we)\b|(?<=[?.!] )(?:i|it|my)\b)[^?]*$", re.I)
NOT_A_STORY = re.compile(r"\b(?:said|says|say|saying|told|tells?|asked|asks|wrote|if|when|whenever|unless|until|after|before|example|once)\b", re.I)
NOT_A_REASON = re.compile(r"\b(?:said|says|told|asked|if|when|whenever|unless|until)\b", re.I)
OWN_RULES = re.compile(r"(?:private|secret|council|project \S+|public archive \S+|shared memory)\s*:|(?:task add|task done|correct|recall|link|obsidian|research) ", re.I)
HANDS = {'volume', 'open', 'search'}

YES = re.compile(r"(?:yes|yeah|yep|sure|ok(?:ay)?|do it|go ahead|please do)(?:[ ,]+(?:please|do it|do that|go ahead|buddy|lya))*", re.I)
NO = re.compile(r"(?:no|nope|don'?t|do not|cancel|never ?mind|leave it|stop|not now)(?:[ ,]+(?:thanks?|thank you|do it|do that|buddy|lya))*", re.I)
WHY = re.compile(r"why (?:did|have) you (?:just )?(?:(?P<that>(?:do|done|did) (?:that|it|this))|(?P<verb>open|set|add|cancel|delete|remove|rename|mute|turn|change|close|mark|move|save|search)(?:ed)? .+)", re.I)
VERBS = {'set': ('reminder',), 'add': ('task add', 'reminder', 'plan save'), 'cancel': ('reminder',), 'delete': ('reminder', 'routine'), 'remove': ('reminder', 'routine'),
         'move': ('reminder',), 'mute': ('volume',), 'turn': ('volume',), 'change': ('volume', 'reminder', 'routine'), 'rename': ('routine',), 'close': ('task done',),
         'mark': ('task done',), 'save': ('note', 'filing', 'routine'), 'search': ('search',), 'open': ('open', 'search')}
DID = re.compile(rf"(?:(?:tell|show) me )?what (?:did|have) you (?:do|done)(?: for me)?(?: (?:on )?(?P<day>today|yesterday|this morning|last night|just now|so far|{when.WEEKDAY}))?|"
                 r"(?:show|open|read)(?: me)? your (?:action )?diary", re.I)
AGAIN = re.compile(rf"(?:do|repeat) (?:the same(?: thing)?|that|it|everything|what)(?: again)?(?: (?:that |as )?you did)?(?: (?:on )?(?P<day>yesterday|today|{when.WEEKDAY}))?(?: again)?|"
                   r"(?:the )?same (?:thing )?again", re.I)
PROOF = re.compile(r"(?:did|has|have|is|was|are)(?: you)?(?: (?:it|that|this|they|(?:the|my) (?P<what>reminder|alarm|task|note|volume|app|routine)s?))?(?: (?:really|actually|definitely))?"
                   r"(?: (?:get|got|been|be))?(?: (?:really|actually))? (?:save|set|add|work|do|mark|open|cancel|close|go through|happen)(?:d|ed|ned|led)?"
                   r"(?: (?:it|that|this|the (?P<what2>reminder|alarm|task|note|routine)))?(?: (?:really|properly|correctly|now|or not))*", re.I)
CLEAR = re.compile(r"(?:clear|delete|erase|empty) your (?:action )?diary", re.I)

DAY_WORD = re.compile(rf"\b(?:tomorrow|{when.WEEKDAY})\b", re.I)

# The chat model is asked only about sentences that name something from the list and are not a
# condition, a refusal, a report or a question about how things work.
TOPIC = re.compile(r"\b(?:tasks?|to-?dos?|to do list|remind(?:er|ers)?|alarms?|volume|sound|louder|quieter|mute|calculator|notepad|chrome|browser|youtube|file explorer)\b", re.I)
RISKY = re.compile(r"\b(?:don'?t|do not|never|not|no|if|when|whenever|unless|until|without|except|instead|every time|from now on|how|why|explain|write|story|poem|"
                   r"code|translate|said|says|say|told|example|what (?:is|are|does|happens)|did|should|yesterday)\b", re.I)


SPOKEN_CLOCK = re.compile(r"\b(\d{1,2}) ([0-5]\d) ?([ap]\.?m\b)", re.I)  # Speech writes "6 15 pm".


def clean(text):
    return TRAIL.sub('', LEAD.sub('', text.strip(' ,;.!?'))).strip(' ,;.!?')


def step_for(words, now, before=(), known=routines.NOBODY):
    """The one ability these words ask for, or None. `known` holds the owner's routines."""
    if named := known.called(words):
        return Step('use routine', words.strip(' ,;.!?'), {'id': named[0]['id'], 'laptop': named[1]})
    words = clean(words)
    if not words:
        return None
    last = next((step.name for step in reversed(before) if step.name != 'told'), '')
    if before and re.search(r'\bones?$', words, re.I) and re.match(r'(?:cancel|delete|remove|move|change)\b', words, re.I) and last == 'reminder':
        words = re.sub(r'\bones?$', 'reminder', words, flags=re.I)
    options = [words]
    if last == 'open':
        options.append('open ' + words)
    if last == 'reminder':
        verb = before[-1].args['request'].action
        options.append({'add': 'remind me ', 'cancel': 'cancel '}.get(verb, '') + words)
    for number, option in enumerate(options):
        for ability in ABILITIES.values():
            args = ability.find(option, now, before)
            if args is None or number and (ability.name != last or last == 'reminder' and not abilities.complete(args['request'], now)):
                continue
            return Step(ability.name, option, args)
    return None


def unfinished(step, now):
    return step.name == 'reminder' and not abilities.complete(step.args['request'], now)


def swallows(step):
    """True when the words that follow may still belong to this step: "remind me at 6 to eat and ..."."""
    if step.name == 'note':
        return True
    if step.name == 'task add':
        return step.args['open']
    return (step.name == 'reminder' and step.args['request'].action == 'add'
            and bool(step.args['request'].text) and step.words.casefold().rstrip(' .').endswith(step.args['request'].text.casefold()))


def split(text, now, loose=False, known=routines.NOBODY):
    """Read a whole sentence as steps, or return None. Every single part must be understood."""
    quotes = [match.span() for match in re.finditer(r'"[^"]*"', text)]
    joints = [match.span() for match in JOIN.finditer(text) if not any(start < match.start() < end - 1 for start, end in quotes)]
    if len(text) > LONGEST or len(joints) > 14 or OWN_RULES.match(text):
        return None
    ends = [(start, end) for start, end in joints if start] + [(len(text), len(text))]
    seen = {}

    def read(at, before):
        if at >= len(text):
            return before
        for start, end in ends:
            if start <= at:
                continue
            key = at, start, before[-1].name if before else '', before[-1].words if before else ''
            if key not in seen:
                seen[key] = step_for(text[at:start], now, before, known)
            step = seen[key]
            if step is None or unfinished(step, now) and (not loose or any(unfinished(other, now) for other in before)):
                continue
            if before and (step.name in HANDS or step.name == 'plan') and swallows(before[-1]):
                continue  # "Remind me at 6 to open the window and turn the volume down" is one reminder.
            found = read(end, [*before, step])
            if found:
                return found
        return None
    return read(0, [])


def plan(text, now, known=routines.NOBODY):
    """Return the steps the owner asked for, or None when any part of it is something else."""
    text = tidy(text)
    steps = split(text, now, known=known) or split(text, now, loose=True, known=known)
    if not steps or steps[-1].name == 'told' or len(steps) == 1 and steps[0].args.get('beside'):
        return None
    return joined_up(steps)


def tidy(text):
    text = ' '.join(re.sub('[“”]', '"', text.replace('’', "'")).split())
    text = SPOKEN_CLOCK.sub(r'\1:\2 \3', text)
    text = re.sub(rf"^((?:(?:hey )?lya,? )?(?:on|in) {abilities.PC}), ", r'\1 ', text, flags=re.I)
    return re.sub(r'([,.;])"', r'",', text)  # "cheap flights," and open ...


def asked(text):
    """(the story, the order in it) when someone tells why before or after asking, or None."""
    text = tidy(text).rstrip(' .!?')
    match = ASKED.fullmatch(text) if len(text) <= LONGEST and not OWN_RULES.match(text) else None
    story, order = (match['story'], match['order']) if match else ('', text)
    reason = REASON.search(order)
    if reason and reason.start() and not abilities.AND_ORDER.search(reason[0]):
        story, order = f'{story}. {reason[0]}'.strip(' .,;?!—–-'), order[:reason.start()]
    # "Before you open Chrome, can you ..." orders things in time. "... so I can do it before class" only explains.
    first = match['story'] if match else ''
    return (story, order) if story and not NOT_A_STORY.search(first) and not NOT_A_REASON.search(story) else None


def joined_up(steps):
    """ "Open Chrome and search for X" is one page, not a window and a page."""
    found = []
    for step in steps:
        if step.name == 'search' and found and found[-1].name == 'open' and found[-1].args['app'] == step.args['app']:
            window = found.pop()
            step.words = f'{window.words} and {step.words}'
            if window.args.get('laptop'):
                step.args['laptop'] = True
        found.append(step)
    return found


def partly(text, now, known=routines.NOBODY):
    """(steps, orders that are not on the list) for a sentence that is only partly understood, or None."""
    text = tidy(text)
    if len(text) > LONGEST or RISKY.search(text) or OWN_RULES.match(text):
        return None
    parts = clauses(text)
    if len(parts) < 2 or len(parts) > MOST + 1:
        return None
    steps, left = [], []
    for part in parts:
        step = step_for(part, now, steps, known)
        if step is not None and step.name != 'told':
            steps.append(step)
        elif re.match(abilities.ORDER + r'|(?:what|which|how many)\b', clean(part), re.I):
            left.append(clean(part))
        else:
            return None  # Ordinary talk with an order in it. The parts after this one know what to do.
    return (joined_up(steps), left) if steps and left else None


def clauses(text):
    quotes = [match.span() for match in re.finditer(r'"[^"]*"', text)]
    parts, at = [], 0
    for match in JOIN.finditer(text):
        if match.start() and not any(start < match.start() < end - 1 for start, end in quotes):
            parts.append(text[at:match.start()])
            at = match.end()
    return [part for part in (*parts, text[at:]) if part.strip()]


class Core:
    """One owner's plans for one Brain. What it holds in memory is forgotten on lock or sign-out."""

    def __init__(self, brain):
        self.brain, self.place = brain, 'laptop'
        self.reach = None  # Away from the laptop: returns why its apps and volume cannot be used now, or ''. None means never.
        self.clear()

    def clear(self):
        self.seen = Seen()
        self.waiting = None  # A question that only "yes" or "no" answers.
        self.done = []       # This conversation's diary entries, oldest first.
        self.story = ''      # "My exam is on Monday, can you ...": the part that may be worth keeping.
        self.advised = None  # The last advice, for "why" and "and after that".
        self.trouble = 0     # When the last ordinary talk was about a problem or a question.
        self.last = 0, []    # The last jobs, for "call that work mode".
        self.known, self.names_at = routines.NOBODY, None  # The owner's routines, and the state of the store they came from.

    @property
    def now(self):
        return self.brain.clock()

    # Understanding

    def study_turn(self, text, check, stages):
        from brain import study
        pending = self.waiting if self.waiting and 'study' in self.waiting else None
        if not pending and not study.START.fullmatch(study.normalize(text)):
            return None
        self.waiting = self.advised = None
        self.story = ''
        if pending and (librarian.command(text) or OWN_RULES.match(text)):
            return None
        if pending and not 0 <= self.now - pending['at'] < WAIT:
            return 'That study draft expired. Start again with the exam date.', 'core'
        return study.handle(self, text, pending, check, stages)

    def wants(self, text):
        """What to run for these words, or None when they are for another part of LYA."""
        trouble, self.trouble = self.trouble, 0
        self.names_at, self.known = routines.names_for(self)
        wanted = self.meant(text)
        if wanted and wanted[0] == 'steps':
            steps = self.advisable(wanted[1], self.now - trouble < WAIT)
            wanted = steps and ('steps', steps)
        if not wanted:
            self.story = ''
            self.trouble = self.now if advice.TROUBLE.search(text) or advice.ASKS.search(clean(text)) else 0
        return wanted

    def advisable(self, steps, in_trouble):
        """The steps with every "it" of a plan named, or None when these words ask the chat model for advice."""
        if not any(step.name in advice.ADVICE for step in steps):
            return steps
        if not self.brain._identified() and (self.place == 'laptop' or any(step.args.get('maybe') for step in steps)):
            return None  # A visitor has no tasks here. The chat model can still help them.
        if in_trouble and len(steps) == 1 and steps[0].args.get('open'):
            return None  # "My laptop is not starting." "What should I do first?"
        seen = self.seen.item if 0 <= self.now - self.seen.at < WAIT else ''
        return advice.settled(steps, self.story, seen)

    def meant(self, text):
        said, self.story = clean(' '.join(text.replace('’', "'").split())), ''
        waiting, self.waiting = self.waiting, None
        advised, self.advised = self.advised, None
        if waiting and not {'project_resume', 'natural_save'} & waiting.keys() and self.now - waiting['at'] < WAIT:
            if waiting.get('question') and said.casefold() in ('continue', 'resume', 'say that again', 'repeat that'):
                self.waiting = waiting
                return 'repeat_question', waiting['question']
            whole = ' '.join(text.split()).strip(' .!?,')
            if NO.fullmatch(whole):
                return 'no', waiting
            if 'teach' in waiting and not ('steps' in waiting and YES.fullmatch(whole)):
                if found := routines.continued(self, waiting['teach'], text):
                    return 'routine', found
            elif 'draft' in waiting:  # Which exam, on what day, or what it covers.
                step = waiting['draft'] if YES.fullmatch(whole) else self.detail(waiting, text)
                if step:
                    return 'steps', [step]
            elif YES.fullmatch(whole):
                return 'yes', waiting
            elif 'proposal' in waiting:
                from brain.study import CORRECTION
                revised = CORRECTION.sub('', whole.casefold())
                if revised != whole.casefold():
                    draft = waiting['proposal']
                    day, rest = advice.day_in(revised, self.brain.librarian.today())
                    if day and not rest.strip(' ,.!'):
                        return 'steps', [Step('plan', draft.words, {**draft.args, 'day': day})]
                    parts = advice.topics(revised)
                    if parts and not plan(revised, self.now):
                        return 'steps', [Step('plan', draft.words, {**draft.args, 'parts': parts})]
        if advised and self.now - advised.at < WAIT and (kind := advice.follow(advised, text)):
            return kind, advised
        if librarian.command(text) == 'undo':
            filed = self.done[-1]['steps'][0]['name'] == 'filing' if self.done else self.brain.librarian.saved
            return None if filed else ('undo', None)
        if match := WHY.fullmatch(said):
            return 'why', VERBS.get((match['verb'] or '').casefold(), ())
        if match := DID.fullmatch(said):
            return 'did', (match['day'] or '').casefold()
        if (match := AGAIN.fullmatch(said)) and re.search(r'\b(?:again|did|same|repeat)\b', said, re.I):
            return 'again', (match['day'] or '').casefold()
        if match := PROOF.fullmatch(said):
            return 'proof', (match['what'] or match['what2'] or '').casefold()
        if CLEAR.fullmatch(said):
            return 'clear', None
        if found := routines.wish(self, text):
            return 'routine', found
        steps = plan(text, self.now, self.known)
        if steps and any(unfinished(step, self.now) for step in steps):  # "... at 6 pm because the garden is dry" does have a time.
            better = asked(text)
            other = plan(better[1], self.now, self.known) if better else None
            if other and not any(unfinished(step, self.now) for step in other):
                self.story = better[0]
                return 'steps', other
        if steps:
            if len(steps) == 1 and not self.alone(steps[0], text):
                return None
            story = (asked(text) or ('', ''))[0]
            self.story = '' if not story or plan(story, self.now) else story
            return 'steps', steps
        found = partly(text, self.now, self.known)
        if found:
            return 'partly', found
        self.story, order = asked(text) or ('', '')
        steps = plan(order, self.now, self.known) if order else None
        if steps:
            return 'steps', steps
        found = partly(order, self.now, self.known) if order else None
        return ('partly', found) if found else None

    def detail(self, waiting, text):
        """The plan with the detail LYA asked for, or None when these words are a new request."""
        if plan(text, self.now, self.known) or librarian.command(text) or OWN_RULES.match(text) or any(matches(name, text.strip().casefold()) for name in COMMANDS):
            return None
        return advice.answered(waiting, text, self.now)

    def alone(self, step, text):
        """True when a single step is not already handled by an exact command elsewhere."""
        low = text.strip().casefold()
        if step.name == 'task status' and re.fullmatch(IT, step.args['text'], re.I):
            return bool(self.seen.task and 0 <= self.now - self.seen.at < WAIT)
        if self.place != 'laptop' and step.name in ('time', 'tasks', 'volume', 'open'):
            return True  # The exact commands belong to the laptop.
        if self.place != 'laptop' and step.name == 'search':
            return bool(abilities.START.match(abilities.off_pc(clean(text)))  # "Search for ..." is public research there.
                        or step.args.get('laptop') and re.search(r'\b(?:youtube|chrome)\b', step.words, re.I))
        if step.name == 'reminder':
            wanted = step.args['request']
            if any(form.fullmatch(clean(tidy(text))) for form in (abilities.SET_FOR, abilities.MOVE_TO)) or SPOKEN_CLOCK.search(text):
                return True  # Forms that only this list reads.
            return wanted.action == 'add' and bool(THE_URGENT.fullmatch(wanted.text) or re.fullmatch(IT, wanted.text, re.I))
        if step.name == 'volume':
            return not volume_action(low)
        return step.name != 'note' and not matches('time', low) and low not in ('open calculator', 'open youtube', 'tasks', 'show tasks')

    # Doing

    def run(self, wanted, text, check, stages):
        """Return (what LYA says, route), or None when nothing here fits after all."""
        kind, detail = wanted
        if self.story:
            # A reason such as "I have been staring at the screen for ages" is not worth keeping. An exam date or a decision is.
            today = self.brain.librarian.today()
            worth = abilities.due_day(self.story, today) or any(item.kind not in ('Personal', filing.PASSED) for item in filing.sort(self.story, today, (), 'any'))
            filed = self.brain.file(self.story, check) if worth else None
            reply = self.do(detail, text, check, stages) if kind == 'steps' else self.partly(*detail, text, check, stages)
            if reply is None:
                return (filed.text, 'core') if filed else None
            said, route = reply
            return f'{said}\n\n{filed.text}' if filed and (filed.new or filed.local) else said, route
        if kind == 'steps':
            return self.do(detail, text, check, stages)
        if kind == 'repeat_question':
            self.brain._authorize('tasks', text)
            check()
            return detail, 'core'
        if kind == 'no':
            return 'Okay. I changed nothing.', 'core'
        if kind == 'yes':
            if 'undo' in detail:
                return self.undo(detail['undo'], text, check)
            return self.do(detail['steps'], detail['asked'], check, stages)
        if kind == 'partly':
            return self.partly(*detail, text, check, stages)
        if kind == 'clear':
            return self.clear_diary(text, check)
        if kind == 'routine':
            return routines.answer(self, detail, text, check)
        return getattr(self, kind)(detail, text, check)

    def do(self, steps, asked, check, stages):
        try:
            steps = routines.expanded(self, steps)
        except ValueError as problem:
            return f'{problem} Nothing was done.', 'core'
        jobs = [step for step in steps if step.name != 'routine']
        if len(jobs) > MOST:
            return f'That is {len(jobs)} jobs. I do up to {MOST} at a time, so tell me the first ones again. Nothing was done.', 'core'
        if max(Counter((step.name, step.words.casefold()) for step in steps).values()) > TWICE:
            return 'You asked for the same thing more than twice. Nothing was done.', 'core'
        if self.far(steps) and (reply := self.from_afar(steps, asked, check, stages)):
            return reply
        # Every permission comes first, so a refusal in the middle cannot leave a half-done job.
        person, looked = self.brain.session.person_id, set()
        for step in steps:
            ability = ABILITIES[step.name]
            needs = set(ability.actions) | ({'tasks'} if step.name == 'reminder' and THE_URGENT.fullmatch(step.args['request'].text) else set())
            for action in sorted(needs - {'chat', 'time'}):
                if ability.changes or action not in looked:
                    person = self.brain._authorize(action, step.words)
                    looked.add(action)
        check()
        if not any(step.name == 'reminder' for step in steps):
            self.brain.skill_state.clear()  # The owner moved on from an earlier question.
        self.seen.reason = ''
        steps = sorted(steps, key=lambda step: unfinished(step, self.now) or step.name == 'plan')  # Its question has to come last.
        turn, results = Turn(self.brain, person, self.now, check, self.seen, steps[-1]), []
        try:
            for step in steps:
                check()  # "Stop" also ends every later step.
                stages.append('step_' + step.name.replace(' ', '_'))
                results.append((step, self.attempt(turn, step)))
        finally:
            self.record(person, asked, results)
        said = []
        for number, (step, outcome) in enumerate(results):
            chosen = any(later.name == 'urgent' or later.name == 'reminder' and THE_URGENT.fullmatch(later.args['request'].text)
                         for later, _ in results[number + 1:])
            if outcome.text and not (step.name == 'tasks' and step.args.get('quiet') and chosen) and outcome.text not in said:
                said.append(outcome.text)
        if all(outcome.state == 'other' for _, outcome in results):
            return None
        failed = all(outcome.state == 'failed' for _, outcome in results)
        if all(outcome.state == 'done' for _, outcome in results):
            said.append(self.offer(person))
        return ' '.join(filter(None, said)), 'blocked' if failed else 'core'

    def offer(self, person):
        try:
            return routines.offer(self, person)
        except Exception:
            return ''  # The jobs are done. A missed offer is no reason to say otherwise.

    def recent(self):
        """The jobs of the last few minutes that "call that work mode" means."""
        return self.last[1] if 0 <= self.now - self.last[0] < routines.RECENT else []

    def forget_names(self):
        self.names_at = None

    def far(self, steps):
        """True when some steps need the laptop's apps or volume and the owner is somewhere else."""
        return self.place != 'laptop' and any(step.name in HANDS for step in steps)

    def from_afar(self, steps, asked, check, stages):
        """The laptop acts from afar only when the owner names it, or says yes to a question that does. None means go ahead."""
        if self.reach is None:
            return self.without_hands(steps, asked, check, stages)
        hands = [step for step in steps if step.name in HANDS]
        if not any(step.args.get('laptop') for step in hands):
            return self.ask(steps, asked, f'Should I do this: {self.named(steps)}?')
        problem = self.reach()
        if problem:
            return f'{problem} Nothing was done.', 'core'
        for step in hands:
            step.args['laptop'] = True  # "Turn the volume down and open Notepad on my laptop" means both.
            if step.args.get('query'):
                step.args['query'] = abilities.off_pc(step.args['query'])
        return None

    def named(self, steps):
        """The steps in words for a question. Away from the laptop they name it, so a yes covers it."""
        words = []
        for step in steps:
            if self.far([step]) and not step.args.get('laptop'):
                step.args['laptop'] = True
                words.append(f'{abilities.off_pc(step.words)} on your laptop')
            else:
                words.append(step.words)
        return joined(words, MOST)

    def without_hands(self, steps, asked, check, stages, left=()):
        """Away from the laptop: say what cannot be done there, and keep the rest of the request."""
        cannot = 'I open apps and change the volume only when you ask me on the laptop.'
        if left:
            cannot += f" I cannot do this part yet: {joined([quoted(part) for part in left])}."
        rest = [step for step in steps if step.name not in HANDS]
        if not rest or any(re.search(rf'\b{IT}\b', step.words, re.I) for step in rest):  # "It" may be what was not opened.
            return f'{cannot} Nothing was done.', 'core'
        if any(ABILITIES[step.name].changes and not looks(step) for step in rest):
            return self.ask(rest, asked, f"{cannot} I can do this: {joined([step.words for step in rest], MOST)}. Should I do that?")
        said, route = self.do(rest, asked, check, stages)
        return f'{cannot} {said}', route

    def open_to_all(self, steps):
        """True when nothing of the owner's is read, changed or opened, so no approval is needed."""
        return all(step.name == 'time' or self.far([step]) and self.reach is None for step in steps)

    def attempt(self, turn, step):
        try:
            outcome = ABILITIES[step.name].run(turn, step)
        except (InterruptedError, PermissionError):
            raise
        except ValueError as problem:
            outcome = Outcome(str(problem), 'failed')
        except Exception:
            outcome = Outcome(f'I could not finish this part: {step.words}.', 'failed')
        if self.far([step]) and outcome.words:
            outcome.words += ' on my laptop'  # So that it can be repeated from here.
        if outcome.state == 'failed':
            turn.notice('')  # A later "it" must not mean something from before.
        return outcome

    def single(self, name, words, person, check, **args):
        """Do one step for an exact command that was already authorized, and keep it in the diary."""
        step = Step(name, words, args)
        outcome = self.attempt(Turn(self.brain, person, self.now, check, self.seen), step)
        self.record(person, words, [(step, outcome)])
        return outcome.text

    def opened(self, text, name):
        step, outcome = Step('open', text, {'app': name}), Outcome('', did=f'opened {abilities.apps.NAMES[name]}', undo={'app': name}, words=text)
        self.record(self.brain.session.person_id, text, [(step, outcome)])

    def task_changed(self, text, person, number, title, added):
        """Keep an exact "task add" or "task done" command in the diary."""
        self.seen.at, self.seen.item, self.seen.task = self.now, title if added else '', number if added else 0
        undo = {'task': number if added else [number], 'added': added, 'text': title}
        outcome = Outcome('', did=f"{'added the task' if added else 'marked as done:'} {quoted(title)}", undo=undo,
                          words='' if added else f'mark {title} as done')
        self.record(person, text, [(Step('task add' if added else 'task done', text), outcome)])

    # After advice

    def explain(self, advised, text, check):
        self.turn('tasks', text, check)
        self.advised = advised
        return advice.explain(advised, datetime.date.fromtimestamp(self.now)), 'core'

    def following(self, advised, text, check):
        turn, number = self.turn('tasks', text, check), advised.number + 1
        if number >= len(advised.choices):
            return 'That was everything I know of.', 'core'
        advice.remember(turn, advised.choices, number)
        return f'After that: {advice.because(advised.choices[number])}.', 'core'

    # The diary

    def record(self, person, asked, results):
        jobs = [step for step, outcome in results if step.name != 'routine' and outcome.state not in ('failed', 'other')]
        if jobs:
            self.last = self.now, jobs
        steps = [dict(name=step.name, did=outcome.did, undo=outcome.undo, words=outcome.words, **({'routine': step.args['routine']} if 'routine' in step.args else {}))
                 for step, outcome in results if outcome.did]
        if not steps:
            return
        if any(step.name == 'note' for step, _ in results):  # What a note says stays in the note.
            asked = ' and '.join('remember something' if step.name == 'note' else step.words for step, _ in results)
        self.keep(person, asked, steps, self.seen.reason if any(step.name in ('urgent', 'reminder') for step, _ in results) else '')

    def keep(self, person, asked, steps, reason=''):
        if reason:
            steps[-1]['reason'] = reason
        entry = dict(id=0, at=self.now, place=self.place, undone=False, asked=asked, steps=steps)
        try:
            entry['id'] = diary.write(person, self.place, asked, steps, db_path=self.brain.db_path, now=self.now)
        except Exception:
            pass  # The job itself is done. This conversation can still undo it from memory.
        self.done = [*self.done, entry][-50:]

    def filed(self, place):
        """The librarian saved something by herself."""
        self.keep(self.brain.session.person_id, '', [dict(name='filing', did=f'saved a note in {place}', undo=None, words='')])

    def filing_undone(self):
        if self.done and self.done[-1]['steps'][0]['name'] == 'filing':
            self.close(self.done.pop())

    def close(self, entry):
        entry['undone'] = True
        if entry['id']:
            diary.mark_undone(entry['id'], db_path=self.brain.db_path)

    def turn(self, action, text, check):
        person = self.brain._authorize(action, text)
        check()
        return Turn(self.brain, person, self.now, check, self.seen)

    def history(self, turn, **limits):
        return diary.entries(turn.person, db_path=self.brain.db_path, now=self.now, **limits)

    def told(self, step):
        """One finished step in words that stay true on another day."""
        undo = step['undo'] or {}
        if step['name'] != 'reminder':
            return step['did']
        if undo.get('gone'):
            return f"{step['did']}: {joined([row['text'] for row in undo['gone']])}"
        row = undo['added'][0] if undo.get('added') else undo['moved'][0][1]
        return f"{step['did']}: {row['text']}, {when.say(row['due'], self.now, row['repeat'])}"

    def undo(self, entry, text, check):
        asking = entry is None and not self.done
        if asking:
            if not self.brain._files_itself():
                return None
            turn = self.turn('memory_read', text, check)
            old = [row for row in self.history(turn, since=self.now - 86400, place=self.place, limit=10)
                   if not row['undone'] and row['steps'][0]['name'] != 'filing']
            if not old:
                return None
            self.waiting = {'at': self.now, 'undo': old[0]}
            return (f"The last thing I did was {when.say(old[0]['at'], self.now)}: {joined([self.told(step) for step in old[0]['steps']])}. "
                    'Should I undo it?'), 'core'
        entry = entry or self.done[-1]
        taken, left = [], []
        for step in reversed(entry['steps']):
            ability = ABILITIES[step['name']]
            turn = self.turn(ability.actions[0], f"undo: {self.told(step)}", check)
            try:
                if step['name'] in HANDS and self.place != 'laptop' and (self.reach is None or self.reach()):
                    raise ValueError(self.reach() if self.reach else 'I can take that back only on the laptop.')
                taken.append(ability.undo(turn, step['undo']))
            except ValueError as problem:
                left.append(str(problem))
        self.brain.skill_state.clear()
        self.done = [row for row in self.done if row is not entry]
        if taken:
            self.close(entry)
        return ((f'Undone: {joined(taken)}.' if taken else 'I could not undo that.') + ''.join(' ' + reason for reason in left)), 'core'

    def why(self, kinds, text, check):
        entry = next((row for row in reversed(self.done) if not kinds or any(step['name'] in kinds for step in row['steps'])), None)
        if entry is None:
            if not kinds or not self.brain._files_itself():
                return None  # "Why did you do that" after ordinary talk is about the talk.
            turn = self.turn('memory_read', text, check)
            entry = next((row for row in self.history(turn) if any(step['name'] in kinds for step in row['steps'])), None)
            if entry is None:
                return 'My diary shows that I did not do that in the last 30 days.', 'core'
        else:
            self.turn('memory_read', text, check)
        if entry['steps'][0]['name'] == 'filing':
            return ('It sounded worth keeping, and I save such things by myself. Say "undo that" if you do not want it, '
                    'or "stop saving automatically".'), 'core'
        reason = next((f" I chose that one because {step['reason']}." for step in entry['steps'] if step.get('reason')), '')
        reason = next((f" You taught me the routine {quoted(step['routine'])}." for step in entry['steps'] if step.get('routine')), '') + reason
        day = '' if self.now - entry['at'] < 3600 else f"{when.say(entry['at'], self.now)[0].upper()}{when.say(entry['at'], self.now)[1:]} "
        return f"{'Because' if not day else day + 'I did it because'} you said: {quoted(entry['asked'])}.{reason}", 'core'

    def did(self, day, text, check):
        turn = self.turn('memory_read', text, check)
        since, until, name = self.day(day)
        rows = [row for row in self.history(turn, since=since, until=until, limit=100) if not row['undone']]
        if not rows:
            return f'My diary has nothing for {name}.', 'core'
        said = [f"{when.say_clock(row['at'])}, {self.named_routine(row)}{joined([self.told(step) for step in row['steps']])}" for row in reversed(rows)]
        return f"{name.capitalize()} I did this: {joined(said, 8)}.", 'core'

    @staticmethod
    def named_routine(entry):
        return next((f"{quoted(step['routine'])}: " for step in entry['steps'] if step.get('routine')), '')

    def day(self, word):
        """(start, end, name) of a day in the past."""
        today = datetime.date.fromtimestamp(self.now)
        back = 0 if word in ('', 'today', 'this morning', 'just now', 'so far') else 1 if word in ('yesterday', 'last night') else \
            (today.weekday() - abilities.retention.DAYS[word]) % 7 or 7
        start = datetime.datetime.combine(today - datetime.timedelta(days=back), datetime.time())
        return start.timestamp(), (start + datetime.timedelta(days=1)).timestamp(), {0: 'today', 1: 'yesterday'}.get(back, 'on ' + word.capitalize())

    def again(self, day, text, check):
        if not day:
            entries = [row for row in self.done[-1:] if row['steps'][0]['name'] != 'filing']
            if not entries:
                return None
            self.turn('memory_read', text, check)
        else:
            turn = self.turn('memory_read', text, check)
            since, until, name = self.day(day)
            entries = [row for row in reversed(self.history(turn, since=since, until=until, limit=100)) if not row['undone']]
        words = [step['words'] for row in entries for step in row['steps'] if step['words']]
        steps = [step for step in (plan(order, self.now) for order in dict.fromkeys(words)) if step]
        steps = [step for found in steps for step in found]
        if not steps:
            return (f'My diary has nothing for {name} that I can repeat.' if day else 'I cannot repeat that by myself. Tell me again what to do.'), 'core'
        if not day:
            return self.do(steps, text, check, [])
        if len(steps) > MOST:
            return f"{name.capitalize()} I did {len(steps)} things: {joined([step.words for step in steps])}. Tell me which ones to do again.", 'core'
        return self.ask(steps, text, f"{name.capitalize()} you had me do this: {self.named(steps)}. Should I do it again?")

    def ask(self, steps, asked, question):
        self.waiting = {'at': self.now, 'steps': steps, 'asked': asked}
        return question, 'core'

    def proof(self, what, text, check):
        kinds = {'reminder': ('reminder',), 'alarm': ('reminder',), 'task': ('task add', 'task done'), 'note': ('note', 'filing'),
                 'volume': ('volume',), 'app': ('open', 'search'), 'routine': ('routine',)}.get(what)
        entry = next((row for row in reversed(self.done) if not kinds or any(step['name'] in kinds for step in row['steps'])), None)
        if entry is None or not what and entry is not self.done[-1]:
            if what not in ('reminder', 'alarm'):
                return None
            turn = self.turn('reminders', text, check)
            return 'I set none in this conversation. ' + reminders.run(reminders.Request('list'), turn.person, now=self.now, state={}, **turn.store), 'core'
        steps = [step for step in entry['steps'] if not kinds or step['name'] in kinds]
        if steps[0]['name'] == 'filing':
            saved = self.brain.librarian.saved
            return (f'Yes. It is in {saved[-1][1]}.' if saved else 'I cannot check that note any more.'), 'core'
        seen = []
        for step in steps:
            ability = ABILITIES[step['name']]
            seen.append(ability.prove(self.turn(ability.actions[0], text, check), step['undo']))
        good = [row[0] for row in seen]
        start = 'No' if False in good else 'Yes, I looked again' if all(good) else 'I am not sure'
        return f"{start}: {joined([row[1] for row in seen])}.", 'core'

    def clear_diary(self, text, check):
        turn = self.turn('memory_forget', text, check)
        count = diary.clear(turn.person, db_path=self.brain.db_path)
        self.done = []
        return f'My diary is empty now. I removed {count} entr{"y" if count == 1 else "ies"}. Your tasks, reminders and notes are unchanged.', 'core'

    # Unusual wording

    def order(self, text):
        """True for "add ... to ... tasks": an order LYA may not understand, but certainly no news about the owner."""
        said = clean(' '.join(text.replace('’', "'").split()))
        return bool(re.match(abilities.ORDER, said, re.I) and TOPIC.search(said))

    def unclear(self, text):
        """True when the chat model may help to turn this sentence into orders from the list."""
        order = (asked(text) or ('', text))[1]
        return (len(text) <= LONGEST and bool(TOPIC.search(order)) and not RISKY.search(order.replace('’', "'"))
                and len(order.split()) >= 4 and not OWN_RULES.match(text))

    def partly(self, steps, left, text, check, stages):
        """Some parts are orders LYA knows and some are not. Say so, instead of doing half of it silently."""
        if self.far(steps) and self.reach is None:
            return self.without_hands(steps, text, check, stages, left)
        if self.brain.may_ask_model(text) and not any(step.name == 'use routine' for step in steps):  # The chat model knows no routines.
            from brain.workflow import ModelUnavailable
            try:
                found = self.translate(text, check, stages)
            except ModelUnavailable:
                found = None
            if found:
                return found
        cannot = f"I cannot do this part yet: {joined([quoted(part) for part in left])}."
        return self.ask(steps, text, f"{cannot} I can do this: {self.named(steps)}. Should I do that?")

    def translate(self, text, check, stages):
        """Let the chat model rewrite the owner's words as orders. Return an answer, or None to talk normally."""
        text = (asked(text) or ('', text))[1]  # The story around it stays here.
        orders = '\n'.join(example for ability in ABILITIES.values() for example in ability.examples)
        answer = self.brain.ask_public_model([{'role': 'system', 'content': PROMPT + orders}, {'role': 'user', 'content': text}])
        check()
        stages.append('plan_model')
        steps = self.read(answer, text)
        if not steps:
            return None
        if (not any(ABILITIES[step.name].changes and not looks(step) for step in steps)
                or self.far(steps) and self.reach is None):
            return self.do(steps, text, check, stages)
        return self.ask(steps, text, f"I understood: {self.named(steps)}. Should I do it?")

    def read(self, answer, text):
        """Accept the model's lines only if the rules know every one and the words are the owner's."""
        if not isinstance(answer, str) or len(answer) > 1200:
            return None
        lines = [re.sub(r'^(?:[-*•]|\d{1,2}[.)])\s*', '', line.strip()).strip('`') for line in answer.splitlines() if line.strip()]
        steps = []
        for line in lines[:MOST + 1]:
            found = plan(line, self.now)
            if not found or not own_words(line, text):
                return None
            if not steps and re.search(r'\b(?:it|that)\b', line, re.I) and not re.search(r'\b(?:it|that|this|them)\b', text, re.I):
                return None  # Nobody said what "it" is.
            steps += found
        if not 0 < len(steps) <= MOST or max(Counter(step.words.casefold() for step in steps).values()) > TWICE:
            return None
        days = DAY_WORD.findall(text)
        if any(step.name == 'reminder' for step in steps) and any(day.casefold() not in answer.casefold() for day in days):
            return None  # "At 9 tomorrow" must not become "at 9".
        return steps


PROMPT = """You turn one request into orders for a laptop assistant.
Write one order on each line, in the order the person asked, at most 5 lines. Use only the forms below.
Replace WORDS and TIME with words copied from the request. Never add a name, topic or time that is not in the request.
If the person only talks, asks for knowledge or for advice that is not about their own tasks, exams or projects, or wants anything that these forms cannot do, write only NONE.
Write no other text.
FORMS:
"""
FORM_WORDS = frozenset('open chrome youtube calculator notepad file explorer search for volume up down mute show my tasks task mark as done add to remind me about it '
                       'cancel move reminder reminders what are is the left today do i have pick most urgent there anything how many time and remember that a an at on in of '
                       'should first which prioritise give daily summary make plan exam project far am with days until'.split())


def looks(step):
    return step.name == 'reminder' and step.args['request'].action == 'list'


def own_words(line, text):
    """True when every word that is not part of an order's form comes from the owner."""
    def normal(words):
        return {about_me.stem(str(when.NUMBERS.get(word, word))) for word in about_me.words(re.sub(r'(\d)([ap]m)\b', r'\1 \2', words, flags=re.I))}
    said = normal(text)
    if re.search(r'\b(?:evening|afternoon|night|tonight|noon)\b', text, re.I):
        said |= normal('pm')
    if re.search(r'\bmorning\b', text, re.I):
        said |= normal('am')
    return not normal(line) - said - normal(' '.join(FORM_WORDS))
