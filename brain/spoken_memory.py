"""Everyday phrases for the owner's saved notes, such as "remember that ...".

Parsing is fixed rules, never a model. Callers check identity and permission
before run(); notes stay in the existing encrypted laptop store.
"""
from dataclasses import dataclass
import re
import time

from brain import notes, retention

POLITE = r"^(?:(?:hey )?(?:lya|laya|leya|liya|buddy)[, ]+)?(?:please )?(?:(?:can|could|would) you )?(?:please )?"
SAVE = re.compile(POLITE + r"(?P<keep>always )?(?:remember|don'?t forget|make a note|note down)(?P<keep2> forever)?"
                  r"(?: (?:this |it )?(?P<span>(?:for|until|till) (?!that\b)[\w ]{2,40}?)(?=:| that\b))?"
                  r"(?::| that\b[,:]?| this[,:]| (?=(?:my|our|i|i'm|i am|i've|we|to)\b))\s*(?P<body>.+)$", re.I | re.S)
RECALL = re.compile(POLITE + r"(?:what (?:do|did|can) you remember(?: about (?P<a>.+))?"
                    r"|what (?:have|did) i (?:told|tell|asked|ask) you (?:to remember|about)(?: about)?(?P<b> .+)?"
                    r"|do you remember (?P<c>(?:my|our) .+))$", re.I | re.S)
UPCOMING = re.compile(POLITE + r"(?:tell me )?(?:what|which notes?) (?:(?:will|do) you|are you going to|are you gonna) "
                      r"(?:forget|delete|remove)(?: soon| next| later)?$", re.I)
KEEP = re.compile(POLITE + r"(?:keep (?P<a>it|that|this|(?:my|our|the) .+?)(?: note)? (?:forever|permanently|for ever|for good|always)"
                  r"|(?:don'?t|never) (?:delete|remove) (?P<b>it|that|this|(?:(?:my|our|the) .+?) note))$", re.I)
LIMIT = re.compile(POLITE + r"(?:(?:only |just )?keep (?P<a>it|that|this|(?:my|our|the) .+?)(?: note)? (?:only |just )?"
                   r"(?P<b>(?:for|until|till) .{2,40})"
                   r"|(?:forget|delete|remove) (?P<c>it|that|this|(?:my|our|the) .+?)(?: note)? (?P<d>(?:after|in|on) .{2,40}))$", re.I)
FOREVER = re.compile(r"[, ]+(?:forever|permanently|for ever|always)$", re.I)
# Credentials belong in Bitwarden. Never keep one as a conversational note.
CREDENTIAL = re.compile(r"\b(?:pass ?words?|pass ?codes?|passphrases?|api[ _-]?keys?|access tokens?|private[ _-]keys?|"
                        r"recovery[ _-](?:codes?|keys?|phrases?)|seed phrase|pin (?:is|number|code)|pin|otp|cvv)\b|"
                        r"\b(?:sk-|nvapi-|gsk_|ghp_|github_pat_)\S+|(?:\d[ -]?){12,}", re.I)
ALL = {'', 'me', 'myself', 'everything', 'anything', 'us'}


@dataclass(frozen=True)
class Request:
    action: str  # 'save', 'recall', 'keep', 'limit', 'upcoming' or 'credential'
    label: str = ''
    value: str = ''
    retention: str = 'permanent'
    until: float | None = None
    kept: str = ''  # How long, in LYA's words.


def topic(text):
    text = re.sub(r"^(?:about |that |what i said about |my |our |the |a |an )+", '', ' '.join(text.split()), flags=re.I)
    return text.strip(' .!?,;:')


def named(wanted):
    """The label being talked about, or '' for the newest note."""
    return '' if wanted.casefold() in ('it', 'that', 'this') else topic(re.sub(r' note$', '', wanted, flags=re.I))


def label_for(value):
    """Use the subject of 'my X is Y'; otherwise the first words of the note."""
    match = re.match(r"(?:my|our|the) (.{2,80}?) (?:is|are|was|were|will be|has|have|starts?|ends?)\b", value, re.I)
    return topic(match[1]) if match else ' '.join(topic(re.sub(r'^to ', '', value, flags=re.I)).split()[:8])[:160]


def parse(text, now=None):
    """Return a memory request, or None for ordinary conversation and exact commands."""
    now = time.time() if now is None else now
    text = ' '.join(text.replace('’', "'").split())
    if match := RECALL.match(text.rstrip(' .!?')):
        wanted = topic(match['a'] or match['b'] or match['c'] or '')
        return Request('recall', '' if wanted.casefold() in ALL else wanted)
    if UPCOMING.match(text.rstrip(' .!?')):
        return Request('upcoming')
    if match := KEEP.match(text.rstrip(' .!')):
        return Request('keep', named(match['a'] or match['b']))
    if match := LIMIT.match(text.rstrip(' .!')):
        chosen = retention.asked(match['b'] or match['d'], now)
        if chosen:  # Otherwise it is an ordinary sentence or an exact command.
            return Request('limit', named(match['a'] or match['c']), '', chosen.retention, chosen.until, chosen.kept)
    match = SAVE.match(text)
    if not match or text.endswith('?') or '=' in text:
        return None
    value = match['body'].strip()
    forever = match['keep'] or match['keep2'] or FOREVER.search(value.rstrip(' .!'))
    value = FOREVER.sub('', value.rstrip(' .!')).strip()
    if CREDENTIAL.search(value):
        return Request('credential')
    label = label_for(value)
    if not label:
        return None
    chosen = (retention.Decision('permanent', None, 'until you ask me to forget it') if forever else
              match['span'] and retention.asked(match['span'], now) or retention.decide(value, now))
    return Request('save', label, value, chosen.retention, chosen.until, chosen.kept)


def owner_note(text):
    """True for any request about saved notes, so a surface can keep it off the cloud."""
    from brain import about_me
    from brain.capabilities import matches
    low = text.strip().casefold()
    return bool(parse(text) or about_me.parse(text) or matches('note_recall', low) or '=' in low and (
        matches('note_save', low) or matches('note_correct', low))
        or re.match(r'forget (?:about )?(?:my|our) ', low))


def run(request, person_id, *, db_path=None, now=None, check=lambda: None):
    """Carry out an authorized request. Returns (reply, records)."""
    if request.action == 'credential':
        return ('I will not keep passwords, PINs, keys or card numbers as notes. Nothing was saved. '
                'Use Bitwarden for that.'), []
    if request.action == 'recall':
        rows = notes.retrieve(person_id, request.label, db_path=db_path, now=now)
        check()
        if not rows:
            return (f"I don't have anything saved about {request.label}." if request.label else
                    'I have no saved notes yet. Say "remember that", then what to keep.'), []
        said = [row['value'].rstrip(' .!') for row in rows]
        return 'You told me: ' + '; '.join(said) + '.', rows
    if request.action == 'upcoming':
        rows = notes.timed(person_id, db_path=db_path, now=now)
        check()
        if not rows:
            return 'Nothing. Every note I have stays until you ask me to forget it.', []
        said = [f"{row['value'].rstrip(' .!')}, on {retention.day_of(row['expires_at'], now)}" for row in rows[:6]]
        return ('I will forget: ' + '; '.join(said) + '.' + (f' And {len(rows) - 6} more later.' if len(rows) > 6 else '')
                + ' To save one, say "keep", its name, then "forever".'), rows[:6]
    if request.action in ('keep', 'limit'):
        keeping = request.action == 'keep'
        rows = notes.everyday(person_id, db_path=db_path, now=now)
        words = set(re.findall(r'\w+', request.label.casefold()))
        found = ([row for row in rows if row['key'].casefold() == request.label.casefold()]
                 or [row for row in rows if words and words <= set(re.findall(r'\w+', row['key'].casefold()))]
                 if request.label else sorted(rows, key=lambda row: row['id'])[-1:])
        if len(found) > 1:
            return 'Which one? ' + '; '.join(row['key'] for row in found[:6]) + '.', []
        if not found:
            return 'I have no saved note like that. Nothing was changed.', []
        if (request.until is not None or found[0]['expires_at'] is not None) and not notes.set_expiry(
                person_id, found[0]['id'], request.until, db_path=db_path, now=now, check=check):
            return 'That note has just gone. Nothing was changed.', []
        kept = 'until you ask me to forget it' if keeping else request.kept
        return f"I will keep it {kept}: {found[0]['value'].rstrip(' .!')}.", []
    saved = notes.save(person_id, request.label, request.value, request.retention, until=request.until,
                       db_path=db_path, now=now, idempotent=True, check=check)
    if saved.get('existing'):
        current = next((row['value'] for row in notes.retrieve(person_id, request.label, db_path=db_path, now=now)
                        if row['id'] == saved['id']), '')
        if current.casefold() == request.value.casefold():
            if request.retention == 'permanent' and saved['expires_at'] is not None and notes.set_expiry(
                    person_id, saved['id'], None, db_path=db_path, now=now, check=check):
                return 'I already remember that. Now I will keep it until you ask me to forget it.', []
            return 'I already remember that.', []
        return (f'I already have a different note called {request.label}'
                + (f': {current}' if current else '') + f'. Nothing was changed. To replace it, use: '
                f'correct {request.label} = the new note.'), []
    change = '' if request.retention == 'permanent' else ' If I should keep it longer, say "keep it forever".'
    return f'I will remember {request.kept}: {request.value}.{change}', []
