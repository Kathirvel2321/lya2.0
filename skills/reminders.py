"""Reminders: LYA tells you something at the time you choose.

Requests are read by fixed rules and never reach a chat model. Reminders live in
the encrypted store beside the owner's notes. The desktop rings them, so LYA must
be open; anything missed is told when it opens again.
"""
from dataclasses import dataclass
import datetime
import re

from brain.spoken_memory import POLITE
from security import vault
from skills import when
from skills.registry import Skill
from storage import store

LIMIT, MAX_TEXT, SPOKEN = 100, 200, 6
FOLLOW_UP = 180  # Seconds in which "at 6" still answers "When should I remind you?".
LATER = 600      # "Snooze" without a time.

SET = re.compile(POLITE + r"(?:i (?:want|need) you to |don'?t forget to )?(?:"
                 r"(?P<me>remind(?:er)? me)(?: again)?"
                 r"|(?:set|start|create|add|make|put|give me|schedule)(?: up)?(?: me)? (?:an? |the |my )?(?:new )?(?P<kind>reminder|alarm|timer)(?: for me)?"
                 r"|(?P<short>i (?:want|need) an? )?(?P<kind2>reminder|alarm|timer)|(?P<wake>wake me(?: up)?))\b"
                 r"(?P<private>,? (?:privately|secretly|in private)\b)?[,:]?(?P<rest> .*)?$", re.I)
# "Set a 5 minute timer" and "set a daily reminder": the time comes first.
EARLY = re.compile(POLITE + r"(?:set|start|create|add|make|put|give me|schedule)(?: up)?(?: me)? (?:an? |the |my )?"
                   r"(?P<time>[^,]{1,30}?)[ -](?P<kind>reminder|alarm|timer)\b(?P<rest>.*)$", re.I)
QUESTION = re.compile(r'(?:what|how|who|whom|whose|why|where|which|of|whether)\b', re.I)  # "remind me how tides work"
LIST = re.compile(POLITE + r"(?:(?:what(?:'s| are| is)?|which|show|list|read|tell me|check|see|give me)(?: me)?(?: all)?(?: of)?"
                  r"(?: my| the| any)?(?: upcoming| next| saved| other)? (?:reminders?|alarms?)(?: do i have| have i(?: set)?| are (?:there|set))?"
                  r"|(?:do i have|have i got|are there|is there)(?: any| a| my)?(?: upcoming)? (?:reminders?|alarms?)"
                  r"|(?:my )?reminders|when is my next (?:reminder|alarm)"
                  r"|(?:have|did) you (?:set|saved?|made|make|created?) (?:my|the|a|any|that) reminders?|is (?:my|the|that) reminder(?: set| saved| on)?)(?: set| left)?(?: for)?(?: (?P<day>today|tomorrow))?$", re.I)
CANCEL = re.compile(POLITE + r"(?:(?:cancel|delete|remove|clear|turn off|drop|stop|forget) (?:(?P<all>all|every)(?: of)? )?(?:my |the |that |this )?"
                    r"(?P<a>.*?) ?(?P<kind>reminder|alarm|timer)s?(?: (?:about|to|for|of|at) (?P<b>.+))?"
                    r"|stop reminding me(?: (?:about|to|of) (?P<c>.+))?)$", re.I)
SNOOZE = re.compile(POLITE + r"(?:snooze(?: (?:it|that|this|the reminder|my reminder))?|remind me (?:again|later))(?: again)?(?P<rest> .*)?$", re.I)
MOVE = re.compile(POLITE + r"(?:change|move|shift|push|postpone|reschedule) (?P<a>it|that|(?:my|the) .+?)(?: reminder| alarm)? to (?P<b>.+)$", re.I)
MEANT = re.compile(r"(?:(?:no|sorry|actually|wait)[, ]+)*(?:make (?:it|that) |i (?:meant|said|mean) |(?:change|move) (?:it|that) to )?(?P<b>.+)$", re.I)
CORRECTS = re.compile(r"(?:no|sorry|actually|wait|make (?:it|that)|i (?:meant|said|mean)|(?:change|move) (?:it|that) to)\b", re.I)
CANCEL_IT = re.compile(POLITE + r"(?:cancel|delete|remove|drop) (?:it|that|this)(?: one)?$", re.I)
NEVER_MIND = re.compile(r"(?:no|nothing|never ?mind|forget it|leave it|cancel(?: it)?|don'?t|no thanks?|not now)(?: thanks?)?", re.I)
OTHER_REQUEST = re.compile(r"(?:what|how|who|why|where|which|when|is|are|do|does|did|can|could|would|will|open|show|tell|search|"
                           r"research|play|volume|stop|remember|explain|hello|hi|hey|private|public|lya)\b", re.I)
ENDING = re.compile(r"(?:[, ]+(?:please|thanks|thank you|ok|okay|buddy|lya))+$", re.I)
CONNECTOR = re.compile(r"^(?:to|that|about|for|of|saying|and)\b[ ,:]*", re.I)
# "book a table for Friday": the word before the date shows that it belongs to the sentence.
DANGLING = re.compile(r"(?:^|\s)(?:for|the|of|on|at|by|in|to|with|from|before|after|until|till|a|an|my|our|your|and|or|about|this|"
                      r"next|last|every|since|than|is|are|was|be)$", re.I)
EVENT = re.compile(r"(?:when|if|once|whenever|after|before|while|as soon as|until)\b|(?:\w+ ){1,3}(?:before|after)\b", re.I)
OTHER_DAY = re.compile(rf"\b(?:today|tonight|tomorrow|{when.WEEKDAY}|(?:next|this) (?:week|weekend|month|year)|\d{{1,2}}/\d{{1,2}}|"
                       rf"every (?:day|week|month|year|morning|evening|night)|\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{'|'.join(sorted(when.MONTHS, key=len, reverse=True))}))\b", re.I)
SECRET = re.compile(r"\b(?:sk-|nvapi-|gsk_|ghp_|github_pat_)\S+|(?:\d[ -]?){12,}"
                    r"|\b(?:pass ?word|pass ?code|passphrase|pin|otp|cvv|api key|code)(?: number)?(?: is|:| to)? \S*\d", re.I)
# "at 6 and 8" or "from 6 to 8": one reminder has one time.
TWO_TIMES = re.compile(rf"(?:(?:from |between )?{when.HOUR}\b.*? )?(?:and|or|to|till|until) (?:at )?{when.HOUR}(?:[:.]\d\d)?(?: ?[ap]\.?m\b\.?)?(?= |$)", re.I)
CLOCKS = {'clock', 'past', 'named', 'after'}


@dataclass(frozen=True)
class Request:
    action: str        # 'add', 'list', 'cancel', 'move', 'snooze' or 'drop'
    text: str = ''     # What to say, or which reminder is meant.
    phrase: str = ''   # When, in the owner's words. Empty when it was not understood.
    private: bool = False
    everything: bool = False  # "All my bank reminders": every one that matches, not just one.
    problem: str = ''    # Why the time was not used, such as 'event' for "when I get home".


def words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def spans(text, forward):
    """Beginnings or endings of the text at word edges, longest first, up to ten words."""
    edges = [match.span() for match in re.finditer(r'\S+', text)]
    return [end for _, end in reversed(edges[:10])] if forward else [start for start, _ in edges[-10:]]


def split(rest):
    """Return (time phrase, what to say, problem) for the words after "remind me"."""
    rest = rest.strip(' ,.:;!-')
    start = re.sub(r'^for ', '', rest, flags=re.I)
    phrase = next((start[:end] for end in spans(start, True) if when.read(start[:end])), '')
    body = start[len(phrase):].strip(' ,.:;-') if phrase else rest
    if two := TWO_TIMES.match(body):
        return '', CONNECTOR.sub('', body[two.end():].strip(), count=1), 'mixed'
    if phrase and CLOCKS & set(when.read(phrase)):
        return phrase, CONNECTOR.sub('', body, count=1), ''
    for begin in spans(body, False):
        ending, left = body[begin:], body[:begin].rstrip(' ,;-')
        # The ending must be a time by itself, or "tonight to read chapter 5" would ring at 5.
        parts = when.read(ending) and when.read(f'{phrase} {ending}'.strip())
        if parts and not DANGLING.search(left) and not (phrase and not CLOCKS & set(parts)):
            named = (when.DAY_KINDS | when.REPEATS | {'after', 'odd'}) & set(parts)
            if EVENT.match(left) or not named and OTHER_DAY.search(left):
                break  # Another day is in the sentence, so this time alone could be wrong.
            return f'{phrase} {ending}'.strip(), CONNECTOR.sub('', left, count=1), ''
    event = not phrase and bool(EVENT.match(body))
    if event or not phrase and not CONNECTOR.match(body) and ' to ' in body:
        body = body.partition(' to ')[2] or body
    return phrase, CONNECTOR.sub('', body, count=1), 'event' if event else ''


def find(text, now, state):
    """Return a Request, or None when the words are not about reminders."""
    text, hidden = re.subn(r'^(?:private|secret):\s*', '', text, flags=re.I)
    text = ENDING.sub('', text.rstrip(' .!?')).rstrip(' .!?,')
    waiting = state if state and 0 <= now - state['at'] < FOLLOW_UP else {}
    if match := LIST.match(text):
        return Request('list', phrase=(match['day'] or '').casefold())
    if waiting.get('id') and CANCEL_IT.match(text):
        return Request('cancel', 'it')
    if match := CANCEL.match(text):
        wanted = (match['c'] or match['b'] or match['a'] or '').strip()
        if not wanted and match['kind'] and match['kind'].casefold() != 'reminder':
            wanted = match['kind'].casefold()
        everything = bool(match['all'] or re.search(r'\b(?:reminder|alarm|timer)s\b', text, re.I))
        return Request('cancel', wanted, everything=everything)
    if match := SNOOZE.match(text):
        rest = re.sub(r'^for ', '', (match['rest'] or '').strip(), flags=re.I)
        phrase = next((option for option in (rest, 'in ' + rest) if rest and when.read(option)), '')
        if phrase or not rest:
            return Request('snooze', phrase=phrase)
    if match := MOVE.match(text):
        named = re.sub(r'^(?:my|the) ', '', match['a'], flags=re.I)
        known = named.casefold() in ('it', 'that')
        if (waiting.get('id') if known else re.search(r'\b(?:reminder|alarm)\b', text, re.I)) and when.read(match['b'], bare=True):
            return Request('move', 'it' if known else named, match['b'])
    if match := EARLY.match(text):
        early = match['time'].replace('-', ' ')
        early = next((option for option in ('in ' + early, 'at ' + early, early) if when.read(option)), '')
        text = f"set a {match['kind']} {early}{match['rest']}" if early else text
    if match := SET.match(text):
        rest = (match['rest'] or '').strip()
        if match['me'] and QUESTION.match(rest):
            return None
        phrase, body, problem = split(rest)
        kind = (match['kind'] or match['kind2'] or '').casefold()
        if kind == 'timer' and when.read('in ' + CONNECTOR.sub('', rest, count=1)):
            phrase, body = 'in ' + CONNECTOR.sub('', rest, count=1), ''
        if kind and rest and not phrase and (kind != 'reminder' or not re.match(r'(?:for|to|that|about|saying)\b', rest, re.I)):
            return None  # "Create a reminder app" and "add a timer to my robot" are ordinary requests.
        if match['wake'] and phrase and (parts := when.read(phrase + ' in the morning')) and not when.clock_said(parts):
            phrase += ' in the morning'
        if match['kind2'] and not match['short'] and (not phrase or body and not re.match(r'(?:to|about)\b', rest, re.I)
                                                          and not re.search(r'\breminder:', text, re.I)):
            return None  # "Alarm at 6 AM" is a request. "Timer circuits" is not.
        body = body or ('wake up' if match['wake'] else f'your {kind}' if kind in ('alarm', 'timer') else '')
        return Request('add', body, phrase, bool(match['private'] or hidden), problem=problem)
    if waiting.get('ask'):
        if NEVER_MIND.fullmatch(text):
            return Request('drop')
        if waiting['ask'] == 'what':
            if OTHER_REQUEST.match(text):
                return None
            if not waiting['phrase']:  # Nothing is known yet, so read it as a whole reminder.
                whole = find(('remind me privately ' if waiting['private'] else 'remind me ') + text, now, {})
                return whole if whole and whole.action == 'add' else None
            return Request('add', CONNECTOR.sub('', text, count=1), waiting['phrase'], waiting['private'])
        said = MEANT.match(re.sub(r'^(?:remind me |maybe |say |tell me )', '', text, flags=re.I))['b']
        for option in (f"{waiting['phrase']} {said}".strip(), said, 'in ' + said):
            if when.read(option, bare=True):
                return Request('add', waiting['text'], option, waiting['private'])
        return None
    if waiting.get('id') and CORRECTS.match(text) and when.read(MEANT.match(text)['b'], bare=True):
        return Request('move', 'it', MEANT.match(text)['b'])
    return None


# ---------------------------------------------------------- encrypted storage

def rows(person_id=None, *, db_path=None, due_by=None):
    """Reminders of active owners, soonest first."""
    with store.store_connection(db_path, read_only=True) as db:
        found = db.execute("""SELECT r.id,r.person_id,r.text_enc,r.due_at,r.repeat,r.private FROM reminders r
            JOIN people p USING(person_id) WHERE p.active=1 AND p.role='admin' AND (? IS NULL OR r.person_id=?)
            AND (? IS NULL OR r.due_at<=?) ORDER BY r.due_at,r.id""", (person_id, person_id, due_by, due_by)).fetchall()
        return [dict(id=number, person_id=person, text=vault.decrypt_text(text), due=due, repeat=repeat, private=bool(private))
                for number, person, text, due, repeat, private in found]


def board(now, *, db_path=None):
    """What the desktop needs: the reminders that are due, and when the next one is."""
    ringing = rows(db_path=db_path, due_by=now)
    with store.store_connection(db_path, read_only=True) as db:
        following = db.execute('SELECT MIN(due_at) FROM reminders WHERE due_at>?', (now,)).fetchone()[0]
    return ringing, following


def save(person_id, text, moment, *, private=False, db_path=None, now, check=lambda: None):
    with store.store_connection(db_path) as db:
        check()
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1 AND role='admin'", (person_id,)).fetchone():
            raise PermissionError('An active owner is required.')
        if db.execute('SELECT COUNT(*) FROM reminders WHERE person_id=?', (person_id,)).fetchone()[0] >= LIMIT:
            raise ValueError(f'You already have {LIMIT} reminders. Cancel some first.')
        return db.execute("""INSERT INTO reminders(person_id,text_enc,due_at,repeat,private,created_at)
            VALUES(?,?,?,?,?,?)""", (person_id, vault.encrypt_text(text), moment.due, moment.repeat, int(private), now)).lastrowid


def reschedule(number, due, repeat=None, *, db_path=None, check=lambda: None):
    with store.store_connection(db_path) as db:
        check()
        return db.execute('UPDATE reminders SET due_at=?,repeat=COALESCE(?,repeat) WHERE id=?', (due, repeat, number)).rowcount == 1


def remove(numbers, *, db_path=None, check=lambda: None):
    with store.store_connection(db_path) as db:
        check()
        return sum(db.execute('DELETE FROM reminders WHERE id=?', (number,)).rowcount for number in numbers)


SAVED_REPEAT = re.compile(r"(?:(?:daily|days:[0-6](?:,[0-6])*|monthly:(?:[1-9]|[12]\d|3[01])|yearly:(?:[1-9]|1[0-2])-(?:[1-9]|[12]\d|3[01]))@(?:[01]\d|2[0-3]):[0-5]\d)?")


def pack(db, person_id):
    """One person's reminders for the daily backup."""
    return [dict(text=vault.decrypt_text(text), due=due, repeat=repeat, private=bool(private), created_at=created)
            for text, due, repeat, private, created in db.execute(
                'SELECT text_enc,due_at,repeat,private,created_at FROM reminders WHERE person_id=? ORDER BY id', (person_id,))]


def check_packed(rows):
    """ValueError unless these are reminders as pack() writes them."""
    if type(rows) is not list or len(rows) > 10 * LIMIT:
        raise ValueError('Invalid reminder count.')
    for row in rows:
        if (type(row) is not dict or set(row) != {'text', 'due', 'repeat', 'private', 'created_at'} or type(row['private']) is not bool
                or type(row['text']) is not str or not 1 <= len(row['text']) <= 10 * MAX_TEXT
                or type(row['repeat']) is not str or not SAVED_REPEAT.fullmatch(row['repeat'])
                or any(type(row[name]) not in (int, float) or not 0 <= row[name] < 1e11 for name in ('due', 'created_at'))):
            raise ValueError('Invalid reminder.')


def unpack(db, person_id, rows):
    """Put checked reminders into an empty list. One that was missed is told when LYA opens, as always."""
    db.executemany('INSERT INTO reminders(person_id,text_enc,due_at,repeat,private,created_at) VALUES(?,?,?,?,?,?)',
                   [(person_id, vault.encrypt_text(row['text']), row['due'], row['repeat'], int(row['private']), row['created_at']) for row in rows])


def finish(row, now, *, db_path=None):
    """The owner answered it. A repeating reminder waits for its next time."""
    if row['repeat']:
        return reschedule(row['id'], when.next_time(row['repeat'], now), db_path=db_path)
    return remove([row['id']], db_path=db_path)


# ---------------------------------------------------------- replies

def told(row, now):
    return f"{row['text']}, {'waiting for you now' if row['due'] <= now else when.say(row['due'], now, row['repeat'])}"


def chosen(request, known, state, now):
    """The reminders a request means."""
    if request.everything and not request.text:
        return known
    if request.text.casefold() in ('it', ''):
        if state.get('id'):
            return [row for row in known if row['id'] == state['id']]
        return known if len(known) == 1 or not request.text else []
    if request.text in ('alarm', 'timer'):
        return [row for row in known if row['text'] == f'your {request.text}' or request.text == 'alarm' and row['text'] == 'wake up']
    wanted = set(words(request.text)) - {'the', 'my', 'a', 'to'}
    exact = [row for row in known if words(row['text']) == words(request.text)]
    found = exact or [row for row in known if wanted and wanted <= set(words(row['text']))]
    if not found and (parts := when.read(request.text, bare=True)):  # "cancel my 6 PM reminder"
        try:
            clock, day = when.clock_of(parts), when.day_named(parts, datetime.date.fromtimestamp(now))[0]
        except when.Unclear:
            return []
        for row in known:
            due = datetime.datetime.fromtimestamp(row['due'])
            same = clock is None or due.minute == clock[1] and (due.hour == clock[0] or not clock[2] and due.hour % 12 == clock[0] % 12)
            if (clock or day) and same and day in (None, due.date()):
                found.append(row)
    return found


ASKS = {'clock': 'What time should I remind you?',
        'past': 'That time has already passed. When should I remind you?',
        'odd': 'I can repeat every day, on chosen weekdays, every month or every year. When should I remind you?',
        'date': 'I did not understand that date. When should I remind you?',
        'mixed': 'One reminder can have one time. Which time should I use for this one?',
        'event': 'I can remind you at a time, not when something happens. What time should I use?',
        '': 'When should I remind you? For example, "tomorrow at 6 PM".'}


def run(request, person_id, *, db_path=None, now, state, check=lambda: None):
    """Carry out an authorized request and return what LYA says."""
    waiting = dict(state)
    state.clear()
    if request.action == 'drop':
        return 'Okay. No reminder was set.'
    if request.action == 'add':
        return add(request, person_id, db_path, now, state, check)
    known = rows(person_id, db_path=db_path)
    check()
    if request.action == 'list':
        if request.phrase:
            day = datetime.date.fromtimestamp(now) + datetime.timedelta(days=request.phrase == 'tomorrow')
            known = [row for row in known if datetime.date.fromtimestamp(row['due']) == day
                     or row['repeat'] and when.happens(row['repeat'].partition('@')[0], day)]
        if not known:
            return f"You have no reminders{' for ' + request.phrase if request.phrase else ''}."
        said = '; '.join(told(row, now) for row in known[:SPOKEN])
        more = f' And {len(known) - SPOKEN} more after that.' if len(known) > SPOKEN else ''
        return f"You have {len(known)} reminder{'' if len(known) == 1 else 's'}: {said}.{more}"
    if request.action == 'snooze':
        ringing = [row for row in known if row['due'] <= now]
        if not ringing:
            return 'No reminder is waiting for you now. Say "remind me", then the time and what to say.'
        found = ringing[:1]
    else:
        found = chosen(request, known, waiting, now)
    if not found:
        return 'I have no reminder like that. Nothing was changed.'
    if len(found) > 1 and not request.everything:
        return 'Which one? ' + '; '.join(told(row, now) for row in found[:SPOKEN]) + '.'
    row = found[0]
    if request.action == 'cancel':
        remove([row['id'] for row in found], db_path=db_path, check=check)
        return 'Cancelled: ' + '; '.join(told(row, now) for row in found[:SPOKEN]) + (
            f'; and {len(found) - SPOKEN} more.' if len(found) > SPOKEN else '.')
    try:
        parts = when.read(request.phrase, bare=True) if request.phrase else None
        if request.action == 'snooze':
            due, repeat = when.settle(parts, now).due if parts else now + LATER, None
        elif row['repeat'] and not when.REPEATS & set(parts):
            if when.DAY_KINDS & set(parts) or 'after' in parts:
                return 'That one repeats. Cancel it, then tell me the new reminder.'
            clock = datetime.datetime.fromtimestamp(when.settle(parts, now, row['due']).due)
            repeat = f"{row['repeat'].partition('@')[0]}@{clock:%H:%M}"
            due = when.next_time(repeat, now)
        else:
            moment = when.settle(parts, now, None if when.REPEATS & set(parts) else row['due'])
            due, repeat = moment.due, moment.repeat
    except when.Unclear as reason:
        return ASKS[str(reason)] + ' Nothing was changed.'
    if not reschedule(row['id'], due, repeat, db_path=db_path, check=check):
        return 'That reminder has just gone. Nothing was changed.'
    state.update(id=row['id'], at=now)
    return f"Okay. I will remind you {when.say(due, now, row['repeat'] if repeat is None and request.action != 'snooze' else repeat or '')}: {row['text']}."


def add(request, person_id, db_path, now, state, check):
    text = ' '.join(request.text.split()).strip(' ,.;:')
    if SECRET.search(text):
        return 'I will not keep a password, PIN, key or card number in a reminder. Nothing was saved. Use Bitwarden for that.'
    if len(text) > MAX_TEXT:
        return f'That is too long for a reminder. Use up to {MAX_TEXT} characters.'
    moment, ask = None, ''
    if not text and not request.phrase:
        state.update(ask='what', phrase='', private=request.private, at=now)
        return 'What should I remind you about, and when?'
    if request.phrase:
        try:
            moment = when.settle(when.read(request.phrase, bare=True), now)
        except when.Unclear as reason:
            ask = ASKS[str(reason)]
            if str(reason) == 'clock':  # Keep "tomorrow" and only ask for the missing time.
                state['phrase'] = request.phrase
    else:
        ask = ASKS[request.problem]
    if moment and not text:
        state.update(ask='what', phrase=request.phrase, private=request.private, at=now)
        return 'What should I remind you about?'
    if ask:
        if text:
            state.update(ask='when', text=text, private=request.private, at=now)
        else:
            state.update(ask='what', private=request.private, at=now)
        state.setdefault('phrase', '')
        return ask
    mine = rows(person_id, db_path=db_path)
    if any(words(row['text']) == words(text) and row['due'] == moment.due and row['repeat'] == moment.repeat for row in mine):
        return f'I already have that reminder, {when.say(moment.due, now, moment.repeat)}.'
    try:
        number = save(person_id, text, moment, private=request.private, db_path=db_path, now=now, check=check)
    except ValueError as full:
        return str(full)
    state.update(id=number, at=now)
    reply = f'I will remind you {when.say(moment.due, now, moment.repeat)}: {text}.'
    if moment.other:
        reply += f' If you meant {moment.other}, say "make it {moment.other}".'
    if request.private:
        reply += ' I will not say it aloud unless you are signed in.'
    if not mine or text == 'wake up':
        reply += ' Keep the laptop on and LYA open. If I am closed, I will tell you when I open.'
    return reply


def ring(ringing, now, *, locked=False, owner=False):
    """What LYA says when reminders are due. Private ones stay hidden until the owner is signed in."""
    if locked:
        return 'You have a reminder. Unlock the laptop to see it.'
    open_rows = [row for row in ringing if owner or not row['private']]
    hidden = len(ringing) - len(open_rows)
    said = []
    if len(open_rows) == 1:
        row = open_rows[0]
        late = f" from {when.say(row['due'], now)}" if now - row['due'] > LATER else ''
        said.append(f"Reminder{late}: {row['text']}.")
    elif open_rows:
        said.append(f"You have {len(open_rows)} reminders: " + '; '.join(row['text'] for row in open_rows[:SPOKEN]) + '.')
    if hidden:
        said.append('You have a private reminder. Sign in to see it.')
    return ' '.join(said)


SKILL = Skill('reminders', 'I tell you something at the time you choose, once or again and again.',
              ('remind me at 6 to call the bank', 'remind me every day at 8 AM to drink water', 'what are my reminders',
               'cancel my bank reminder'), 'reminders', find, run)
