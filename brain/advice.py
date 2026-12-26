"""Advice: what to do first, a summary of the day, and plans for exams and projects.

Everything here is worked out on the laptop from saved tasks, reminders and dates. No model
chooses, and every reason names the saved thing it comes from. A plan is only shown at first;
it becomes tasks after the owner says yes, and "undo that" takes all of it back.
"""
from dataclasses import dataclass, replace
import datetime
import re

from brain import abilities, day_plan, filing, notes, retention, spoken_memory, tasks
from brain.abilities import ABILITIES, JOB, OPEN, Ability, Outcome, Step, joined, named_day, quoted, stems
from skills import when

FARTHEST = 200      # Days ahead. A plan for later than this would only be a guess.
JOBS = 10           # The most tasks in one plan, so that all of them can be said before the yes.
PARTS = 40          # Chapters or parts in one plan.
EVENING = 18        # From this hour a plan starts tomorrow, and the summary also looks at tomorrow.

# ---------------------------------------------------------- words

WORK = r"(?:projects?|assignments?|thesis|dissertation|reports?|essays?|homework|(?:research|term|seminar|conference) papers?)"
EXAM = (r"(?:exams?|examinations?|tests?|quiz(?:zes)?|viva|interviews?|presentations?|finals?(?! (?:year|sem\w*|exam\w*|tests?|presentations?|round|version|draft|" + WORK + r")\b)|"
        r"mid-?terms?|midsems?|practicals?|assessments?|seminars?(?! papers?)|competitions?|contests?|olympiads?|hackathons?)")
KIND = re.compile(rf"\b(?:{EXAM}|{WORK})\b", re.I)
IS_EXAM = re.compile(rf"\b{EXAM}\b", re.I)
WHOSE = r"(?:(?:my|the|our|this|that)(?: (?:next|coming|upcoming))? |(?:next|coming|upcoming) )"
SUBJECT = (rf"\b{WHOSE}?(?P<about>(?:(?!(?:for|about|on|in|with|that|if|and|or|to|of|which|when|at|the|my|our|this|is|an?|next|coming|upcoming)\b)[\w'&+/-]+ ){{0,4}}?"
           rf"(?:{EXAM}|{WORK}))\b(?: (?:submission|deadline)\b)?")
OWN = SUBJECT.replace(WHOSE + '?', WHOSE)

DO = r"(?:do|start(?: with| on)?|begin(?: with)?|work on|focus on|concentrate on|tackle|finish|complete|study|handle|get done|pick(?: up)?)"
WHEN = (r"(?: (?:first(?: thing)?|next|now|right now|today|tonight|this (?:morning|afternoon|evening)|then|at first|"
        r"before (?:breakfast|lunch|dinner|school|college|class|work|bed|noon|i (?:leave|sleep|go to bed|go to sleep|go out)|(?:the|my) (?:\w+ )?(?:meeting|class|call))))")
MUST = r"(?:(?:should|must|shall|do) (?:i|we)(?: (?:need|have) to)?|(?:i|we) (?:should|must|shall|have to|need to))"
TASK_FIRST = [re.compile(pattern, re.I) for pattern in (
    rf"(?:which|what) (?:one )?of my (?:saved |open |pending )?tasks {MUST} {DO}{WHEN}*",
    rf"(?:tell me |show me )?(?:the )?next (?:one|task) (?:that )?i (?:should|need to) {DO}{WHEN}*",
    rf"(?:which|what)(?: (?:one|{JOB}|job))?(?: of (?:my|the|these) {OPEN}{JOB})? {MUST} {DO}{WHEN}*(?: and why)?",
    rf"(?:(?:what|which)(?:'s| is)?|{abilities.SHOW}|find(?: me)?) (?:the |my )?(?:first|next|best) (?:{JOB}|one)(?: (?:to {DO}|i should {DO}|for me)|{WHEN})*(?: and why)?",
    rf"(?:which|what) (?:{JOB}|job|work|one|thing)?(?: ?(?:has|is|comes with))?(?: the)? (?:earliest|nearest|closest|next|soonest) (?:due date|deadline)", r"what(?:'s| is) due (?:next|first)",
    rf"(?:which|what)(?: (?:one|{JOB}|job)) to {DO}{WHEN}*",
    rf"(?:suggest|recommend|choose|pick|decide)(?: me)? (?:a|an|my next|the next|the first|one|which) {JOB}(?: (?:to {DO}|i should {DO}|for me)|{WHEN})*")]
FIRST = [re.compile(pattern, re.I) for pattern in (
    r"what(?:'s| is) (?:the |my )?next (?:logical )?(?:step|task|thing) (?:i haven't (?:taken|done)|that(?:'s| is) still pending(?: and needs action)?)",
    rf"what(?: (?:work|thing|things))? {MUST} (?:do{WHEN}|(?!do\b){DO}{WHEN}?){WHEN}*(?: and why)?",
    rf"what to (?:do{WHEN}|(?!do\b){DO}{WHEN}?){WHEN}*(?: and why)?",
    rf"what(?:'s| is)? (?:the )?(?:first|next|best) thing(?: (?:to do|for me to do|i (?:should|must|have to|need to) do)|{WHEN})+(?: and why)?",
    rf"where {MUST} (?:start|begin){WHEN}*(?: and why)?", rf"what(?:'s| is) (?:next|first) (?:for me|on my list|to do){WHEN}*", r"what (?:next|now)",
    rf"what (?:would|do) you (?:suggest|recommend|advise)(?: (?:that )?i(?: should)? {DO}{WHEN}*|{WHEN}+)", rf"what would you do first{WHEN}*",
    rf"(?:suggest|recommend|decide|(?:help me (?:to )?)?(?:pick|choose|decide|find))(?: me)? (?:what (?:to|i should) {DO}|something to (?:do|work on)|the (?:first|next) thing to do){WHEN}*",
    rf"what(?:'s| is) the most (?:urgent|important) (?:thing|one|job|work)(?: (?:to do|for me|(?:that )?i (?:have to do|need to do|must do|should do|haven't done|have not done|have)|yet)|{WHEN})*")]
ALL = [re.compile(pattern, re.I) for pattern in (
    rf"(?:prioriti[sz]e|sort|order|rank|arrange)(?: out)? (?:all )?(?:my|the|these|our) {OPEN}{JOB}(?: (?:in order|by (?:priority|importance|urgency|deadline|due date|date)|for (?:me|today)|today|in (?:the )?(?:right|best) order))*",
    rf"(?:in )?(?:what|which)(?:'s| is)?(?: (?:the|a))?(?: (?:best|right|good))? order(?: {MUST})?(?: (?:for|to))?(?: {DO})?(?: (?:my|the|these|all))+ {OPEN}{JOB}(?: in)?{WHEN}*",
    rf"(?:what|which)(?:'s| is| are) my (?:top |main |biggest )?priorit(?:y|ies){WHEN}*", rf"put (?:my|the|these) {OPEN}{JOB} in (?:the )?(?:right |best )?order")]
TOP = re.compile(rf"(?:{abilities.SHOW} |just )*(?:what(?:'s| is| are) )?(?:my|the|today's) top (?P<n>\d|two|three|four|five|six)(?: (?:things|{JOB}|jobs|priorities|items))?"
                 rf"(?: (?:(?:that )?i (?:should|must|need to|have to) (?:do|finish)|to do|for me|for today|right now|now|today))*", re.I)
# Choosing only reads. So any short request to choose among the owner's own tasks counts, whatever its exact words are.
CHOOSE = re.compile(rf"(?=(?:what|which|out of|from|of|among|find|help me|suggest|recommend|pick|choose|decide|{abilities.SHOW})\b)(?=.*\b{JOB}\b)(?=.*\b(?:i|my|me|i've)\b)"
                    r"(?=.*\b(?:first|next|priorit\w+|important|urgent|start with|begin with|order|earliest|focus on|begin|start)\b).{1,110}", re.I)
WHICH_ONE = re.compile(rf"(?:i(?:'m| am) (?:stuck|lost|not sure|confused|free)|i (?:don't|do not) know|so|now),? (?:and )?(?:which|what) {JOB} (?:should i|to) {DO}{WHEN}*", re.I)
NOT_CHOOSE = re.compile(r"\b(?:add|mark\w*|remind\w*|delete\w*|remove\w*|rename|move|how|you|finish(?:ed|ing)|after|before|done|weeks?|months?|tomorrow|yesterday|if|because|when|"
                        r"project|exam|email|note|note?s|people|someone)\b", re.I)
CLEAR = re.compile(rf"\b(?:today|tonight|this (?:morning|afternoon|evening)|{JOB}|my list|priorit\w+)\b", re.I)  # Certainly about the owner's own day.
AMOUNT = r"(?P<n>\d{1,3}|an?|half an|" + '|'.join(word for word, value in when.NUMBERS.items() if 1 <= value <= 60) + ")"
FREE = re.compile(rf"(?:i(?:'ve| have)(?: got)? |with |in |for )(?:about |only |just |around )?{AMOUNT} (?:free |spare )?(?P<unit>hours?|hrs?|minutes?|mins?)"
                  rf"(?: (?:free|spare|left|now|today|to spare))*(?:[,;.]| -)? (?:so )?what (?:should|can|could|shall) i {DO}{WHEN}*", re.I)
FREE_LAST = re.compile(rf"what (?:should|can|could|shall) i (?:do|finish|get done|complete) (?:in|with) (?:the next |my |about |only )?{AMOUNT} (?:free |spare )?"
                       rf"(?P<unit>hours?|hrs?|minutes?|mins?){WHEN}*", re.I)

SUM = r"(?:summary|briefing|brief|overview|round-?up|run-?down|snapshot|outline|highlights|update|recap)"
MY_DAY = r"(?:my day|today|the day|this morning|my morning)"
MY_LIST = rf"(?:(?:my|today's) (?:{OPEN}{JOB}|schedule|plans?|agenda|reminders)(?: (?:for )?(?:today|the day))?)"
GET = r"(?:just )?(?:(?:give|read|tell|show|start|get|run|play|send|do|pull up|bring up|let me have|i (?:want|need)|what(?:'s| is))(?: me)? )?(?:(?:my|the|a|an|your|today's) )?"
BRIEF = [re.compile(pattern, re.I) for pattern in (
    rf"{GET}(?:quick |short |one[- ]minute )?(?:look at|overview of|recap of) my (?:tasks|to[- ]?dos|schedule|agenda)",
    r"(?:(?:show me|tell me|see) )?what(?:'s| is) (?:next today|the plan for (?:this morning|the morning hours))",
    r"what(?:'s| is) (?:the |my )?(?:morning|daily) highlights?(?: for me)?",
    rf"{GET}(?:quick |short )?(?:(?:morning|daily|day|evening|today's) ){{1,2}}{SUM}(?: (?:for|of) (?:me|today|the day))?(?: now)?", rf"{GET}(?:quick |short )?{SUM} (?:of|for|on|about) (?:{MY_DAY}|{MY_LIST})", rf"(?:{abilities.SHOW} )?today's {SUM}",
    rf"(?:sum up|summari[sz]e) (?:everything|all|what)(?: (?:that )?i (?:need|have) to do| i have| (?:my|the) {JOB})(?: (?:for )?today)",
    rf"brief me(?: (?:on|about|for) {MY_DAY})?(?: (?:now|today|this morning))?", rf"(?:sum up|summari[sz]e|run through|walk me through|take me through|start) {MY_DAY}",
    rf"(?:sum up|summari[sz]e) (?:my |the )?(?:schedule|agenda|plans?|{JOB}|reminders)(?: (?:for|of|on))? (?:today|the day)",
    r"what(?:'s| is) on (?:my|the) (?:calendar|schedule|agenda|list) (?:for )?(?:today|the day|this morning)",
    r"what(?:'s| is) (?:the|my|our) (?:plan|programme|program) (?:for )?(?:today|the day|this morning)",
    r"(?:(?:say|tell me) )?what (?:do i (?:need|have) to|should i|must i|i (?:should|must|need to|have to)) know (?:for |about )?(?:today|this morning)")]

STUDY = r"(?:prepare(?: me)?|study|revise|get (?:me )?ready|practi[sc]e)"
KINDS_OF_PLAN = (r"(?:(?:new|good|simple|quick|proper|detailed|daily|weekly|better|full|clear|small|day[- ]by[- ]day|step[- ]by[- ]step|(?:\d+|two|three|four|five|six|seven|ten)[- ]days?|"
                 r"study|studying|revision|work|working|preparation|prep|exam|project) )*(?:time ?table|time ?line|plan|schedule|routine|breakdown|roadmap)(?: out)?"
                 r"(?: with (?:clear |daily |small |all )?(?:tasks|steps|deadlines|dates|milestones|goals)(?: and (?:clear |daily )?(?:tasks|steps|deadlines|dates|milestones|goals))?)? ")
STUDY_TIME = (r"(?:(?:study|studying|revision|review|preparation|prep|work|working|project|weekly|daily) )*"
              r"(?:days?|hours?|time|sessions?|schedule|week|routine|plan|studies|revision|review|preparation|work)")
MAKE = (r"(?:(?:make|create|build|write|prepare|suggest|give|draw up|work out|set up|set|do|get|generate|organi[sz]e|design|develop|plan out|plan|put together|come up with)(?: me| us)? |i (?:want|need) )?"
        r"(?:an? |the |my |our )?" + KINDS_OF_PLAN)
IT = r"(?:it|that|this)"
# Nothing is saved without a yes. So any short order for a plan of the owner's own exam or project counts too.
WANTS_PLAN = re.compile(rf"(?=(?:help me|i (?:want|need)|make|create|build|write|draft|prepare|give|draw up|work out|set|do|get|generate|organi[sz]e|design|develop|arrange|put together|come up with|plan|schedule)\b)"
                        rf"(?=.*\b(?:time ?table|time ?line|plan|schedule|routine|roadmap|weeks?|days?|hours?|sessions?|block) (?:(?:of|for) (?:\w+ ){{1,2}})?(?:for|on|to|of|with|covering)\b)(?P<before>.{{1,60}}?) ?{OWN}(?P<rest>.*)", re.I)
NOT_WANTED = re.compile(r"\b(?:how|if|when|why|unless|not|don't|remind\w*|tasks?|email|message|send|money|budget|teacher|boss|friend|story|poem)\b", re.I)
PLAN = [re.compile(pattern + r"(?P<rest>.*)", re.I) for pattern in (
    rf"{MAKE}(?:for|to (?:{STUDY}|finish|complete)(?: for)?|on|about)(?: (?:preparing|studying|revising|finishing|completing)(?: for)?)? {SUBJECT}", rf"(?:re-?)?plan(?: out)?(?: for)? {SUBJECT}", rf"{STUDY} for {OWN}",
    rf"(?:help me (?:to )?)?(?:organi[sz]e|schedule|plan(?: out)?|arrange|sort out) (?:my |the |our )?{STUDY_TIME} (?:for|on) {SUBJECT}",
    rf"(?:help me (?:to )?)?(?:break(?: down| up)?|split(?: up)?|divide) {OWN}(?: down| up)? (?:in|into|to) (?:(?:smaller|small|simple|daily|weekly|clear) )?(?:steps|tasks|parts|pieces)",
    rf"map out (?:a |my |the )?(?:study )?plan for {SUBJECT}",
    rf"plan how (?:to|i (?:should|can)) (?:{STUDY}|finish|complete)(?: for)? {OWN}",
    rf"help me (?:to )?(?:plan|prepare|study|revise|get ready)(?: for)? {OWN}", rf"how (?:should|do|can|could|shall) i (?:plan|{STUDY})(?: for)? {OWN}")]
# "A study plan for biology" is meant for LYA only when an exam in biology is saved. Otherwise the chat model answers.
PLAN_MAYBE = re.compile(rf"(?=.*\b(?:study|revision|exam|time ?table))(?:{MAKE}for|{STUDY} for) (?:my |the )?(?P<about>(?!(?:learning|how|this|that|it|an?|the|next|last|today|tonight|tomorrow|me|us|week|every|each)\b)[a-z]+(?: [a-z]+)?)", re.I)
PLAN_IT = re.compile(rf"(?:{MAKE}(?:for|on|about) {IT}|(?:re-?)?plan (?:for )?{IT}|{STUDY} for {IT}|make(?: me)? (?:a|the) (?:study )?plan)", re.I)
OF_IT = r"(?: (?:plan|preparations?|revision|studies))?"
PROGRESS = [re.compile(pattern, re.I) for pattern in (
    r"(?:how much progress (?:have i|have we) made (?:on|with|in)|how far have i (?:got|gotten) with|"
    r"what stage am i at with) (?:my |the )?(?P<about>[\w-]+(?: [\w-]+){0,7})",
    rf"what percentage of {OWN}{OF_IT} have i (?:actually |already )?(?:finished|completed|done)",
    rf"how far (?:am i|are we|along am i|have i (?:got|come|gotten))(?: (?:with|on|in|along with))? {OWN}{OF_IT}", rf"how(?:'s| is| are) {OWN}{OF_IT} (?:going|coming along|coming)",
    rf"(?:am i|are we) (?:still )?(?:on track|on time|ready|late|behind)(?: (?:for|with|on))? {OWN}{OF_IT}",
    rf"(?:how much|what percent(?:age)?|how many (?:{JOB}|parts))(?: of)? {OWN}{OF_IT} (?:is|are|have i|did i) (?:still )?(?:done|left|finished?|complete[d]?|open|do)(?: (?:so far|now|yet))?",
    rf"how (?:far|close|near) (?:am i|are we)\b.{{0,40}}? {OWN}.{{0,20}}", rf"what(?:'s| is) (?:the |my )?(?:current )?progress (?:on|with|of|in|for) {OWN}{OF_IT}",
    rf"how much(?: of)? {OWN}{OF_IT} (?:have|did) i (?:actually |really |already )?(?:do|done|finish(?:ed)?|buil[dt]|written|write|completed?|stud(?:y|ied)|cover(?:ed)?|revised?)(?: (?:so far|already|yet))?",
    rf"how much (?:work |is |more )*(?:left|to do)(?: (?:for|in|on|of))? {OWN}{OF_IT}", rf"what(?:'s| is) (?:still )?left (?:to (?:do|study|finish) )?(?:for|in|on|of) {OWN}{OF_IT}")]
# Any short question about how much of the owner's own work is done. Without a saved date or task the chat model answers.
HOW_FAR = re.compile(rf"(?:how (?:far|much(?! (?:money|cash|space|storage|budget|paper))|many (?:parts|chapters|units|topics|steps|{JOB}))|what (?:percent(?:age)?|part|stage|parts)|"
                     r"which (?:parts?|chapters?|units?|topics?)|is|are|am i|are we|have i)\b"
                     r"(?=.*\b(?:left|done|finish(?:ed|ing)?|complete[d]?|half ?way|on track|behind|ahead|remaining|ready|at|come|gone|gotten|far away)\b)"
                     rf".{{0,60}}? ?{OWN}.{{0,30}}", re.I)
COUNTDOWN = re.compile(rf"how (?:many (?:more )?days|much time|long)(?: (?:do i have|have i got|is it|is|are there|are|is there))?(?: (?:left|remaining|still))*"
                       rf"(?: (?:do i have|have i got))?(?: (?:until|till|to|before|for))?(?: (?:the )?(?:final )?(?:submission|deadline|due date|date|day) (?:of|for))?(?: i (?:(?:have to|must|need to|should) )?(?:submit|hand in|finish|take|write|give|sit))? {OWN}", re.I)

WHY = re.compile(r"(?:and |but |so )?why(?: (?:is |do |should i |does )?(?:that|this|it|so|first|not .+)(?: (?:one|first|come first|go first|the first|so important|important))*)?|"
                 r"how (?:do|did) you (?:know|decide|choose|pick)(?: (?:that|this|it))?|are you sure(?: about (?:that|it))?", re.I)
NEXT = re.compile(r"(?:(?:and|ok(?:ay)?|then|so) )*(?:(?:what(?:'s| is| comes| about| should i do| do i do| do)? )?(?:after (?:that|this|it)|next|then|else)|what else (?:should i do|is there)|"
                  r"something else|another one|the next one|not (?:that|this)(?: one| now)?|(?:i )?(?:can'?t|cannot|can not|don'?t want to|do not want to)(?: do)? (?:that|it|this)(?: one)?"
                  r"(?: (?:now|today|right now|yet|at the moment))*)", re.I)
# "My laptop is not starting" - "What should I do first?" asks about the laptop, not about the task list.
TROUBLE = re.compile(r"\b(?:errors?|crash\w*|broken?|broke|burn\w*|not (?:\w+ )?(?:work|start|turn|open|charg|respond|load|connect|boot)\w*|won'?t|doesn'?t|didn'?t|isn'?t|can'?t|cannot|stuck|"
                     r"problems?|issues?|fail\w*|lost|stolen|missing|hurts?|pain|sick|fever|bleeding|fire|smoke|spill\w*|fell|fight|angry|sad|scared|worried|help|virus|hacked)\b", re.I)
ASKS = re.compile(r"\?\s*$|^(?:what|which|who|where|when|why|how|is|are|can|could|do|does|did|should|would|will|explain|tell me)\b", re.I)


# ---------------------------------------------------------- what comes first

@dataclass(frozen=True)
class Choice:
    what: str            # "finish the lab report by Monday"
    why: str = ''        # The true reason, or '' when nothing saved gives one.
    day: datetime.date | None = None
    task: int = 0
    source: str = ''     # The saved sentence behind it, when that is not the task itself.
    subject: str = ''    # The exam this is about, when a plan for it could help.
    minutes: int = 0
    late: bool = False   # Its own day has passed, not only the day of a task that waits for it.


@dataclass(frozen=True)
class Advised:
    """What LYA suggested last, so that "why" and "and after that" can follow."""
    at: float
    choices: tuple
    number: int = 0


def title(text):
    """(words, minutes, high) of a task such as "[20m] [high] buy wire"."""
    match = day_plan.ESTIMATE.match(text)
    return (match[4], day_plan.minutes(match[1], match[2]), bool(match[3])) if match else (text, 0, False)


def subject_of(text):
    """The exam or work a saved sentence is about: "physics exam" in "My physics exam is on 14 January"."""
    match = re.search(SUBJECT, text, re.I)
    return match['about'] if match else ''


def key(about):
    """The words that tell one exam or project from another."""
    return stems(KIND.sub(' ', about))


def family(text):
    """"exam" for an exam, a test or a quiz, and the word itself for a viva or an interview."""
    match = IS_EXAM.search(text)
    word = match[0].casefold() if match else ''
    return 'exam' if re.match(r'exam|test|quiz|final|mid|assess', word) else word.rstrip('s')


def is_about(text, about):
    wanted = key(about) or (set() if IS_EXAM.search(about) else stems(about))  # "My project" has only its kind as a name.
    return (not IS_EXAM.search(about) or family(text) == family(about)) and wanted <= stems(text)


def belongs(text, about):
    """Like is_about, but a task for the maths exam does not belong to "my exam" when that is another one."""
    return is_about(text, about) and bool(key(about) or not key(subject_of(text)))


WAITS = re.compile(r"\b(?:after|once|when|needs?|waiting for|depends on)\s+(?P<other>.+)", re.I)
BEFORE = re.compile(r"\bbefore\s+(?P<other>.+)", re.I)


def waiting_for(rows):
    """{task: the open tasks that have to come before it}, only where the owner's own words say so."""
    known, found = {row['id']: stems(row['text']) for row in rows}, {}
    for row in rows:
        for pattern, comes_first in ((WAITS, False), (BEFORE, True)):
            match = pattern.search(row['text'])
            wanted = stems(match['other']) if match else set()
            for other in rows if wanted else ():
                own = known[other['id']]
                if other['id'] != row['id'] and own and (own <= wanted or wanted <= own):
                    late, early = (other, row) if comes_first else (row, other)
                    found.setdefault(late['id'], set()).add(early['id'])
    return found


def in_order(turn):
    """Everything that could be done now, best first. Each reason is a saved fact."""
    today, rows = turn.today, abilities.ranked(turn)
    dates = abilities.saved_dates(turn)
    texts, days, why = {}, {}, {}
    for day, task, reason in rows:
        texts[task['id']], days[task['id']], why[task['id']] = title(task['text']), day, reason
        if not day and texts[task['id']][2]:
            why[task['id']] = 'you marked it high'
    own, blocked = dict(days), waiting_for([task for _, task, _ in rows])
    for _ in rows:  # A task takes over the date of what waits for it.
        for late, early in blocked.items():
            for number in early:
                if days[late] and (days[number] is None or days[late] < days[number]):
                    days[number] = days[late]
                    why[number] = f"{quoted(texts[late][0])} has to wait for it, and {why[late]}"
    found = []
    for _, task, _ in rows:
        words, minutes, high = texts[task['id']]
        found.append(((days[task['id']] or datetime.date.max, not high, 1, task['created'], task['id']),
                      Choice(words, why[task['id']], days[task['id']], task['id'], minutes=minutes, late=bool(own[task['id']]) and own[task['id']] < today)))
    for row in abilities.reminders.rows(turn.person, **turn.store):
        if row['due'] <= turn.now and not any(stems(row['text']) <= stems(task['text']) for _, task, _ in rows):
            found.append(((datetime.date.min, False, 0, row['due'], 0), Choice(row['text'], 'its reminder is waiting for you now', today)))
    for day, text in dates:
        about = subject_of(text)
        if about and IS_EXAM.search(about) and not any(belongs(task['text'], about) for _, task, _ in rows):
            ready = max(today, day - datetime.timedelta(days=1))  # It has to be learned before the day itself.
            found.append(((ready, False, 0, 0, 0), Choice(f'prepare for your {about}', f'it is {named_day(day, today)}, and none of your tasks is about it',
                                                          day, source=text, subject=about)))
    left, order = sorted(found, key=lambda row: row[0]), []
    while left:  # Nothing comes before the thing it waits for. A circle is broken at its oldest task.
        open_now = {choice.task for _, choice in left if choice.task}
        number = next((at for at, (_, choice) in enumerate(left) if not blocked.get(choice.task, set()) & open_now), 0)
        order.append(left.pop(number)[1])
    return order


def find_first(words, now, before):
    for pattern in (FREE, FREE_LAST):
        if match := pattern.fullmatch(words):
            word = match['n'].casefold()
            count = 0.5 if word == 'half an' else 1 if word in ('a', 'an') else int(when.NUMBERS.get(word, word))
            return {'minutes': int(count * (60 if match['unit'][0] in 'hH' else 1))}
    if any(pattern.fullmatch(words) for pattern in ALL):
        return {'all': True}
    if match := TOP.fullmatch(words):
        return {'all': True, 'top': int(when.NUMBERS.get(match['n'].casefold(), match['n']))}
    if any(pattern.fullmatch(words) for pattern in TASK_FIRST) and re.search(rf"\b(?:{JOB}|job|which|due|deadline|one)\b", words, re.I):
        return {'tasks': True}
    if WHICH_ONE.fullmatch(words):
        return {'tasks': True}
    if CHOOSE.fullmatch(words) and not NOT_CHOOSE.search(words):
        return {'all': True} if re.search(r'\border\b', words, re.I) else {'tasks': True}
    return {'open': not CLEAR.search(words)} if any(pattern.fullmatch(words) for pattern in FIRST) else None


def later_today(turn):
    """The next reminder of today, said once so that the advice cannot hide it."""
    row = next((row for row in sorted(abilities.on_day(turn, turn.today), key=lambda row: row['due'])
                if turn.now < row['due'] and datetime.date.fromtimestamp(row['due']) == turn.today), None)
    return f" Later today: {row['text']} at {when.say_clock(row['due'])}." if row else ''


def because(choice):
    return f'{choice.what}, because {choice.why}' if choice.why else choice.what


def in_brackets(choice):
    return f'{choice.what} ({choice.why})' if choice.why else choice.what


def run_first(turn, step):
    choices = in_order(turn)
    if step.args.get('tasks') or step.args.get('all'):
        choices = [choice for choice in choices if choice.task]
        if not choices:
            return Outcome('You have no open tasks.')
    if not choices:
        return Outcome('You have no open tasks and no exam or deadline saved, so nothing has to come first.' + later_today(turn))
    if step.args.get('all'):
        return Outcome(all_in_order(turn, choices, step.args.get('top', 0)))
    free, note = step.args.get('minutes', 0), ''
    if free:
        fitting = [replace(choice, why=f'it fits: you wrote that it takes {choice.minutes} minutes' + (f', and {choice.why}' if choice.why else ''))
                   for choice in choices if 0 < choice.minutes <= free]
        if fitting:
            choices = fitting + [choice for choice in choices if choice.task not in {fit.task for fit in fitting}]
        else:
            note = (' None of your tasks says that it fits into that time.' if any(choice.minutes for choice in choices) else
                    ' Your tasks do not say how long they take, so start and see how far you get.')
    first = choices[0]
    said = f'First: {because(first)}.' if first.why else guess(choices)
    if len(choices) > 1 and first.why:
        said += f' After that: {in_brackets(choices[1])}.'
    said += note + later_today(turn)
    remember(turn, choices, 0)
    if first.subject and step is turn.last:
        plan = Step('plan', f'make a plan for my {first.subject}', dict(about=first.subject, day=first.day, parts=None))
        question, _ = turn.brain.core.ask([plan], plan.words, f' Should I make a plan for your {first.subject}?')
        said += question
    return Outcome(said)


def guess(choices):
    first, count = choices[0], len(choices)
    if count == 1:
        return f'You have only one open task: {first.what}.'
    return f'None of your {count} tasks has a date, so this is only a guess: {first.what}, because it has waited longest.'


def all_in_order(turn, choices, top=0):
    if 0 < top < len(choices):
        choices, more = choices[:top], len(choices) - top
        remember(turn, choices, 0)
        return f"Your top {top}: {joined([in_brackets(choice) for choice in choices])}. {more} more {'is' if more == 1 else 'are'} open."
    turn.seen.listed, turn.seen.at = [choice.task for choice in choices], turn.now
    remember(turn, choices, 0)
    plain = sum(not choice.why for choice in choices)
    if plain == len(choices):
        rest = '' if plain == 1 else ' None of them has a date, so I put the oldest first.'
    else:
        rest = '' if not plain else ' The last one has no date.' if plain == 1 else f' The last {plain} have no date, so I put the oldest first.'
    return f'In this order: {joined([in_brackets(choice) for choice in choices])}.{rest}'


def remember(turn, choices, number):
    """What "it", "why" and "after that" mean from now on."""
    choice = choices[number]
    turn.notice(re.sub(r'\byour\b', 'my', choice.what) if choice.subject else choice.what, choice.task)
    turn.seen.reason = choice.why
    turn.brain.core.advised = Advised(turn.now, tuple(choices), number)


def follow(advised, text):
    """'explain' or 'following' when these words go on from LYA's advice."""
    said = ' '.join(text.replace('’', "'").split()).strip(' .!?,')
    return 'explain' if WHY.fullmatch(said) else 'following' if NEXT.fullmatch(said) else ''


def explain(advised, today):
    choice, rest = advised.choices[advised.number], advised.choices[advised.number + 1:]
    if not choice.why:
        return ('Because it has waited longest. None of your tasks has a date, so I cannot be sure. Give one a date, and I will use it.' if rest or advised.number else
                'It is the only open task I know of.')
    said = f'Because {choice.why}.' + (f' Your note says: {choice.source}.' if choice.source else '')
    after = next(iter(rest), None)
    if after:
        said += f' Next is {quoted(after.what)}: {after.why}.' if after.why else f' {quoted(after.what)} has no date.'
    return said


# ---------------------------------------------------------- the summary

def find_brief(words, now, before):
    return {} if any(pattern.fullmatch(words) for pattern in BRIEF) else None


def run_brief(turn, step):
    moment = datetime.datetime.fromtimestamp(turn.now)
    greeting = 'Good morning' if 4 <= moment.hour < 12 else 'Good afternoon' if 12 <= moment.hour < EVENING else 'Good evening'
    said, choices, today = [f'{greeting}. It is {moment:%A}, {moment.day} {moment:%B}.'], in_order(turn), turn.today
    calls = [row for row in abilities.on_day(turn, today) if row['due'] <= turn.now or datetime.date.fromtimestamp(row['due']) == today]
    if calls:
        said.append(f"Today: {joined([abilities.reminder_said(row, turn.now) for row in calls])}.")
    choices = [choice for choice in choices if choice.task or choice.subject]  # The waiting reminders have just been said.
    if choices and choices[0].why:
        said.append(f'Start with: {because(choices[0])}.')
        remember(turn, choices, 0)
    late = [choice.what for choice in choices[1:] if choice.late]
    if late:
        said.append(f"Also late: {joined(late)}.")
    count = sum(bool(choice.task) for choice in choices)
    if count:
        said.append(f"You have {count} open task{'s' * (count > 1)}.")
    first = choices[0] if choices else Choice('')
    soon = [f'{text} ({retention.say(day, today)})' for day, text in abilities.saved_dates(turn) if (day - today).days <= 7 and text != first.source]
    if soon:
        said.append(f'Coming up: {joined(soon, 3)}.')
    if moment.hour >= EVENING:
        tomorrow = abilities.on_day(turn, today + datetime.timedelta(days=1))
        if tomorrow:
            said.append(f"Tomorrow: {joined([abilities.reminder_said(row, turn.now) for row in tomorrow])}.")
    return Outcome(' '.join(said if len(said) > 1 else [*said, 'Nothing is saved for today.']))


# ---------------------------------------------------------- dates and parts in the owner's words

MONTHDAY = re.compile(r"\b(?:the )?(?P<n>[12]?\d|3[01])(?:st|nd|rd|th)\b", re.I)
VAGUE = ('festival', 'month')  # "In January" is not a day.


def day_in(text, today):
    """(the day these words name or None, the words without it)."""
    low = text.casefold()
    for kind, pattern in retention.DATES:
        match = pattern.search(low)
        if not match or kind in VAGUE or kind == 'relative' and re.search(r'week|month|year', match[0]) or kind == 'count' and match['unit'] not in ('day', 'week'):
            continue
        try:
            day = retention.resolve(kind, match, today)
        except (ValueError, OverflowError):
            day = None
        if day:
            return day, f'{text[:match.start()]} {text[match.end():]}'
    if match := MONTHDAY.search(text):
        for ahead in range(62):
            day = today + datetime.timedelta(days=ahead)
            if day.day == int(match['n']):
                return day, f'{text[:match.start()]} {text[match.end():]}'
    spoken = retention.clean(text)
    return day_in(spoken, today) if spoken != low else (None, text)


UNIT = r"(?P<unit>chapter|unit|module|lesson|topic|part|section|lecture|paper|experiment|step|week|lab)"
SPAN = r"\d{1,3}(?: ?(?:to|-|–|through|till|until|up to) ?\d{1,3})?"
NUMBERED = re.compile(rf"\b{UNIT}s?(?: numbers?)? (?P<list>{SPAN}(?:(?: ?, ?| and | ?& ?|, and ){SPAN})*)(?!\w)", re.I)
COUNTED = re.compile(rf"\b(?:the )?(?:first |all |all the )?(?P<n>\d{{1,2}}) {UNIT}s\b", re.I)
INTRO = re.compile(r"(?:(?:and|so|well|ok(?:ay)?|um+|it(?:'s| is)|there(?:'s| are| is)|(?:we|i) have(?: to (?:study|learn|cover|do|revise|finish|build|make))?|i need to(?: (?:study|learn|cover|do|revise|finish|build|make))?|"
                   r"(?:it|this|that|the \w+) (?:has|covers|includes|contains|is about)|(?:the )?(?:topics|parts|chapters|syllabus|steps|portions?)(?: (?:are|is|includes?|covers?)|(?= ?:))|only|just|about|"
                   r"cover(?:s|ing)?|(?:with|on) topics from|focus(?:ing|ed)? (?:only )?on|with|(?:which|that) (?:covers|has|includes)|including)\b[:, ]*)+", re.I)
UNSURE = re.compile(r"(?:(?:i|we) (?:do not|don'?t|dont)(?: really)? know(?: (?:yet|that|it))?|no idea|(?:i(?:'m| am) )?not sure(?: yet)?|you (?:decide|choose)|whatever|everything|all of it|"
                    r"(?:the )?(?:whole|full|entire|complete) (?:syllabus|book|thing|subject)|full syllabus|all (?:the )?(?:units|chapters|lessons|topics|parts)(?: covered)?|skip(?: it| that)?|just (?:make|do) (?:it|one|a plan|the plan)|nothing special|a bit of everything)", re.I)
TALK = re.compile(r"\b(?:i|i'm|i've|i'll|you|you're|he|she|they|we|me|is|isn't|are|am|was|were|can|can't|could|would|should|please|don't|not|what|why|how|who|when|where|which|if)\b|"
                  r"^(?:ok(?:ay)?|thanks?|thank|hello|hi|hey|nice|good|cool|great|wow|h?mm+|yes|yeah|sure|lol|haha|bye|right|fine|wait|later|sorry|help|stop|at|lya|same|open|close|tell|show|play|"
                  r"by|before|until|till|in|on|from|for|due|starting|beginning|end)\b", re.I)


def topics(text, sure=False):
    """The parts these words list, [] for "I don't know", or None when they are something else."""
    text = ' '.join(text.replace('’', "'").split()).strip(' .!,:;')
    if not text or text.endswith('?') or len(text) > 900:
        return None
    if UNSURE.fullmatch(text):
        return []
    short = INTRO.sub('', text, count=1) if INTRO.match(text) else text
    sure = sure or short != text
    short = re.sub(r"\b(?:" + '|'.join(sorted(when.NUMBERS, key=len, reverse=True)) + r")\b", lambda word: str(when.NUMBERS[word[0].casefold()]), short, flags=re.I) \
        if re.search(rf"\b{UNIT}s?\b", short, re.I) else short
    listed = []

    def keep(names):
        listed.append(names)
        return f' , \0{len(listed) - 1}\0 , '
    marked = NUMBERED.sub(lambda match: keep([f"{match['unit'].casefold()} {number}" for number in numbers(match['list'])]), short)
    marked = COUNTED.sub(lambda match: keep([f"{match['unit'].casefold()} {number}" for number in range(1, int(match['n']) + 1)]), marked)
    found = []
    for piece in re.split(r"\s*(?:[,;\n]|&|\band\b|\bthen\b|\bplus\b|\balso\b)\s*", marked, flags=re.I):
        if match := re.fullmatch('\0(\\d+)\0', piece.strip()):
            found += listed[int(match[1])]
        elif piece := piece.strip(' .-:"'):
            if TALK.search(piece) or len(piece.split()) > 8:
                return None
            found.append(piece)
    found = list(dict.fromkeys(found))
    if not found or not (sure or listed or len(found) > 1 or len(found[0].split()) <= 4):
        return None
    return found


def numbers(text):
    found = []
    for part in re.findall(SPAN, text):
        ends = [int(number) for number in re.findall(r'\d+', part)]
        found += range(ends[0], ends[-1] + 1) if ends[0] <= ends[-1] < ends[0] + PARTS + 1 else ends
    return found


# ---------------------------------------------------------- plans

START = re.compile(r"\b(?:starting|beginning|start)(?: (?:from|on|with|at))? (?P<what>.+)", re.I)
SOMETIME = re.compile(r"\b(?:due |by |before |in |on |at |for |within )*(?:the )?(?:(?:end|start|beginning|middle) of )?(?:this|next|the) (?:week|weekend|month|semester|year)\b|\b(?:coming up )?soon\b", re.I)


def find_plan(words, now, before):
    if PLAN_IT.fullmatch(words):
        return {'about': '', 'day': None, 'parts': None}
    match = next((found for pattern in PLAN if (found := pattern.fullmatch(words))), None)
    if not match and not NOT_WANTED.search(words):
        match = WANTS_PLAN.fullmatch(words)
    if not match:
        maybe = PLAN_MAYBE.fullmatch(words)
        return maybe and {'about': f"{maybe['about']} exam", 'day': None, 'parts': None, 'maybe': True}
    today, start = datetime.date.fromtimestamp(now), None
    rest = re.sub(r'\bfrom (?:the )?(?:start|beginning) to (?:the )?(?:finish|end)\b', '', match['rest'], flags=re.I)
    if begin := START.search(rest):  # "Starting next Monday" is not the deadline.
        start, left = day_in(begin['what'], today)
        rest = rest[:begin.start()] + (' ' + left if start else '')
    day, rest = day_in(rest, today)
    rest = re.sub(r'^ ?(?:prep|preparations?|revision|review|studies|work|time ?line|schedule|plan)\b', '', SOMETIME.sub(' ', rest), flags=re.I)
    rest = re.sub(r"^\W*(?:(?:which|that) is |it(?:'s| is) |due |is )?(?:on|by|before|for|at)?(?=\W|$)|\bfor (?:school|college|class|university|work)\b", ' ', rest, count=1, flags=re.I) if rest.strip() else ''
    rest = rest.strip(' ,:;.-')
    parts = topics(rest, sure=True) if rest else None
    if re.match(r'(?:with|including)\b', rest, re.I) and len(parts or ()) == 1 and not NUMBERED.search(rest):
        parts = None  # "With clear deadlines" names no part. The question that follows does.
    elif rest and parts is None:
        return None  # "... that is not boring": more than LYA's own kind of plan, so the chat model may help.
    return {'about': match['about'], 'day': day, 'parts': parts, 'start': start}


def settled(steps, story, seen):
    """Put the name in "make a plan for it", from the same sentence or from the last advice. None when nobody named it."""
    found = []
    for step in steps:
        if step.name == 'plan' and not step.args['about']:
            about = subject_of(story) or subject_of(seen)
            if not about:
                return None
            step = replace(step, words=f'make a plan for my {about}', args={**step.args, 'about': about})
        found.append(step)
    return found


def dates_of(turn, about):
    """[(day, saved sentence)] for one exam or project, also from a task that is the whole thing."""
    found = [(day, text) for day, text in abilities.saved_dates(turn) if is_about(text, about)]
    for task in tasks.list_tasks(turn.person, **turn.store):
        day = abilities.due_day(task['text'], datetime.date.fromtimestamp(task['created']))
        if day and day >= turn.today and is_about(task['text'], about) and whole(task['text']):
            found.append((day, task['text']))
    return sorted(found)


END = {True: 'take the {} on {}', False: 'hand in the {} by {}'}  # Keeps a date that the owner gave only with the plan.
HANDING_IN = stems('finish submit complete hand in by due send write do take on')


def whole(text):
    """True when a task is the work itself, such as "finish the lab report by Monday", and not a part of it."""
    about, rest = subject_of(text), day_in(title(text)[0], datetime.date.today())[1]
    return bool(about) and stems(KIND.sub(' ', rest)) <= key(about) | HANDING_IN


def answered(waiting, text, now):
    """The plan step with the missing detail filled in, or None when these words are not an answer."""
    step, said = waiting['draft'], ' '.join(text.replace('’', "'").split()).strip(' .!,')
    today = datetime.date.fromtimestamp(now)
    if said.endswith('?'):
        return None
    if waiting['missing'] == 'which':
        found = chosen(waiting['options'], said, today)
        return found and replace(step, args={**step.args, 'day': found[0], 'about': subject_of(found[1]) or step.args['about']})
    if waiting['missing'] == 'day':
        day, rest = day_in(said, today)
        rest = re.sub(r"\b(?:it(?:'s| is| will be)?|is|on|by|the|my|due|exam|test|project|deadline|i think|maybe|around|next|this|coming|in|at)\b", ' ', rest, flags=re.I)
        return replace(step, args={**step.args, 'day': day}) if day and not re.search(r'\w', rest) else None
    parts = topics(said)
    return None if parts is None else replace(step, args={**step.args, 'parts': parts})


def chosen(options, said, today):
    nth = re.fullmatch(abilities.ORDINAL, said, re.I)
    if nth and nth['nth'].casefold() in ('first', 'second', 'third', 'last'):
        at = {'first': 0, 'second': 1, 'third': 2, 'last': -1}[nth['nth'].casefold()]
        return options[at] if at < len(options) else None
    day, _ = day_in(said, today)
    wanted = stems(KIND.sub(' ', said))
    found = [row for row in options if day and row[0] == day] or [row for row in options if wanted and wanted <= stems(row[1])]
    return found[0] if len(found) == 1 else None


def ask_for(turn, step, missing, question, options=()):
    turn.brain.core.waiting = {'at': turn.now, 'draft': step, 'missing': missing, 'options': list(options)}
    return Outcome(question, 'asked')


def run_plan(turn, step):
    about, day, parts = step.args['about'], step.args['day'], step.args['parts']
    exam, today = bool(IS_EXAM.search(about)), turn.today
    known, note = dates_of(turn, about), ''
    if step.args.get('maybe') and not known:
        return Outcome('', 'other')
    if not day:
        if len({found for found, _ in known}) > 1:
            return ask_for(turn, step, 'which', f'Which one? {joined([f"{text} ({retention.say(found, today)})" for found, text in known])}.', known)
        if not known:
            return ask_for(turn, step, 'day', f"When {'is your ' + about if exam else 'should your ' + about + ' be finished'}? I have no date for it.")
        day, text = known[0]
        about = subject_of(text) or about
    elif known and all(found != day for found, _ in known):
        note = f' Your notes give it another date: {known[0][1]} ({retention.say(known[0][0], today)}).'
    step = replace(step, args={**step.args, 'about': about, 'day': day})
    left, start = (day - today).days, step.args.get('start')
    if start and not today <= start < day:
        return ask_for(turn, replace(step, args={**step.args, 'day': None, 'start': None}), 'day', f"That would start {named_day(start, today)}, but your {about} is {named_day(day, today)}. What day do you mean for it?")
    if left < 1:
        return Outcome(f'Your {about} is today, so there is no day left to plan.' if exam else f'Your {about} is due today, so there is no day left to plan. Say "what should I do first today".')
    if left > FARTHEST:
        return Outcome(f'Your {about} is {left} days away. I plan up to {FARTHEST} days ahead, so ask me again later.')
    rows = tasks.list_tasks(turn.person, **turn.store)
    if any(filing.SECRET.search(part) or spoken_memory.CREDENTIAL.search(part) for part in parts or ()):
        return Outcome('That looks like a password, PIN or key, so I did not use it. Use Bitwarden for that.', 'failed')
    if len(parts or ()) > PARTS:
        return Outcome(f'That is {len(parts)} parts. I plan up to {PARTS} at a time.', 'failed')
    draft = exam_plan(turn, about, day, parts, rows, start) if exam else work_plan(turn, about, day, parts, rows, start, bool(AGAIN.search(step.words)))
    when_due = named_day(day, today)
    if draft is None:
        time = f"so you have {left} day{'s' * (left > 1)}"
        if exam:
            return ask_for(turn, step, 'parts', f'Your {about} is {when_due}, {time}.{note} What does it cover? For example "chapters 1 to 5", or "motion, heat and light". '
                                                'If you are not sure, say "I don\'t know".')
        return ask_for(turn, step, 'parts', f'Your {about} is due {when_due}, {time}.{note} ' + (
            'I need at least the first parts of it. Name one or two small jobs.' if parts == [] else 'What are the parts of it? For example "buy the motors, print the arm and write the code".'))
    if isinstance(draft, str):
        return Outcome(draft + note)
    new, moved, said = draft
    if not known:
        end = END[exam].format(about, date_words(day, today))
        new, said = [*new, end], f'{said} The last task is to {end}, so that I know the date.'
    count = len(new) + len(moved)
    if len(rows) + len(new) > 100:
        return Outcome('Your task list is almost full, so I made no plan. Finish or remove some tasks first.', 'failed')
    save = Step('plan save', step.words, dict(about=about, new=new, moved=moved))
    head = f"Your {about} is {'' if exam else 'due '}{when_due}.{note} My plan: {said}"
    ask = f"Should I add {'this' if count == 1 else f'these {count}'} to your tasks?" if new else f"Should I write {'this date' if count == 1 else f'these {count} dates'} into your tasks?"
    question, _ = turn.brain.core.ask([save], step.words, f'{head} {ask}')
    turn.brain.core.waiting['question'] = question
    turn.brain.core.waiting['proposal'] = step
    return Outcome(question, 'asked')


BUSY = re.compile(rf"\b(?:{EXAM}|weddings?|marriage|engagement|reception|trips?|travel\w*|journey|flight|train|function|festival|party|surgery|operation|hospital|funeral|ceremony|event|tour|camp|holiday)\b", re.I)
A_DEADLINE = re.compile(r"\b(?:deadline|due|submit|submission|last date|by)\b", re.I)


def free_days(turn, about, last, start=None):
    """(days for work up to `last`, what keeps the others busy)."""
    late = datetime.datetime.fromtimestamp(turn.now).hour >= EVENING
    start = min(last, max(start or turn.today, turn.today + datetime.timedelta(days=late and last > turn.today)))
    days = [start + datetime.timedelta(days=number) for number in range((last - start).days + 1)]
    busy = {}
    for day, text in abilities.saved_dates(turn):
        if day in days and BUSY.search(text) and not A_DEADLINE.search(text) and not (IS_EXAM.search(about) and is_about(text, about) and key(about)):
            busy.setdefault(day, text)
    return ([day for day in days if day not in busy], busy) if len(busy) < len(days) else (days, {})


def spread(parts, days, most=JOBS):
    """[(finish by this day, parts)]: even steps, in the owner's order."""
    if not parts:
        return []
    slots = min(len(parts), len(days), most)
    groups = [[] for _ in range(slots)]
    for number, part in enumerate(parts):
        groups[number * slots // len(parts)].append(part)
    return [(days[-(-(number + 1) * len(days) // slots) - 1], group) for number, group in enumerate(groups)]


def grouped(parts):
    """"chapter 1 and chapter 2", "chapters 1 to 4" or "motion, heat and light"."""
    split = [re.fullmatch(r'([a-z]+) (\d+)', part) for part in parts]
    if len(parts) > 2 and all(split) and len({match[1] for match in split}) == 1:
        order = [int(match[2]) for match in split]
        if order == list(range(order[0], order[-1] + 1)):
            return f'{split[0][1]}s {order[0]} to {order[-1]}'
    text = ' and '.join(filter(None, [', '.join(parts[:-1]), parts[-1]]))
    return text if len(text) <= 180 else f'{parts[0]} to {parts[-1]} ({len(parts)} parts)'


def date_words(day, today):
    return retention.say(day, today)


def free_note(busy, today):
    return f" I kept {joined([named_day(day, today).removeprefix('on ') + ' free, because of this: ' + text for day, text in busy.items()], 2)}." if busy else ''


COVERS = re.compile(rf"{SUBJECT}(?: syllabus)? (?:covers?|includes?|contains|has|is about|is on)(?P<parts> .+)", re.I)


def noted_parts(turn, about):
    """(what an exam covers, the saved sentence), when the owner's notes already say it."""
    if not turn.brain._files_itself():
        return None, ''
    for row in reversed(notes.everyday(turn.person, now=turn.now, **turn.store)):
        match = COVERS.search(row['value'])
        if match and is_about(match['about'], about) and key(match['about']) == key(about):
            day, rest = day_in(match['parts'], turn.today)
            found = None if day else topics(rest, sure=True)
            if found and len(found) <= PARTS:
                return found, row['value'].strip(' .')
    return None, ''


def exam_plan(turn, about, day, parts, rows, start=None):
    """(new tasks, moved tasks, the plan in words), or None when the parts are still unknown."""
    today = turn.today
    mine = re.compile(rf"(?P<verb>study|practise|revise) (?P<part>.+) for the {re.escape(about)} by (?P<day>\d+ \w+(?: \d+)?)", re.I)
    old = [(row, match) for row in rows if (match := mine.fullmatch(row['text']))]
    days, busy = free_days(turn, about, day - datetime.timedelta(days=1), start)
    study, review = (days[:-1], days[-1]) if len(days) > 1 else (days, days[-1])
    source = ''
    if parts is None and not old:
        parts, source = noted_parts(turn, about)
        if parts is None:
            return None
    jobs, new, moved = [], [], []
    if parts is None:  # A new plan for what is still open, such as after some lost days.
        still = [(row, match) for row, match in old if match['verb'].casefold() != 'revise']
        for number, (row, match) in enumerate(still):
            by = study[-(-(number + 1) * len(study) // len(still)) - 1]
            jobs.append((by, f"{match['verb'].casefold()} {match['part']}", row))
        jobs += [(review, f"revise {match['part']}", row) for row, match in old if match['verb'].casefold() == 'revise']
    else:
        if parts:
            jobs = [(by, 'study ' + grouped(group), None) for by, group in spread(parts, study, JOBS - 1)]
        elif len(study) > 1:
            jobs = [(study[(len(study) + 1) // 2 - 1], 'study all your notes', None), (study[-1], 'practise old questions', None)]
        else:
            jobs = [(study[-1], 'study all your notes', None)]
        jobs.append((review, 'revise everything', None))
    for by, words, row in jobs:
        text = f'{words} for the {about} by {date_words(by, today)}'.replace('all your notes', 'all my notes')
        if row is None:
            new.append(text)
        elif text != row['text']:
            moved.append([row['id'], row['text'], text])
    said = f"{joined([f'{words} {spoken(by, today)}' for by, words, _ in jobs], JOBS)}.{free_note(busy, today)}" + (f' Your note says: {source}.' if source else '')
    if not new and not moved:
        return f'Your plan for the {about} still fits: {said}'
    return new, moved, said


def spoken(day, today):
    """"today", "by tomorrow" or "by Friday, 8 January"."""
    return 'today' if day == today else 'by ' + named_day(day, today).removeprefix('on ')


AGAIN = re.compile(r"\b(?:new|another|different|better|re-?plan|again)\b", re.I)


def work_plan(turn, about, day, parts, rows, start=None, again=False):
    today, number = turn.today, {row['id']: row for row in rows}
    days, busy = free_days(turn, about, day, start)
    spare = days.pop() if len(days) >= 4 else None  # Something always goes wrong at the end.
    ordered = [choice.task for choice in in_order(turn) if choice.task]
    mine = [number[task] for task in ordered if belongs(number[task]['text'], about) and not whole(number[task]['text'])]
    dated, open_jobs = [], []
    for row in mine:
        own = abilities.due_day(row['text'], datetime.date.fromtimestamp(row['created']))
        (dated if own and own >= today and not (again and without_date(title(row['text'])[0], row)) else open_jobs).append((row, own))
    if not mine and not parts:
        return None
    jobs = [(row, without_date(title(row['text'])[0], row) if own else row['text']) for row, own in open_jobs] + [(None, part) for part in parts or ()]
    jobs, over = [job for job in jobs if job[1]][:JOBS], max(0, len(jobs) - JOBS)
    if not jobs:
        listed = joined([row['text'] for row, _ in dated], JOBS)
        return f'Every open task for your {about} has a date already: {listed}. To spread them again, say "make a new plan for my {about}".'
    new, moved, said = [], [], []
    for at, (row, words) in enumerate(jobs):
        by = days[-(-(at + 1) * len(days) // len(jobs)) - 1]
        said.append(f'{title(words)[0]} {spoken(by, today)}')
        if row is None:
            named = words if is_about(words, about) else f'{words} for the {about}'
            new.append(f'{named} by {date_words(by, today)}')
        elif f'{words} by {date_words(by, today)}' != row['text']:
            moved.append([row['id'], row['text'], f'{words} by {date_words(by, today)}'])
    text = f'{joined(said, JOBS)}.'
    if not new and not moved:
        return f'Your plan for the {about} still fits: {text}'
    if dated:
        text += f" These have a date already: {joined([row['text'] for row, _ in dated])}."
    if over:
        text += f' {over} more did not fit into this plan.'
    if spare:
        text += f' {named_day(spare, today).removeprefix("on ")} stays free for problems.'
    return new, moved, text + free_note(busy, today)


def without_date(text, row):
    """A task whose day has passed, without that day. '' when the date is not simply at the end."""
    said_on = datetime.date.fromtimestamp(row['created'])
    match = re.fullmatch(r"(?P<text>.+?)(?:,? (?:by|on|before|due|for))?(?P<date> (?:the )?[\w ,/.-]{3,24})", text)
    while match:
        if day_in(match['date'], said_on)[0] and not re.search(r'\w', re.sub(r'\b(?:next|this|the|on|by)\b', '', day_in(match['date'], said_on)[1])):
            return match['text']
        cut = text.find(' ', match.start('date') + 1)
        match = re.fullmatch(rf"(?P<text>.{{{cut}}})(?P<date> .+)", text) if cut > 0 else None
    return ''


def run_plan_save(turn, step):
    new, moved = step.args['new'], step.args['moved']
    turn.check()
    added = tasks.change(turn.person, new=new, renamed=moved, now=turn.now, **turn.store)
    undo = {'about': step.args['about'], 'added': [[number, text] for number, text in zip(added, new)], 'moved': moved}
    numbers_now = [*[row[0] for row in moved], *added]
    turn.seen.listed, turn.seen.at = numbers_now, turn.now
    count = len(numbers_now)
    did = f"planned the {step.args['about']} in {count} task{'s' * (count > 1)}"
    if not prove_plan(turn, undo)[0]:
        return Outcome('I tried to save the plan, but I could not confirm it.', 'unsure', f"tried to plan the {step.args['about']}", undo)
    return Outcome(f"{'Added' if new else 'Dated'} {count} task{'s' * (count > 1)}. I name the right one when you ask what is left today. "
                   f'Say "undo that" to take the plan back.', did=did, undo=undo)


def undo_plan(turn, undo):
    rows = {row['id']: row['text'] for row in tasks.list_tasks(turn.person, **turn.store)}
    gone = [row for row in undo['added'] if rows.get(row[0]) == row[1]]
    back = [[number, now, before] for number, before, now in undo['moved'] if rows.get(number) == now]
    count = len(undo['added']) + len(undo['moved'])
    if not gone and not back:
        raise ValueError(f"The tasks of the plan for the {undo['about']} are done or changed, so I left them.")
    tasks.change(turn.person, renamed=back, removed=gone, now=turn.now, **turn.store)
    left = count - len(gone) - len(back)
    return f"I took back the plan for the {undo['about']}" + (f', except {left} that {"is" if left == 1 else "are"} done or changed' if left else '')


def prove_plan(turn, undo):
    rows = {row['id']: row['text'] for row in tasks.list_tasks(turn.person, include_done=True, **turn.store)}
    there = sum(rows.get(number) == text for number, text in [*undo['added'], *[[number, now] for number, _, now in undo['moved']]])
    count = len(undo['added']) + len(undo['moved'])
    return there == count, f"{there} of {count} tasks of the plan for the {undo['about']} are in your list"


# ---------------------------------------------------------- how far

def find_progress(words, now, before):
    if match := COUNTDOWN.fullmatch(words):
        return {'about': match['about'], 'count': True}
    match = next((found for pattern in (*PROGRESS, HOW_FAR) if (found := pattern.fullmatch(words))), None)
    return {'about': match['about']} if match else None


def run_progress(turn, step):
    about, today = step.args['about'], turn.today
    known = dates_of(turn, about)
    if len({day for day, _ in known}) > 1:
        return Outcome(f"{joined([f'Your {subject_of(text) or about} {named_day(day, today)}: {days_left(day, today)}' for day, text in known])}.")
    said = []
    if known:
        about = subject_of(known[0][1]) or about
    rows = [row for row in tasks.list_tasks(turn.person, include_done=True, **turn.store) if belongs(row['text'], about)]
    still = [row for row in rows if not row['done']]
    # Tasks of an earlier exam with the same name do not count.
    start = min((row['created'] for row in still), default=turn.now - 60 * 86400) - 86400
    rows = [row for row in rows if row['created'] >= start]
    if not known and (not rows or step.args.get('count')):
        return Outcome('', 'other')  # Perhaps the notes know more.
    if known:
        day = known[0][0]
        said.append(f"Your {about} is {'' if IS_EXAM.search(about) else 'due '}{named_day(day, today)}: {days_left(day, today)}.")
        if step.args.get('count'):
            return Outcome(said[0])
    done = len(rows) - len(still)
    if len(rows) > 1 or done:
        said.append(f"{done or 'None'} of {f'the {len(rows)}' if not done else len(rows)} tasks for it {'are' if done > 1 else 'is'} done{'' if done else ' yet'}.")
    ranks = [choice for choice in in_order(turn) if choice.task in {row['id'] for row in still}]
    late = [choice.what for choice in ranks if choice.late]
    if late:
        said.append(f"{len(late)} {'is' if len(late) == 1 else 'are'} late: {joined(late, 3)}. " f'To spread the rest again, say "make a new plan for my {about}".')
    elif ranks:
        said.append(f'Next: {ranks[0].what}.')
        turn.notice(ranks[0].what, ranks[0].task)
    elif not rows:
        said.append(f'None of your tasks is about it. Say "make a plan for my {about}" if you want one.')
    return Outcome(' '.join(said))


def days_left(day, today):
    left = (day - today).days
    return 'today' if not left else f"{left} day{'s' * (left > 1)} left"


ADVICE = ('first', 'brief', 'plan', 'progress')
ABILITIES.update({item.name: item for item in (
    Ability('first', ('what should I do first', 'which task should I do first', 'prioritise my tasks'), ('tasks', 'reminders'), False, find_first, run_first),
    Ability('brief', ('give me my daily summary',), ('tasks', 'reminders'), False, find_brief, run_brief),
    Ability('plan', ('make a plan for my WORDS exam', 'make a plan for my WORDS project'), ('tasks', 'reminders'), False, find_plan, run_plan),
    Ability('progress', ('how far am I with my WORDS exam', 'how many days until my WORDS exam'), ('tasks', 'reminders'), False, find_progress, run_progress),
    # Only a yes to a shown plan leads here. No words and no model can.
    Ability('plan save', (), ('tasks',), True, lambda words, now, before: None, run_plan_save, undo_plan, prove_plan))})
