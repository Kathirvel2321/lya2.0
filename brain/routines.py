"""Routines: a name for several jobs, such as "when I say work mode, open Chrome and mute the volume".

A routine holds only the owner's words. Each time, today's rules read them again, so every
job must still be on LYA's list and still needs its own permission and its own check. Nothing
is saved before a yes. No chat model, note or web page can make, change or start a routine,
and the chat model never sees one.
"""
from collections import Counter
from dataclasses import dataclass, field
import datetime
import functools
import json
from pathlib import Path
import re
import sqlite3

from cryptography.fernet import InvalidToken

from brain import abilities, about_me, diary, filing, librarian, spoken_memory
from brain.abilities import ABILITIES, IT, THE_URGENT, Ability, Outcome, Step, joined, quoted
from brain.capabilities import COMMANDS, matches, system_power, volume_action
from security import vault
from skills import apps, registry
from storage import store

ROOM = 50     # Routines for one person.
OLDER = 5     # Earlier versions of one routine.
JOBS = 5      # Jobs in one routine, as in one request.
WORDS = 8     # Words in a name.
NAMES = 5     # Names of one routine.
RECENT = 600  # Seconds in which "call that work mode" means the last jobs.
BURST = 300   # Jobs given within this time belong together.
DAYS = 3      # The same jobs on so many days are worth an offer.
NOTHING = 'Nothing was saved.'


# ---------------------------------------------------------- the encrypted table

def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='routines'").fetchone()


def _create_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS routines (
        id INTEGER PRIMARY KEY AUTOINCREMENT, person_id TEXT NOT NULL REFERENCES people(person_id),
        kind TEXT NOT NULL CHECK(kind IN ('routine','offer')), routine_enc TEXT NOT NULL, updated_at REAL NOT NULL)""")


def _rows(db, person_id, kind):
    return [dict(json.loads(vault.decrypt_text(text)), id=number) for number, text in db.execute(
        """SELECT r.id,r.routine_enc FROM routines r JOIN people p USING(person_id)
           WHERE r.person_id=? AND r.kind=? AND p.active=1 ORDER BY r.id""", (person_id, kind))] if _exists(db) else []


def rows(person_id, *, db_path=None, kind='routine'):
    """The person's routines, oldest first: id, names, steps, older versions and the day it was taught."""
    with store.store_connection(db_path, read_only=True) as db:
        return _rows(db, person_id, kind)


def replace(person_id, before, after, *, db_path=None, now, kind='routine'):
    """Save (no `before`), change or delete (no `after`) one routine. It must still be exactly as `before`. Return its number."""
    with store.store_connection(db_path) as db:
        if not db.execute('SELECT 1 FROM people WHERE person_id=? AND active=1', (person_id,)).fetchone():
            raise PermissionError('The person is inactive or missing.')
        _create_table(db)
        there = _rows(db, person_id, kind)
        number = (before or after).get('id')
        if before and before not in there or not before and number in [row['id'] for row in there]:
            raise ValueError(f"The routine {quoted((before or after)['names'][0])} has changed since then, so I left it.")
        if after is None:
            db.execute('DELETE FROM routines WHERE id=? AND person_id=?', (number, person_id))
            return number
        others = {key(name) for row in there if row['id'] != number for name in row.get('names', ())}
        twice = next((name for name in after.get('names', ()) if key(name) in others), None)
        if twice:
            raise ValueError(f'You have another routine called {quoted(twice)}.')
        text = vault.encrypt_text(json.dumps({name: value for name, value in after.items() if name != 'id'}))
        if before:
            db.execute('UPDATE routines SET routine_enc=?,updated_at=? WHERE id=?', (text, now, number))
            return number
        if len(there) >= ROOM:
            raise ValueError(f'You have {ROOM} routines, and that is the most I keep. Delete one first.')
        return db.execute('INSERT INTO routines(id,person_id,kind,routine_enc,updated_at) VALUES(?,?,?,?,?)',
                          (number, person_id, kind, text, now)).lastrowid


def pack(db, person_id):
    """One person's routines for the daily backup, without their numbers."""
    return [{name: row[name] for name in ('names', 'steps', 'older', 'taught')} for row in _rows(db, person_id, 'routine')]


def check_packed(rows):
    """ValueError unless these are routines as pack() writes them. What they may do is decided again at every run."""
    def text(value, most):
        return type(value) is str and len(value) <= most

    def jobs(steps):
        return (type(steps) is list and 1 <= len(steps) <= JOBS and all(
            type(step) is list and len(step) == 2 and text(step[0], 1000) and step[0].strip() and type(step[1]) is list
            and len(step[1]) == 2 and text(step[1][0], 40) and text(step[1][1], 1000) for step in steps))
    if type(rows) is not list or len(rows) > ROOM:
        raise ValueError('Invalid routine count.')
    for row in rows:
        if (type(row) is not dict or set(row) != {'names', 'steps', 'older', 'taught'} or type(row['names']) is not list
                or not 1 <= len(row['names']) <= NAMES or not all(text(name, 60) and key(name) for name in row['names'])
                or not jobs(row['steps']) or type(row['older']) is not list or len(row['older']) > OLDER or not all(map(jobs, row['older']))
                or type(row['taught']) not in (int, float) or not 0 <= row['taught'] < 1e11):
            raise ValueError('Invalid routine.')
    names = [name for row in rows for name in set(map(key, row['names']))]
    if len(set(names)) != len(names):
        raise ValueError('Two routines have the same name.')


def unpack(db, person_id, rows):
    """Put checked routines into an empty list."""
    _create_table(db)
    db.executemany("INSERT INTO routines(person_id,kind,routine_enc,updated_at) VALUES(?,'routine',?,?)",
                   [(person_id, vault.encrypt_text(json.dumps(row)), row['taught']) for row in rows])


# ---------------------------------------------------------- names

SMALL = {'the', 'a', 'an', 'my'}
START = (r"(?:start|run|do|begin|activate|enter|trigger|execute|launch|initiate|initialize|load|open|resume|use|play|set|turn on|switch on|switch to|switch into|switch me to|change to|"
         r"go to|go into|go in|put on|put me in|kick off|fire up|bring up|wake up|get into|move to|move into)(?: up)?")
RUN = re.compile(rf"{START} (?P<name>.+?)(?: (?:sequence|steps|jobs))?", re.I)
NOW_START = re.compile(r"(?P<name>.+?),?(?: please)? (?:start|begin|go)", re.I)
GOING_ON = re.compile(r"(?:get|set|put) (?P<name>.+?) (?:going|started|running|in motion|into action|on)", re.I)
CALLS = re.compile(r"^(?:(?:hey|hi|hello|ok(?:ay)?|so|now|and|then|also|please|kindly|just|go ahead(?: and)?|buddy|bro|lya|laya|leya|liya|let(?:'s| us| me)|time for|it(?:'s| is)(?: time for)?|"
                   rf"(?:can|could|would|will) you|i(?: want| need|'d like| would like)(?: (?:you )?to(?= {START}))?)\b[ ,]*)+", re.I)
ENDS = re.compile(r"(?:[ ,]+(?:please|now|right now|right away|immediately|quickly|again|for me|today|buddy|bro|lya|laya|leya|liya|thanks|thank you))+$", re.I)
A_ROUTINE = re.compile(r"(?<=\w)[\"']? (?:routine|shortcut)$", re.I)


def tokens(name):
    """The words that make a name: "I'm going to the lab" and "I am going to lab" are the same one."""
    text = re.sub(r"\b(i)'m\b|\b(it|that|let|what)'s\b", lambda match: 'i am' if match[1] else match[2] + ' s', name.casefold().replace('’', "'"))
    found = [word for word in re.findall(r"[^\W_]+", A_ROUTINE.sub('', text.strip(' ,.;:!?-"\''))) if word not in SMALL]
    return found[2:] if found[:2] == ['i', 'am'] and len(found) > 2 else found


def key(name):
    return ''.join(tokens(name))


def pattern(name):
    """The same name inside a longer sentence."""
    return r"(?:i(?: am|'m) )?" + r"[\s'’.-]*(?:(?:the|a|an|my) )?".join(map(re.escape, tokens(name)))


def tidy_name(text):
    return re.sub(r"\bi\b", 'I', ' '.join(text.split()).strip(' ,.;:!?-–—"\''))


class Known:
    """The owner's routines as LYA hears them. Kept in memory only while the owner is verified."""

    def __init__(self, found=()):
        self.names = {key(name): row for row in found for name in row['names']}
        self.said = sorted(((key(name), pattern(name)) for row in found for name in row['names']), key=lambda pair: len(pair[1]), reverse=True)

    def __bool__(self):
        return bool(self.names)

    def forms(self, words):
        """The ways to ask about the routines whose names are in these words. Patterns for all of them would take seconds."""
        whole = key(words)
        here = tuple(form for name, form in self.said if name in whole)
        return forms(rf"[\"']?(?:(?:the|my|your|our) )?(?P<name>{'|'.join(here)})[\"']?(?: (?:routine|shortcut)[\"']?)?") if here else ()

    def called(self, words):
        """(the routine, whether the laptop was named) when these words are its name or start it by name, or None."""
        if not self.names or len(words) > 160:
            return None
        plain = abilities.off_pc(words.strip(' ,.;:!?'))
        bare = ENDS.sub('', CALLS.sub('', plain))
        options = [plain, ENDS.sub('', plain), bare]
        for form in (RUN, GOING_ON, NOW_START):
            if match := form.fullmatch(bare):
                options += [match['name'], re.sub(r' on$', '', match['name'], flags=re.I)]
        options.append(re.sub(r' on$', '', bare, flags=re.I))
        row = next((self.names[name] for name in map(key, options) if name in self.names), None)
        return (row, plain != words.strip(' ,.;:!?')) if row else None


NOBODY = Known()

# Words that some screen or some other part of LYA already uses. test_jarvis_routines.py compares this list with the desktop's code.
TAKEN = frozenset(map(key, (
    'stop', 'cancel', 'close', 'close panel', 'sleep', 'quit', 'exit', 'yes', 'no', 'ok', 'okay', 'sure', 'thanks', 'thank you', 'please', 'hey', 'hi', 'well', 'now', 'so',
    'lya', 'laya', 'leya', 'liya', 'buddy', 'and', 'then', 'also', 'again', 'undo', 'continue', 'wait', 'pause', 'go', 'done', 'next',
    'technology updates', 'tech updates', 'ai news', 'show technology updates', 'any news about technology updates', 'tell me any technology updates',
    'tell me whether any news about technology updates', 'latest ai news', 'routine drafts', 'show routine drafts', 'plan a routine', 'new routine',
    'show files', 'show saved files', 'files', 'show project files', 'reduce motion', 'motion off', 'motion on', 'colors', 'status', 'system status', 'check',
    'help', 'commands', 'what can you do', 'time', 'what time is it', 'date', 'what date is it', 'day', 'open vision', 'look around', 'scan room',
    'enable phone approvals', 'set up phone notifications', 'visitor review', 'review visitors', "i'm back", 'i am back', 'guest mode', 'voice on', 'voice off',
    'stop speaking', 'pause speaking', 'voice economy', 'voice natural', 'open recovery', 'memory recovery', 'backup notes', 'restore notes', 'daily backup', 'about me',
    'open about me', 'show about me', 'open my profile', 'show my profile', 'stay as a crystal', 'stay as crystal', 'stay crystal', 'show crystal',
    'become a circle', 'become circle', 'circle', 'hide crystal', 'close chat', 'close chat box', 'full screen', 'fullscreen', 'make it full screen',
    'maximize chat', 'exit full screen', 'restore chat', 'small chat', 'show two files', 'show 2 files', 'show three files', 'show 3 files', 'chat', 'open chat',
    'chat box', 'open chat box', 'use owner', 'owner', 'skip', 'skip profiles', 'skip face and voice', 'try again', 'wrong name', 'dismiss', 'mute', 'unmute',
    'private mode', 'public mode', 'its me', "it's me", 'open camera', 'close camera', 'open settings', 'enable startup recognition',
    'disable startup recognition', 'activate skill', 'confirm skill', 'what happened', 'what went wrong', 'wake up', 'wake up lya',
    'find a fix', 'find a solution', 'research it', 'research a solution', 'research what happened')))
BARE = re.compile(r"(?:it|this|that|one|them|those|these|he|she|they|we|you|i|me|people|someone|something|anything|everything|nothing|what|who|to|for|of|or|if|is|are|was|do|does|did|not)", re.I)


def name_problem(name, now, read):
    """Why these words cannot start a routine, or ''."""
    words = tidy_name(name)
    if not key(words) or len(words) > 60 or len(words.split()) > WORDS:
        return f'Choose a name of up to {WORDS} words, such as "work mode". {NOTHING}'
    from brain.core import AGAIN, CLEAR, DID, NO, PROOF, WHY, YES
    low = words.casefold()
    busy = (key(words) in TAKEN or all(BARE.fullmatch(word) for word in low.split()) or volume_action(low) or system_power(low)
            or any(matches(command, low) for command in COMMANDS) or any(form.fullmatch(low) for form in (YES, NO, WHY, DID, AGAIN, PROOF, CLEAR))
            or librarian.command(low) or registry.describe(low) or registry.find(low, now, {}) or about_me.parse(low) or spoken_memory.parse(low, now)
            or any(read(verb + low) for verb in ('', 'open ', 'show ', 'turn ', 'read ')))
    if not busy:
        from brain import website_action
        busy = website_action.parse(low)
    return f'{quoted(words)} already means something to me, so it cannot start a routine. Choose other words, such as "work mode". {NOTHING}' if busy else ''


# ---------------------------------------------------------- what the owner asks

@dataclass
class Wish:
    """One request about routines."""
    kind: str
    name: str = ''
    routine: dict | None = None          # The routine that it is about.
    steps: list = field(default_factory=list)
    left: list = field(default_factory=list)   # Orders that LYA cannot do.
    what: str = ''                       # A part of the routine, or a new name.
    then: bool = False                   # Do it now as well.
    open: bool = False                   # LYA asked for the jobs, so she still waits for them.


SAY = r"i (?:just |only |ever )?(?:say|tell you(?: that)?|type|write|ask for|call out|shout)(?: to you)?(?: the (?:words?|phrase))?"
WHENEVER = r"(?:when(?:ever)?|if|every ?time|each time|any ?time|as soon as|once|next time)(?: that)?"
FROM_NOW = r"(?:(?:from (?:now|today|tomorrow) on(?:wards)?|in (?:the )?future|starting (?:now|today)|please|lya|hey lya|buddy|remember(?: that)?|learn(?: that| this)?|note that|ok(?:ay)?|so)\b[ ,:]*)*"
A_NEW = r"(?:a |an |my |one |another )?(?:new )?"
TEACH = re.compile(rf"(?P<sure>{FROM_NOW}){WHENEVER} {SAY}[ ,:]+(?P<rest>.+)", re.I)
TEACH_AFTER = re.compile(rf"{FROM_NOW}(?P<orders>.+?),? {WHENEVER} {SAY}[ ,:]+(?P<name>.+)", re.I)
MEANS = re.compile(rf"{FROM_NOW}(?:by |the (?:words?|phrase) )?(?P<name>.{{1,70}}?),? (?:means?|should mean|will mean|i mean|is when you)(?: that)?[ ,:]+(?P<orders>.+)", re.I)
MAKE = r"(?:(?:create|make|add|set up|build|save|start|define)(?: me)?|i (?:want|need)(?: to (?:make|create|add|teach you))?|(?:let me |i will |i'll )?teach you|learn)"
CREATE = re.compile(rf"{FROM_NOW}(?:(?:can|could|will) you )?{MAKE} {A_NEW}(?:routine|shortcut) (?P<how>called|named|with the name|for)[ :]+(?P<rest>.+)", re.I)
CREATE_THAT = re.compile(rf"{FROM_NOW}(?:(?:can|could|will) you )?{MAKE} {A_NEW}(?P<name>(?:.{{1,50}}? )?(?:mode|routine|shortcut)(?: routine| shortcut)?)"
                         r"(?:[ ,:]+(?:that|which|to|where you|with|so that you)|[,:]) (?P<orders>.+)", re.I)
HOW = re.compile(rf"(?:(?:can|could|will) you )?{MAKE} {A_NEW}(?:routine|shortcut)|how (?:do|can) i (?:make|create|teach you|add|set up) (?:a )?(?:new )?(?:routines?|shortcuts?)|"
                 r"what(?: is|'s) a routine|how do (?:your )?routines work|(?:can|do) you (?:have|make|learn|do|know|support) routines", re.I)
KEEP_LAST = re.compile(r"(?:please )?(?:(?:call|name) (?:(?P<it>it)|that|this|these|those)|(?:save|remember|keep|store) (?:that|this|it|these|those) as|"
                       r"(?:make|turn) (?:that|this|it|these|those)(?: into)? (?=(?:a|my) (?:new )?(?:routine|shortcut)\b))"
                       r"(?P<named> (?:a |my )?(?:new )?(?:routine|shortcut)(?: (?:called|named|for|as))?)?[ :]+(?P<name>.+)", re.I)
DO_LAST = re.compile(r"(?:do|repeat|run) (?:all )?(?:that|this|it|these|those|the same(?: thing)?)(?: again)?", re.I)
NOT_A_NAME = re.compile(r"(?:a|an|the|my|as|note|notes|task|tasks|reminder|file|draft|secret|password|project|idea|number|person|man|woman|guy|doctor|back|again|later|off|out|up|in|on|"
                        r"what|whatever|when|how|whether|if|for|to|good|bad|great|nice|quits?|done|today|tomorrow|tonight)\b", re.I)
LIST = re.compile(r"(?:(?:show|tell|list|read|give|what are|what's|which are|see)(?: me)?(?: all)?(?: of)? (?:my|your|the|our)(?: saved)?|list(?: all)?|show(?: all)?|do i have(?: any)?|have i (?:got )?(?:any )?|"
                  r"(?:what|which|how many)(?: saved)?) (?:routines?|shortcuts?)(?: (?:do i have|have i (?:got|saved|taught you)|are (?:there|saved)|do you (?:know|have)|can you do|did i (?:save|teach you)|saved|yet))*", re.I)
ALL = re.compile(r"(?:delete|remove|forget|clear|erase)(?: all| every)?(?: of)? (?:(?:my|the|your|our) )?(?:saved )?(?:routines|shortcuts|routine|shortcut)", re.I)
FILL = re.compile(r"^(?:[ ,:;.–—-]*(?:then|you|lya|laya|should|must|will|can|could|need to|have to|i want you to|i'd like you to|i would like you to|please|kindly|always|just|"
                  r"do this|do these(?: things)?|do the following|that means|it means|which|that|to(?= " + abilities.ORDER + r"))\b)*[ ,:;.–—-]*", re.I)
NOISE = re.compile(r"(?:good (?:morning|afternoon|evening|night)|hey|hi|hello|ok(?:ay)?|well|now|so|yes|yeah|first|lya|buddy|and|also)\b", re.I)
LEADS = re.compile(abilities.ORDER + r"|(?:what|which|how|do i|is there|are there|volume|give|say|launch|prioriti[sz]e)\b", re.I)
OF_A_NAME = re.compile(r"(?:mode|routine|time)$", re.I)
HANGING = re.compile(r"\b(?:they|he|she|we|i|people|everyone|and|or|to|the|a|an|my|your|his|her|which|not|don't|never)$", re.I)
VERBS = re.compile(r"\b(open|mute|turn|tell|read|show|remind|add|search|start|launch|play|give|mark|lower|raise|increase|decrease|list|set|put|run)(?:e?s)\b", re.I)
SYSTEM_MODE = re.compile(r"(?:private|public|dark|light|night|day|airplane|aeroplane|flight|silent|sleep|safe|guest|full ?screen|incognito|developer|battery|power|low power|eco|gaming|game|"
                         r"crystal|presentation|tablet|edit|voice|do not disturb|vibrate|desktop|admin|debug|demo|test|recovery) mode", re.I)
START_UNKNOWN = re.compile(r"(?:(?:every|each|at) .{1,30}?,? )?(?:start|run|begin|activate|enter|trigger|execute|launch|use|switch on|turn on|switch to|change to|go to|go into)(?: up)? "
                           r"(?:my |the |our )?(?!(?:a|an|some|any|this|that|new|same|your|his|her) )(?P<name>(?:[\w']+ ){1,4}(?:mode|routine))", re.I)
UNKNOWN = re.compile(r"(?:delete|remove|forget|erase|rename) (?:my |the )?(?P<name>(?:[\w']+ ){1,4})routine(?: (?:to|into|as) .+)?", re.I)

THINGS = r"(?:everything|it all|things|all|all of it|my (?:things|stuff|laptop|computer|desk|setup))"
READY = rf"(?:(?:get|make|have) {THINGS} (?:ready|set|set up|prepared)|set {THINGS} up|set up {THINGS}|prepare {THINGS})(?: for me)?"
GOING = (r"(?:(?:i|we)(?:'m| am| are|'re)(?: just| now| about to)?|i(?:'ll| will)(?: be)?|just|now)? ?(?:going|go|heading|head|leaving|leave|off|on (?:my|the) way|starting|start|getting ready|ready|working|"
         r"studying|about to (?:go|leave|start))\b(?: (?:out|over|back|now|today))?(?: (?:to|for|with|at|in|on))?")
READY_AFTER = re.compile(rf"(?P<about>{GOING} .+?)[ ,.;!–—-]+(?:(?:and|so|please|can you|could you|lya)[ ,]+)*{READY}", re.I)
READY_FOR = re.compile(rf"{READY} (?:for|to go to|before i go to) (?P<about>.+)", re.I)


@functools.lru_cache(maxsize=32)
def forms(name):
    """The ways to ask for something about a routine by its name: [(kind, pattern)]."""
    at = rf"(?:in|for|during|with|from|to|into|on|{WHENEVER} {SAY}) {name}"
    clock = r"(?:every|each|at|on|tomorrow|tonight|daily|after|before|automatically|in (?=\d|an?\b|half\b|one\b|two\b|three\b|five\b|ten\b|fifteen\b|twenty\b|thirty\b))"
    parts = r"(?:tasks|jobs|steps|things|items|commands|actions|orders|shortcuts|everything)"
    mine = r"(?:my|the|your) (?:list|routines|shortcuts|list of (?:routines|shortcuts))"
    listed = (
        ('delete', rf"(?:delete|remove|forget|erase|drop|get rid of|clear) {name} from {mine}"),
        ('show', rf"(?:list|show|tell|read|give)(?: me)?(?: all)?(?: of)?(?: the| my)? {parts} (?:in|of|inside|for|from) {name}"),
        ('show', rf"(?:list|show|tell|read|give)(?: me)?(?: all)?(?: of)?(?: the| my)?(?: current)? {name} {parts}"),
        ('show', rf"(?:explain|tell me|show me|describe) (?:what|how) {name} (?:does|do|includes?|contains?|has|starts?|means?|is|works?)"),
        ('show', rf"{WHENEVER} {SAY} {name},? what (?:do|will|would|should|are) you (?:do|going to do)"),
        ('swap', rf"{name},? (?:should|must|can) (?P<orders>.+?),? instead of (?P<what>.+)"),
        ('swap', rf"{at},? (?P<orders>.+?),? instead of (?P<what>.+)"),
        ('swap', rf"(?P<orders>.+?),? instead of (?P<what>.+?) {at}"),
        ('swap', rf"(?:replace|swap|exchange|change) (?P<what>.+?) (?:with|by|for|to) (?P<orders>.+?) {at}"),
        ('swap', rf"{at},? (?:replace|swap|change) (?P<what>.+?) (?:with|by|for|to) (?P<orders>.+)"),
        ('cut', rf"(?:remove|drop|take|leave|cut|delete|skip)(?: out)? (?P<what>.+?)(?: out)? (?:from|of|in|out of) {name}"),
        ('cut', rf"(?:do not|don't|never|stop|no longer) (?P<what>.+?) (?:any ?more )?{at}(?: any ?more)?"),
        ('cut', rf"{at},? (?:do not|don't|never|stop|no longer) (?P<what>.+?)(?: any ?more)?"),
        ('cut', rf"{name} (?:should not|shouldn't|must not|should no longer|should never) (?P<what>.+?)(?: any ?more)?"),
        ('add', rf"(?P<sure>add|include|put) (?P<orders>.+?) (?:to|in|into|on) {name}"),
        ('add', rf"{name},? (?:should|must|can) also (?P<orders>.+)"),
        ('add', rf"(?P<sure>change|make|update|edit|correct) {name}(?: to| so that it| so it)? (?:also )?(?:include|contain|have)s?(?: also)? (?P<orders>.+)"),
        ('add', rf"{at},? also (?P<orders>.+)"),
        ('add', rf"also (?P<orders>.+?) {at}"),
        ('set', rf"(?:change|make|update|set|edit|redo|correct) {name}(?: so that you| so you| (?P<sure>to|into)| do| only| just|,|:)+ (?P<orders>.+)"),
        ('set', rf"{FROM_NOW}{name},? (?:should|must)(?: now| only| just)* (?P<orders>.+)"),
        ('back', rf"(?:go back to|use|restore|bring back|return to|take|i want|give me)(?: back)? (?:the |my )?(?:old|older|previous|earlier|last|original) (?:version of )?{name}(?: again| back)?"),
        ('back', rf"(?:undo|revert|take back|reverse) (?:the |my )?(?:last |latest )?(?:changes?|edits?|correction) (?:to|of|in|on) {name}"),
        ('back', rf"(?:make|put|change|set) {name} (?:back(?: (?:to )?(?:how|as|the way|what) it was(?: before)?)?|(?:how|as|the way|what) it was(?: before)?)"),
        ('name', rf"(?:rename|change the name of) {name} (?:to|as|into) (?P<what>.+)"),
        ('name', rf"call {name} (?P<what>.+?) (?:instead|from now on)"),
        ('delete', rf"(?:delete|remove|forget|erase|drop|get rid of|clear) {name}"),
        ('show', rf"what (?:does|do|will|would|should) {name} (?:do|start|open|mean|contain|have)"),
        ('show', rf"what(?: is|'s| are)(?: (?:in|inside|part of|the steps (?:of|in|for)|my))? {name}"),
        ('show', rf"what (?:happens|do you do|will you do|will happen|would happen|should happen) {WHENEVER} {SAY} {name}"),
        ('show', rf"(?:show|tell|read|explain|describe|list)(?: me)?(?: about| the steps (?:of|in|for))? {name}"),
        ('off', rf"(?:stop|cancel|end|exit|leave|close|turn off|switch off|finish|quit|disable) {name}"),
        ('off', rf"(?:turn |switch )?{name} (?:off|over|finished|stop)"),
        ('clock', rf"(?:{START} )?{name},? {clock}\b.*"),
        ('clock', rf"(?!.*\bremind){clock}\b.*?,? {START} {name}(?: automatically)?"),
        ('edit', rf"(?:change|edit|update|correct|redo|modify|fix) {name}"))
    return [(kind, re.compile(text, re.I)) for kind, text in listed]


THE_TIME = re.compile(r"(^|\band |,)\s*(?:also )?the (time|date)(?=$|[ ,.]+and\b|,)", re.I)  # "Tell me my tasks and the time."


def base(verbs):
    """ "opens Chrome and mutes the volume" in the words of an order."""
    return VERBS.sub(r'\1', verbs)


def reader(core):
    """How words become jobs just now: by the planner's rules, with the owner's routines known by name."""
    from brain.core import asked, plan, step_for

    def read(words):
        words = THE_TIME.sub(r'\1 tell me the \2', words).strip()
        steps = plan(words, core.now, core.known)
        if not steps and (better := asked(words)):
            steps = plan(better[1], core.now, core.known)
        if not steps and (one := step_for(words, core.now)) and one.name == 'search':
            steps = [one]  # "Search the web for ..." alone is public research. In a routine it opens the browser.
        return steps
    return read


def divided(rest, read, now, sure=False):
    """Find where the name ends and the jobs begin: (name, steps, orders that are not on the list), or None."""
    from brain.core import clauses, clean, step_for
    if quote := re.match(r'"(?P<name>[^"]{1,80})"(?P<orders>.*)', rest):
        ends = [quote.end('name') + 1]
    else:
        ends = [match.start() for match in re.finditer(r'\s+', rest)][:WORDS]
    whole, part = [], []
    for at in ends:
        name, start = tidy_name(rest[:at]), rest[at:]
        orders = FILL.sub('', start)
        if not name or not orders or not quote and HANGING.search(name) or NOISE.match(orders):
            continue
        marked = bool(quote) or rest[at - 1] in ',:;.–—' or bool(re.match(r'\s*(?:[–—-]\s|(?:you|then|please|i want|i would)\b)', start, re.I))
        steps = [Step('last', orders)] if DO_LAST.fullmatch(orders) else read(orders) or read(base(orders))
        if steps:
            whole.append((bool(LEADS.match(orders)), marked, name, steps))
            continue
        steps, left = [], []
        for clause in clauses(orders):
            step = step_for(clause, now, steps)
            if step:
                steps.append(step)
            elif steps or re.match(abilities.ORDER, clean(clause), re.I) and len(clean(clause).split()) > 1:
                left.append(clean(clause))
            else:
                left = []
                break
        if left and (steps or marked or sure or OF_A_NAME.search(name)):
            part.append((bool(steps), marked, name, left))
    for order in (lambda row: row[0], lambda row: row[1], lambda row: True):
        found = [row for row in whole if order(row)]
        if found:
            fine = next((row for row in found if not name_problem(row[2], now, read)), found[0])
            return fine[2], fine[3], []
    return (part[0][2], [], part[0][3]) if part else None


def wish(core, text):
    """What these words ask about routines, or None. Nothing is read, saved or started here."""
    from brain.core import tidy
    known, now, read = core.known, core.now, reader(core)
    said = re.sub(r"(?<!\w)'([^']+)'(?!\w)", r'"\1"', tidy(text)).strip(' .!?,')
    if len(said) > 400 or known.called(said):
        return None
    plain = ENDS.sub('', CALLS.sub('', said))
    for kind, form in known.forms(said):
        if match := form.fullmatch(plain) or form.fullmatch(said):
            found = about_known(kind, match.groupdict(), known, read)
            if found:
                return found
    if match := TEACH.fullmatch(said):
        looped = re.fullmatch(rf"(?P<name>.+?)[ ,:]+{START} (?P<again>.+)", match['rest'], re.I)
        if looped and key(looped['name']) == key(looped['again']):
            return Wish('itself', tidy_name(looped['name']))
        found = divided(match['rest'], read, now, bool(match['sure'].strip()))
        return found and Wish('teach', found[0], known.names.get(key(found[0])), found[1], found[2])
    if match := CREATE.fullmatch(said):
        found = divided(match['rest'], read, now, True)
        if found:
            return Wish('teach', found[0], known.names.get(key(found[0])), found[1], found[2])
        if match['how'].casefold() != 'for' and len(match['rest'].split()) <= WORDS:
            return Wish('ask', tidy_name(match['rest']))
    if match := MEANS.fullmatch(said) or CREATE_THAT.fullmatch(said):
        steps, name = read(match['orders']) or read(base(match['orders'])), tidy_name(match['name'])
        if steps and re.fullmatch(r'(?:routine|shortcut|mode)', name, re.I):
            return Wish('call', steps=steps)
        if steps and not all(map(BARE.fullmatch, name.split())) and len(name.split()) <= WORDS:
            return Wish('teach', name, known.names.get(key(name)), steps)
    if (match := TEACH_AFTER.fullmatch(said)) and len(match['name'].split()) <= WORDS:
        steps = [Step('last', match['orders'])] if DO_LAST.fullmatch(match['orders']) else read(match['orders'])
        if steps and key(match['name']) not in TAKEN:  # "... when I say so."
            return Wish('teach', tidy_name(match['name']), known.names.get(key(match['name'])), steps)
    if (match := KEEP_LAST.fullmatch(said)) and core.recent() and (match['named'] or not NOT_A_NAME.match(match['name'])
                                                                      and (match['it'] or OF_A_NAME.search(match['name']))):
        name = tidy_name(match['name'])
        return Wish('teach', name, known.names.get(key(name)), [Step('last', said)])
    if LIST.fullmatch(plain):
        return Wish('list')
    if ALL.fullmatch(plain):
        return Wish('one')
    if HOW.fullmatch(plain):
        return Wish('how')
    if match := READY_AFTER.fullmatch(plain) or READY_FOR.fullmatch(plain):
        return ready(tidy_name(match['about']), known)
    if (match := START_UNKNOWN.fullmatch(plain) or UNKNOWN.fullmatch(plain)) and not SYSTEM_MODE.fullmatch(match['name'].strip()):
        name = A_ROUTINE.sub('', match['name'].strip())
        return Wish('missing', name) if key(name) else Wish('list')
    return None


def about_known(kind, part, known, read):
    row = known.names.get(key(part['name']))
    if row is None:
        return None
    found = Wish(kind, row['names'][0], row, what=(part.get('what') or '').strip(' ,."'))
    if 'orders' in part:
        orders = FILL.sub('', part['orders'])
        if kind == 'set' and re.match(r'also\b', orders, re.I):
            found.kind = kind = 'add'  # "Change work mode so that you also open Notepad."
        if kind in ('swap', 'add') and not read(orders) and read('open ' + orders):
            orders = 'open ' + orders  # "Notepad instead of Chrome."
        found.steps = read(orders) or read(base(orders)) or []
        if not found.steps:
            from brain.core import clauses, clean
            left = [clean(clause) for clause in clauses(orders)]
            if not all(re.match(abilities.ORDER, clause, re.I) for clause in left):
                if not part.get('sure'):  # "The lab should close early" is not about the routine "lab".
                    return None
                if kind == 'set' and not left[1:] and len(orders.split()) <= 4 and not re.search(r'\d', orders):
                    return Wish('rename', found.name, row, what=orders)
            found.left = [clause for clause in left if not read(clause)]
    return found


def ready(about, known):
    """ "I am going to the lab, get everything ready": the routine for it, or a question what it should contain."""
    if len(about.split()) > WORDS:
        return None
    row = known.names.get(key(about))
    topic = {about_me.stem(word) for word in tokens(re.sub(rf'^{GOING}', '', about, flags=re.I))}
    fits = [row] if row else [row for row in {row['id']: row for row in known.names.values()}.values()
                              if topic and any(topic <= {about_me.stem(word) for word in tokens(name)} for name in row['names'])]
    if len(fits) == 1:
        return Wish('start', fits[0]['names'][0], fits[0])
    return Wish('which', about, what=joined([quoted(row['names'][0]) for row in fits])) if fits else Wish('ask', about, then=True)


def continued(core, open_question, text):
    """The answer to LYA's own question about a routine, or None when these words are something else."""
    from brain.core import YES, clauses, clean, tidy
    read, whole = reader(core), tidy(text).strip(' .!?,')
    if 'name' in open_question:  # "What should work mode do?"
        steps = read(FILL.sub('', whole))
        name = open_question['name']
        if steps:
            return Wish('teach', name, core.known.names.get(key(name)), steps, then=open_question['then'], open=True)
        left = [clean(clause) for clause in clauses(whole)]
        if left and all(re.match(abilities.ORDER, clause, re.I) for clause in left):
            return Wish('teach', name, core.known.names.get(key(name)), [], [clause for clause in left if not read(clause)], then=open_question['then'], open=True)
        return None
    if 'draft' in open_question:  # "Should I save that?" - "Also open Notepad."
        draft = open_question['draft']
        if match := re.fullmatch(r"(?:yes |yeah |ok(?:ay)? |no )?[ ,]*(?:and|also|plus|add)(?: also)? (?P<orders>.+)", whole, re.I):
            steps = [*draft.steps, *more] if (more := read(match['orders'])) else None
        elif match := re.fullmatch(r"(?:no|nope|sorry|wait|actually|i mean|i meant|not that)\b[ ,]*(?:(?:i mean|i meant|make it|change it to|just|only) )*(?P<orders>.+?)(?:,? instead)?", whole, re.I):
            steps = read(match['orders'])
        else:
            return None
        return Wish('more', draft.name, draft.routine, steps, then=draft.then) if steps else None
    if YES.fullmatch(whole):  # "Shall I make that a routine?"
        return Wish('call', steps=open_question['steps'])
    match = re.fullmatch(r"(?:(?:yes|yeah|ok(?:ay)?|sure)[ ,]+)?(?:(?:call|name) (?:it|that|this)|(?:the )?name(?: is|:)|it is|it's|as)[ :]+(?P<name>.+)", whole, re.I)
    short = whole if OF_A_NAME.search(whole) or open_question.get('asked') else ''
    name = tidy_name(match['name'] if match else re.sub(r'^(?:yes|yeah|ok(?:ay)?|sure)[ ,]+', '', short, flags=re.I))
    if not name or len(name.split()) > WORDS or '?' in text or not match and (read(name) or name_problem(name, core.now, read)):
        return None
    return Wish('teach', name, core.known.names.get(key(name)), open_question['steps'])


# ---------------------------------------------------------- jobs

def reading(step):
    """What these words mean today. A routine runs only while they still mean what the owner said yes to."""
    part = step.args
    detail = {'volume': part.get('way'), 'open': part.get('app'), 'search': f"{part.get('app')}: {part.get('query')}",
              'agenda': part.get('day'), 'task add': part.get('text'), 'task done': part.get('text'), 'plan': part.get('about'), 'progress': part.get('about')}.get(step.name)
    if step.name == 'reminder':
        detail = f"{part['request'].action} {part['request'].phrase}: {part['request'].text}"
    return [step.name, detail or '']


def told(step):
    """One job in words that show how LYA understood it."""
    part = step.args
    if step.name == 'volume':
        return 'mute the volume' if part['way'] == 'mute' else f"turn the volume {part['way']}"
    if step.name == 'open':
        return f"open {apps.NAMES[part['app']]}"
    if step.name == 'search':
        return f"search {'YouTube' if part['app'] == 'youtube' else 'the web'} for {quoted(part['query'])}"
    if step.name == 'agenda':
        return f"tell you what you have {part['day'] if part['day'] in ('today', 'tomorrow', 'tonight') or part['day'].startswith('this') else 'on ' + part['day'].capitalize()}"
    if step.name == 'task add':
        return f"add {quoted(part['text'])} to your tasks"
    if step.name == 'task done':
        return f"mark {quoted(part['text'])} as done"
    if step.name == 'reminder' and part['request'].action == 'add':
        text, phrase = part['request'].text, part['request'].phrase
        text = 'about the most urgent task' if THE_URGENT.fullmatch(text) else f'about {text}' if re.fullmatch(IT, text, re.I) else f'to {text}'
        text = text.replace('to your', 'about your', 1) if text.startswith('to your ') else text  # "Your alarm" has no other words.
        return f"remind you {'at ' * phrase[0].isdigit()}{phrase} {text}" if phrase else f'ask you for a time, and remind you {text}'
    if step.name == 'reminder' and part['request'].action == 'list':
        return 'read your reminders'
    if step.name in ('plan', 'progress'):
        return f"{'offer a plan for' if step.name == 'plan' else 'tell you how far you are with'} your {part['about']}"
    return {'time': 'tell you the time', 'tasks': 'read your open tasks', 'urgent': 'tell you what is most urgent', 'first': 'tell you what to do first',
            'brief': 'give you your daily summary'}.get(step.name, step.words)


def list_of(steps):
    return joined([told(step) for step in steps], JOBS)


def read_again(saved, now):
    """The steps of a saved list, read by today's rules. ValueError when one of them means something else now."""
    from brain.core import plan, step_for
    found = []
    for words, meaning in saved:
        step = step_for(words, now, found)
        if step is None or reading(step) != meaning:
            whole = plan(words, now) or []
            step = whole[0] if len(whole) == 1 else None
        if step is None or reading(step) != meaning:
            raise ValueError(words)
        found.append(step)
    return found


def expanded(core, steps):
    """Put the jobs of each named routine in its place. ValueError explains why one cannot run."""
    if not any(step.name == 'use routine' for step in steps):
        return steps
    person = core.brain._authorize('memory_read', 'routine')
    now = {row['id']: row for row in rows(person, db_path=core.brain.db_path)}
    found = []
    for step in steps:
        if step.name != 'use routine':
            found.append(step)
            continue
        row = now.get(step.args['id'])
        if row is None:
            raise ValueError('That routine is gone.')
        try:
            jobs = read_again(row['steps'], core.now)
        except ValueError as changed:
            raise ValueError(f"I no longer read {quoted(str(changed))} the way you taught it in {quoted(row['names'][0])}. "
                             f"Teach it again: \"when I say {row['names'][0]}, ...\".") from None
        for job in jobs:
            job.args['routine'] = row['names'][0]
            if step.args.get('laptop') and job.name in ('volume', 'open', 'search'):
                job.args['laptop'] = True
        found += jobs
    return found


GIVES_IT = ('tasks', 'urgent', 'first', 'task add', 'reminder', 'search', 'open')  # Jobs that say what a later "it" is.


def jobs_problem(steps, now):
    """Why these jobs cannot be a routine, or ''."""
    if len(steps) > JOBS:
        return f'That is {len(steps)} jobs, and a routine holds up to {JOBS}. {NOTHING}'
    if max(Counter(str(reading(step)) for step in steps).values()) > 2:
        return f'You asked for the same thing more than twice. {NOTHING}'
    for at, step in enumerate(steps):
        if step.name == 'note':
            return f'I keep notes out of routines, so that "forget that" always removes them. {NOTHING}'
        if step.name not in ABILITIES or step.name in ('told', 'routine', 'plan save') or step.name == 'plan' and not step.args['about'] \
                or step.name == 'reminder' and step.args['request'].action == 'add' and not step.args['request'].text:
            return f'I cannot keep this part in a routine: {quoted(step.words)}. {NOTHING}'
        text = step.args['request'].text if step.name == 'reminder' else step.args.get('text', '')
        if re.fullmatch(IT, text, re.I) and not any(earlier.name in GIVES_IT for earlier in steps[:at]):
            return f'Later I will not know what "{text}" means in {quoted(step.words)}. Say the name of the thing. {NOTHING}'
    try:
        read_again([[step.words, reading(step)] for step in steps], now)
    except ValueError as words:
        return f'I cannot keep this part in a routine: {quoted(str(words))}. Say it in other words. {NOTHING}'
    return ''


# ---------------------------------------------------------- answers

LIKE_THIS = 'Say it like this: "when I say work mode, open Chrome and mute the volume".'


def secret(text):
    return filing.SECRET.search(text) or spoken_memory.CREDENTIAL.search(text)


def answer(core, wanted, text, check):
    """Do or ask what a Wish wants. Return (what LYA says, route)."""
    if secret(text) or wanted.kind in ('teach', 'more') and any(secret(step.words) for step in wanted.steps):
        return f'I will not keep a password, PIN, key or card number in a routine. Use Bitwarden for that. {NOTHING}', 'core'
    turn = core.turn('tasks', text, check)
    if not core.brain._files_itself():
        return 'Routines work only after you sign in as the owner with your phone.', 'blocked'
    found = {row['id']: row for row in rows(turn.person, **turn.store)}
    row, kind = found.get(wanted.routine['id']) if wanted.routine else None, wanted.kind
    if wanted.routine and row != wanted.routine:
        return 'That routine has just changed. Please ask again.', 'core'
    if kind == 'list':
        if not found:
            return f'You have no routines yet. {LIKE_THIS}', 'core'
        said = [f"{quoted(row['names'][0])} ({jobs_of(row, core.now)})" for row in found.values()]
        return f"You have {len(found)} routine{'s' * (len(found) > 1)}: {joined(said, 10)}.", 'core'
    if kind == 'how':
        return f'A routine is a name for several jobs. {LIKE_THIS} I repeat it, and I save it after you say yes.', 'core'
    if kind == 'missing':
        return f'I have no routine called {quoted(wanted.name)}. To teach me, say "when I say {wanted.name}, ..." with the jobs.', 'core'
    if kind == 'itself':
        return f'A routine cannot start itself. Tell me which jobs belong to {quoted(wanted.name)}. {NOTHING}', 'core'
    if kind == 'which':
        return f'Which one do you mean: {wanted.what}? Say its name.', 'core'
    if kind == 'start':
        return core.do([started(row)], text, check, [])
    if kind == 'show':
        older = f" I keep {len(row['older'])} older version{'s' * (len(row['older']) > 1)}." if row['older'] else ''
        also = f" It also starts with {joined([quoted(name) for name in row['names'][1:]])}." if row['names'][1:] else ''
        return f"When you say {quoted(row['names'][0])}, I do this: {jobs_of(row, core.now)}.{also}{older}", 'core'
    if kind == 'off':
        return (f"{quoted(wanted.name)} is a list of jobs, so there is nothing to switch off. Say \"undo that\" right after it to take back what I can, "
                f'or "delete {wanted.name}" to remove the routine.'), 'core'
    if kind == 'clock':
        return f'I cannot start a routine by the clock yet. I can remind you, for example: "remind me every day at 7 am to start {wanted.name}".', 'core'
    if kind == 'edit':
        core.waiting = {'at': core.now, 'teach': {'name': wanted.name, 'then': False}}
        return f"{quoted(wanted.name)} does this: {jobs_of(row, core.now)}. What should it do instead?", 'core'
    if kind == 'rename':
        name = tidy_name(wanted.what)
        problem = name_problem(name, core.now, reader(core))
        return (problem, 'core') if problem else core.ask([Step('routine', text, {'before': row, 'after': {**row, 'names': [name, *row['names'][1:]]}})], text,
                                                           f"Should I rename {quoted(row['names'][0])} to {quoted(name)}?")
    if kind == 'one':
        return (f"I delete routines one at a time. You have {joined([quoted(row['names'][0]) for row in found.values()], 10)}." if found else 'You have no routines.'), 'core'
    if kind == 'ask':
        problem = name_problem(wanted.name, core.now, reader(core))
        if problem:
            return problem, 'core'
        core.waiting = {'at': core.now, 'teach': {'name': wanted.name, 'then': wanted.then}}
        return (f"{'I have no routine for that yet. ' if wanted.then else ''}What should I do when you say {quoted(wanted.name)}? "
                'For example: open the calculator and tell me what is left today.'), 'core'
    if kind == 'call':
        core.waiting = {'at': core.now, 'teach': {'steps': wanted.steps, 'asked': True}}
        return 'What should I call it?', 'core'
    if kind in ('delete', 'back', 'name'):
        return (changed(core, turn, row, kind, wanted.what, text, check)), 'core'
    return taught(core, turn, wanted, row, found, text)


def jobs_of(row, now):
    try:
        return list_of(read_again(row['steps'], now))
    except ValueError:
        return joined([words for words, _ in row['steps']], JOBS)


def started(row):
    return Step('use routine', row['names'][0], {'id': row['id']})


def changed(core, turn, row, kind, what, text, check):
    """Delete, rename or restore a routine at once. "Undo that" takes it back."""
    after = None
    if kind == 'back':
        if not row['older']:
            return f"I have no older version of {quoted(row['names'][0])}. It does this: {jobs_of(row, core.now)}."
        after = {**row, 'steps': row['older'][-1], 'older': row['older'][:-1]}
    elif kind == 'name':
        name = tidy_name(what)
        problem = name_problem(name, core.now, reader(core))
        if problem:
            return problem.replace(NOTHING, 'Nothing was changed.')
        after = {**row, 'names': [name, *[other for other in row['names'][1:] if key(other) != key(name)]]}
    return core.single('routine', text, turn.person, check, before=row, after=after)


def part_of(row, what, now):
    """Which jobs of a routine "Chrome", "the volume" or "the last step" means."""
    steps = read_again(row['steps'], now)
    if match := re.fullmatch(r"(?:the )?(?P<nth>first|second|third|fourth|fifth|last)(?: (?:one|step|job|part|thing))?", what, re.I):
        at = ['first', 'second', 'third', 'fourth', 'fifth'].index(match['nth'].casefold()) if match['nth'].casefold() != 'last' else len(steps) - 1
        return steps, [at] if at < len(steps) else []
    from brain.core import step_for
    what = re.sub(r"^(?:(?:the|a|an|my) )?(?:shortcut|step|job|part|command|order|task)s? (?:to |for |that )?|ing\b", '', what, flags=re.I)
    meant = next((step for words in (what, base(what), 'open ' + what) if (step := step_for(words, now))), None)
    if meant and (exact := [at for at, step in enumerate(steps) if reading(step) == reading(meant)]):
        return steps, exact
    said = {about_me.stem(word) for word in tokens(base(what))} - {'step', 'job', 'part', 'me', 'your', 'you', 'to', 'do', 'from', 'of'}
    return steps, [at for at, step in enumerate(steps) if said and said <= {about_me.stem(word) for word in tokens(f'{step.words} {told(step)}')}]


def taught(core, turn, wanted, row, found, text):
    """Repeat a new or changed routine, and wait for a yes."""
    if wanted.left:
        if wanted.open:
            core.waiting = {'at': core.now, 'teach': {'name': wanted.name, 'then': wanted.then}}
        return (f"I cannot do this part yet: {joined([quoted(part) for part in wanted.left])}. A routine can hold only jobs that I can do. {NOTHING}"), 'core'
    steps, new = [], wanted.steps
    if new and new[0].name == 'last':
        new = core.recent()
        if not new:
            return f'I did nothing just now that I can repeat. {LIKE_THIS}', 'core'
    if row and any(step.name == 'use routine' and step.args['id'] == row['id'] for step in new):
        return f"A routine cannot start itself. {NOTHING}", 'core'
    if len(new) == 1 and new[0].name == 'use routine' and not row and wanted.kind == 'teach':  # Another name for the same routine.
        problem, old = name_problem(wanted.name, core.now, reader(core)), found.get(new[0].args['id'])
        if problem or not old:
            return problem or 'That routine is gone.', 'core'
        if len(old['names']) >= NAMES:
            return f"{quoted(old['names'][0])} has {NAMES} names already. {NOTHING}", 'core'
        after = {**old, 'names': [*old['names'], wanted.name]}
        return core.ask([Step('routine', text, {'before': old, 'after': after})], text,
                        f"{quoted(wanted.name)} will also start {quoted(old['names'][0])}: {jobs_of(old, core.now)}. Should I save that?")
    try:
        new = expanded(core, new)
        old = read_again(row['steps'], core.now) if row else []
        if wanted.kind in ('swap', 'cut'):
            old, places = part_of(row, wanted.what, core.now)
            if len(places) != 1:
                return (f"{'I do not see' if not places else 'More than one job fits'} {quoted(wanted.what)} in {quoted(row['names'][0])}. "
                        f"It does this: {list_of(old)}. Which one do you mean? Nothing was changed."), 'core'
            steps = [*old[:places[0]], *(new if wanted.kind == 'swap' else []), *old[places[0] + 1:]]
            if not steps:
                return f"That is the only job in it. Say \"delete {row['names'][0]}\" to remove the routine.", 'core'
        else:
            steps = [*old, *new] if wanted.kind == 'add' else new
    except ValueError as problem:
        return (str(problem) if str(problem).endswith('.') else f'I no longer understand {quoted(str(problem))} in that routine. Teach it again.'), 'core'
    problem = '' if row else name_problem(wanted.name, core.now, reader(core))
    problem = problem or jobs_problem(steps, core.now)
    if problem:
        return problem, 'core'
    name = row['names'][0] if row else wanted.name
    saved = [[abilities.off_pc(step.words) if core.place == 'laptop' else step.words, reading(step)] for step in steps]
    if row and [meaning for _, meaning in saved] == [meaning for _, meaning in row['steps']]:
        return f'{quoted(name)} already does exactly that: {list_of(steps)}.', 'core'
    after = {'names': row['names'] if row else [name], 'steps': saved, 'taught': row['taught'] if row else core.now,
             'older': [*row['older'], row['steps']][-OLDER:] if row else [], **({'id': row['id']} if row else {})}
    then = wanted.then and not row and not core.far(steps)
    question = (f'{quoted(name)} already does this: {jobs_of(row, core.now)}. Should I change it to this: {list_of(steps)}?' if row else
                f"When you say {quoted(name)}, I will do this: {list_of(steps)}. Should I save that{' and do it now' if then else ''}?")
    core.ask([Step('routine', text, {'before': row, 'after': after}), *(steps if then else [])], text, question)
    core.waiting['teach'] = {'draft': Wish(wanted.kind, name, row, steps, then=wanted.then)}
    return question, 'core'


# ---------------------------------------------------------- saving, undoing and checking

def run_routine(turn, step):
    before, after = step.args['before'], step.args['after']
    turn.check()
    number = replace(turn.person, before, after, now=turn.now, **turn.store)
    after = after and {**after, 'id': number}
    turn.brain.core.forget_names()
    undo, name = {'before': before, 'after': after}, quoted((after or before)['names'][0])
    if not prove_routine(turn, undo)[0]:
        return Outcome(f'I tried to save {name}, but I could not confirm it.', 'unsure', f'tried to change the routine {name}', undo)
    if after is None:
        return Outcome(f'I deleted the routine {name}. Say "undo that" to get it back.', did=f'deleted the routine {name}', undo=undo)
    if before is None:
        return Outcome(f'Saved. Say {name} and I will do it.', did=f'saved the routine {name}', undo=undo)
    if after['names'] != before['names']:
        if len(after['names']) > len(before['names']):
            return Outcome(f"Saved. {quoted(after['names'][-1])} starts {name} too.", did=f"gave the routine {name} another name, {quoted(after['names'][-1])}", undo=undo)
        return Outcome(f"{quoted(before['names'][0])} is now called {name}.", did=f"renamed the routine {quoted(before['names'][0])} to {name}", undo=undo)
    if len(after['older']) < len(before['older']):
        return Outcome(f'{name} is as before: {jobs_of(after, turn.now)}.', did=f'went back to the older version of the routine {name}', undo=undo)
    return Outcome(f'Changed. {name} now does this: {jobs_of(after, turn.now)}. I keep the older version, so you can say "go back to the old {after["names"][0]}".',
                   did=f'changed the routine {name}', undo=undo)


def undo_routine(turn, undo):
    before, after = undo['before'], undo['after']
    name = quoted((before or after)['names'][0])
    replace(turn.person, after, before, now=turn.now, **turn.store)
    turn.brain.core.forget_names()
    return f'the routine {name} is ' + ('gone' if before is None else 'back' if after is None else 'as it was before')


def prove_routine(turn, undo):
    there = rows(turn.person, **turn.store)
    name = quoted((undo['after'] or undo['before'])['names'][0])
    if undo['after'] is None:
        gone = undo['before'] not in there
        return gone, f"the routine {name} is {'gone' if gone else 'still there'}"
    good = undo['after'] in there
    return good, f"the routine {name} is {'saved' if good else 'not saved like that now'}"


# Only a yes to a repeated routine, or "delete", "rename" and "go back" with its name, leads here. No model can.
ABILITIES['routine'] = Ability('routine', (), ('tasks',), True, lambda words, now, before: None, run_routine, undo_routine, prove_routine)


# ---------------------------------------------------------- the same jobs on three days

def repeated(entry):
    """The jobs of a diary entry that could be repeated by name."""
    return [abilities.off_pc(step['words']) for step in entry['steps'] if step['words'] and not step.get('routine')
            and (step['name'] in ('volume', 'open', 'search') or step['name'] == 'reminder' and (step['undo'] or {}).get('added'))]


def bursts(entries):
    """Jobs given within a few minutes of each other: [(day, [words])], from entries in the order they happened."""
    found, last = [], 0
    for entry in entries:
        if entry['undone'] or not repeated(entry):
            continue
        day = datetime.date.fromtimestamp(entry['at'])
        if not found or found[-1][0] != day or entry['at'] - last > BURST:
            found.append((day, []))
        found[-1][1].extend(words for words in repeated(entry) if words not in found[-1][1])
        last = entry['at']
    return found


def offer(core, person):
    """One short offer after the same jobs on three different days, or ''. Each set of jobs is offered once, whatever the answer."""
    from brain.core import plan
    if core.waiting or not core.done or not repeated(core.done[-1]) or not core.brain._files_itself():
        return ''
    today = datetime.date.fromtimestamp(core.now)
    jobs = next((jobs for day, jobs in bursts(core.done)[-1:] if day == today), [])
    if not 2 <= len(jobs) <= JOBS:
        return ''
    where = {'db_path': core.brain.db_path}
    past = diary.entries(person, now=core.now, until=datetime.datetime.combine(today, datetime.time()).timestamp(), limit=500, **where)
    same = {}
    for day, others in bursts(reversed(past)):
        if set(jobs) <= set(others):
            same[day] = set(others)
    if len(same) < DAYS - 1 or set.intersection(*same.values()) - set(jobs):
        return ''  # Too few days, or the usual last job is still missing.
    wanted = {'jobs': sorted(jobs)}
    if any(row['jobs'] == wanted['jobs'] for row in rows(person, kind='offer', **where)):
        return ''
    steps = [step for words in jobs for step in plan(words, core.now) or ()]
    if len(steps) != len(jobs) or jobs_problem(steps, core.now) or any(
            sorted(map(str, map(reading, steps))) == sorted(str(meaning) for _, meaning in row['steps']) for row in rows(person, **where)):
        return ''
    replace(person, None, wanted, now=core.now, kind='offer', **where)
    core.waiting = {'at': core.now, 'teach': {'steps': steps}}
    return f'You asked for this on {len(same) + 1} days: {list_of(steps)}. I can make it a routine. What is its name, such as "call it work mode"?'


def names_for(core):
    """The owner's routine names, read again only after the store has changed."""
    brain = core.brain
    if not brain._files_itself():
        return None, NOBODY
    target = Path(brain.db_path) if brain.db_path else store.get_data_dir() / 'lya.db.enc'
    try:
        facts = target.stat()
        stamp = brain.session.owner_binding, brain.session.person_id, facts.st_mtime_ns, facts.st_size
        if stamp == core.names_at:
            return stamp, core.known
        found = rows(brain._authorize('memory_read', 'the names of my routines'), db_path=brain.db_path)
    except (OSError, PermissionError, RuntimeError, ValueError, sqlite3.Error, InvalidToken):
        return None, NOBODY  # A locked or damaged store must not stop ordinary conversation.
    return stamp, Known(found)
