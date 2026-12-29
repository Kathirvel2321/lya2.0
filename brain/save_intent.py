"""Preview standalone natural task and note saves without consulting a model."""
from dataclasses import dataclass
import re

from brain import abilities, about_me, filing, librarian, spoken_memory


TAIL = re.compile(
    r"(?P<join>[ ,;]+(?:so |and )?)(?:please )?(?:save|store|keep|add|record) (?:it|this|that)"
    r"(?: (?:as (?:a |an )?)?(?P<kind>task|note)| (?:in|on|to) (?:my |the )?(?P<list>tasks|notes))$",
    re.I,
)
SAVE = re.compile(r"(?:save|store|keep|record|note down) (?:this|that)(?: (?:as )?(?:a |an )?(?P<kind>task|note))?"
                  r"(?:\s*[:,]\s*|\s+(?:that )?)(?P<body>.+)", re.I)
PICK = re.compile(r"(?:save (?:it|that) as |as )?(?:a |an )?(task|note)", re.I)
CONFIRM = re.compile(r"(?:save|add|record) (?:it|that)", re.I)
REFUSAL = re.compile(r"^(?:don'?t|do not|never|no need to) (?:please )?(?:remember|remeber|save|store|keep|record|add|make a note)\b", re.I)
INTENT = re.compile(r"^(?:always remember|remember|remeber|don'?t forget|make a note|note down|save (?:this|that|it)|"
                    r"store (?:this|that|it)|keep this|record this|(?:add|create|make|store|save) (?:a |new )?(?:task|note)(?:$|[ :,])|"
                    r"add .+ (?:to|on|in) (?:my |the )?(?:tasks|notes)\b)", re.I)
EXACT = re.compile(r"^task add\b|^remember\b[^\n]*=", re.I)
MISSING = re.compile(r"(?:add|create|save|make|store) (?:(?:it|this|that) as )?(?:a |new |this |that )?(task|note)", re.I)
EMPTY = {'', 'it', 'this', 'that', 'a note', 'a task'}


@dataclass(frozen=True)
class Draft:
    text: str
    kind: str
    note: spoken_memory.Request | None
    person: str
    binding: str
    until: float
    day: str = ''


def parse(text, now):
    from brain.core import clean, partly, plan, tidy
    from brain.routines import KEEP_LAST, TEACH, TEACH_AFTER

    said = ' '.join(text.replace('’', "'").split())
    said = re.sub(r'^private:\s*', '', said, flags=re.I)
    words = clean(re.sub(r'^(?:good|great|alright)[, ]+(?:now )?', '', said, flags=re.I))
    routine_words = tidy(said).strip(' .!?,')
    keep_routine = KEEP_LAST.fullmatch(routine_words)
    if (EXACT.match(words) or librarian.command(said)
            or TEACH.fullmatch(routine_words) or TEACH_AFTER.fullmatch(routine_words)
            or (keep_routine and keep_routine['named'])):
        return None
    words = re.sub(r'^remeber\b', 'remember', words, flags=re.I)
    if re.match(r'^remember (?:when|how|why|where|whether|what)\b', words, re.I):
        return None
    if REFUSAL.match(words):
        return 'refuse', '', None, ''
    if match := TAIL.search(words):
        prefix = words[:match.start()].strip(' ,.!')
        if INTENT.match(prefix) or re.search(r'[,;]|\bso\b', match['join'], re.I):
            kind = (match['kind'] or match['list']).casefold().rstrip('s')
            value = re.sub(r'^(?:remember|make a note|note down)(?: that)?[ :,-]*', '', prefix, flags=re.I)
            return kind, value, None, ''
    found = abilities.find_add(words, now, ())
    if not found and not INTENT.match(words):
        return None
    steps = plan(said, now)
    if steps and len(steps) > 1:
        return None  # Existing explicitly joined orders keep their established approval path.
    if not steps and abilities.AND_ORDER.search(words):
        if partly(said, now):
            return None
        return 'separate', '', None, ''
    if found:
        return 'task', found['text'], None, found['day']
    if re.match(r"^(?:remember|don'?t forget) to\s", words, re.I):
        return 'task', re.split(r'\bto\s+', words, maxsplit=1)[1], None, ''
    if note := spoken_memory.parse(words, now):
        if note.action == 'credential':
            return 'secret', '', None, ''
        return ('note', note.value, note, '') if note.action == 'save' else None
    if missing := MISSING.fullmatch(words):
        return missing[1].casefold(), '', None, ''
    if match := SAVE.fullmatch(words):
        return (match['kind'] or '').casefold(), match['body'], None, ''
    if match := re.fullmatch(r"(?:save|add|make|store|create) (?:a )?note(?: called | saying | that |[:,]\s*)(.+)", words, re.I):
        return 'note', match[1], None, ''
    if match := re.fullmatch(r'(?:always )?remember(?: that)?[ :,-]+(.+)', words, re.I):
        return '', match[1], None, ''
    return '', '', None, ''


def handle(brain, text, check, *, verified=True, commit_check=None):
    """Return a private reply, or None so another local or public route can run."""
    from brain.core import NO, WAIT, YES

    core = brain.core
    waiting = core.waiting or {}
    draft = waiting.get('natural_save')
    parsed = None
    if draft:
        core.waiting = None
        words = re.sub(spoken_memory.POLITE, '', text.strip(' .!?,'), flags=re.I).casefold()
        if NO.fullmatch(words) or REFUSAL.match(words):
            return 'Okay. I saved nothing.', 'core'
        choice = PICK.fullmatch(words)
        approved = YES.fullmatch(words) or CONFIRM.fullmatch(words)
        if choice or approved:
            if not verified or (brain.session.person_id, brain.session.owner_binding) != (draft.person, draft.binding):
                raise PermissionError('Verify owner and repeat the save request.')
            if brain.clock() >= draft.until:
                return 'That save proposal expired. Please repeat the request.', 'core'
            if choice:
                return preview(brain, choice[1], draft.text, draft.note, draft.until, check,
                               day=draft.day if choice[1] == 'task' else '')
            if not draft.kind or not draft.text:
                return preview(brain, draft.kind, draft.text, draft.note, draft.until, check)
            return save(brain, draft, text, check, commit_check or check)
        if not draft.text and brain.clock() < draft.until:
            value = re.fullmatch(r'(?:the )?(task|note)(?: is|:)\s*(.+)', text.strip(), re.I)
            if value:
                parsed = value[1].casefold(), value[2], None, ''

    parsed = parsed or parse(text, brain.clock())
    if parsed is None:
        return None
    core.waiting = core.advised = None
    core.story = ''
    brain.skill_state.clear()
    kind, value, note, day = parsed
    if kind in ('refuse', 'separate'):
        return ('Okay. I saved nothing.' if kind == 'refuse' else
                'Please send the save request on its own so I can confirm it.'), 'core'
    if kind == 'secret' or filing.SECRET.search(value) or spoken_memory.CREDENTIAL.search(value):
        return 'Nothing was saved. Use Bitwarden to keep passwords, PINs, keys or card numbers.', 'blocked'
    if not verified:
        raise PermissionError('Verify owner and repeat the save request.')
    until = min(brain.clock() + WAIT, brain.session.verified_until)
    return preview(brain, kind, value, note, until, check, day=day)


def preview(brain, kind, value, note, until, check, *, day=''):
    permission = 'tasks' if kind == 'task' else 'memory_read'
    person = brain._authorize(permission, 'preview a local save')
    check()
    if value.casefold() in EMPTY or len(value) > (300 if kind == 'task' else 2000):
        brain.core.waiting = {'natural_save': Draft('', kind, None, person, brain.session.owner_binding, until)}
        if kind:
            return f'What should the {kind} say? Start with “{kind}:” and give me the text.', 'core'
        return 'What should I save? Start with “task:” or “note:” and give me the text.', 'core'
    if kind == 'note' and note is None:
        note = spoken_memory.parse(f'remember that {value}', brain.clock())
        if note is None or note.action != 'save':
            return 'Please restate the note you want me to save.', 'core'
    task_text = abilities.task_title(value, day)
    action = {'task': f'Add “{task_text}” to your tasks?',
              'note': f'Save “{value}” as a private note?',
              '': f'Should I save “{value}” as a task or a note?'}
    brain.core.waiting = {'natural_save': Draft(value, kind, note, person, brain.session.owner_binding, until, day)}
    return action[kind], 'core'


def save(brain, draft, approval, check, commit_check):
    def current():
        commit_check()
        if brain.clock() >= draft.until:
            raise PermissionError('The save proposal expired. Ask again.')

    if draft.kind == 'note':
        person = brain._authorize('memory_write', f'remember {draft.note.kept}: {draft.note.label} = {draft.note.value}')
        name, args = 'note', {'request': draft.note}
    else:
        person = brain._authorize('tasks', approval)
        name, args = 'task add', {'text': draft.text, 'day': draft.day, 'confirmed': True}
    check()
    if person != draft.person:
        raise PermissionError('Owner access changed.')
    current()
    reply = brain.core.single(name, approval, person, current, **args)
    if draft.kind == 'note' and brain.core.place == 'laptop':
        reply = about_me.note_saved_reply(reply, draft.note, brain.client)
    return reply, 'spoken-memory' if draft.kind == 'note' else 'core'
