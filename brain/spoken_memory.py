"""Everyday phrases for the owner's saved notes, such as "remember that ...".

Parsing is fixed rules, never a model. Callers check identity and permission
before run(); notes stay in the existing encrypted laptop store.
"""
from dataclasses import dataclass
import re

from brain import notes

POLITE = r"^(?:(?:hey )?(?:lya|laya|leya|liya|buddy)[, ]+)?(?:please )?(?:(?:can|could|would) you )?(?:please )?"
SAVE = re.compile(POLITE + r"(?P<keep>always )?(?:remember|don'?t forget|make a note|note down)(?P<keep2> forever)?"
                  r"(?::| that\b[,:]?| this[,:]| (?=(?:my|our|i|i'm|i am|i've|we|to)\b))\s*(?P<body>.+)$", re.I | re.S)
RECALL = re.compile(POLITE + r"(?:what (?:do|did|can) you remember(?: about (?P<a>.+))?"
                    r"|what (?:have|did) i (?:told|tell|asked|ask) you (?:to remember|about)(?: about)?(?P<b> .+)?"
                    r"|do you remember (?P<c>(?:my|our) .+))$", re.I | re.S)
FOREVER = re.compile(r"[, ]+(?:forever|permanently|for ever|always)$", re.I)
# Credentials belong in Bitwarden. Never keep one as a conversational note.
CREDENTIAL = re.compile(r"\b(?:pass ?words?|pass ?codes?|passphrases?|api[ _-]?keys?|access tokens?|private[ _-]keys?|"
                        r"recovery[ _-](?:codes?|keys?|phrases?)|seed phrase|pin (?:is|number|code)|pin|otp|cvv)\b|"
                        r"\b(?:sk-|nvapi-|gsk_|ghp_|github_pat_)\S+|(?:\d[ -]?){12,}", re.I)
ALL = {'', 'me', 'myself', 'everything', 'anything', 'us'}


@dataclass(frozen=True)
class Request:
    action: str  # 'save', 'recall' or 'credential'
    label: str = ''
    value: str = ''
    retention: str = 'long'


def topic(text):
    text = re.sub(r"^(?:about |that |what i said about |my |our |the |a |an )+", '', ' '.join(text.split()), flags=re.I)
    return text.strip(' .!?,;:')


def label_for(value):
    """Use the subject of 'my X is Y'; otherwise the first words of the note."""
    match = re.match(r"(?:my|our|the) (.{2,80}?) (?:is|are|was|were|will be|has|have|starts?|ends?)\b", value, re.I)
    return topic(match[1]) if match else ' '.join(topic(re.sub(r'^to ', '', value, flags=re.I)).split()[:8])[:160]


def parse(text):
    """Return a memory request, or None for ordinary conversation and exact commands."""
    text = ' '.join(text.replace('’', "'").split())
    if match := RECALL.match(text.rstrip(' .!?')):
        wanted = topic(match['a'] or match['b'] or match['c'] or '')
        return Request('recall', '' if wanted.casefold() in ALL else wanted)
    match = SAVE.match(text)
    if not match or text.endswith('?') or '=' in text:
        return None
    value = match['body'].strip()
    retention = 'permanent' if match['keep'] or match['keep2'] or FOREVER.search(value.rstrip(' .!')) else 'long'
    value = FOREVER.sub('', value.rstrip(' .!')).strip()
    if CREDENTIAL.search(value):
        return Request('credential')
    label = label_for(value)
    return Request('save', label, value, retention) if label else None


def owner_note(text):
    """True for any request about saved notes, so a surface can keep it off the cloud."""
    from brain.capabilities import matches
    low = text.strip().casefold()
    return bool(parse(text) or matches('note_recall', low) or '=' in low and (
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
    saved = notes.save(person_id, request.label, request.value, request.retention,
                       db_path=db_path, now=now, idempotent=True, check=check)
    if saved.get('existing'):
        current = next((row['value'] for row in notes.retrieve(person_id, request.label, db_path=db_path, now=now)
                        if row['id'] == saved['id']), '')
        if current.casefold() == request.value.casefold():
            return 'I already remember that.', []
        return (f'I already have a different note called {request.label}'
                + (f': {current}' if current else '') + f'. Nothing was changed. To replace it, use: '
                f'correct {request.label} = the new note.'), []
    kept = 'until you ask me to forget it' if request.retention == 'permanent' else 'for 90 days'
    return f'I will remember {kept}: {request.value}.', []
