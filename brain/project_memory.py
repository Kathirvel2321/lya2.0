"""Recognize clear project updates and lookups in ordinary owner conversation."""
from dataclasses import dataclass
from difflib import get_close_matches
import hashlib
import os
import re


NAME = r'[a-z0-9][a-z0-9_-]*(?: [a-z0-9][a-z0-9_-]*){0,3}'
START = re.compile(rf"(?:(?:we(?:'re| are) working on|let'?s work on) (?:project )?|switch to project )({NAME})[.!]?$", re.I)
RECAPS = {'where did we leave off': '', 'where were we': '', "what's next": 'Next step',
          'what is next': 'Next step', 'what did we decide': 'Decision'}
RECAP = re.compile(rf"({'|'.join(RECAPS)})(?: (?:on|with|for) (?:project )?({NAME}))?[.?]?$", re.I)
PROJECT_PREFIX = re.compile(rf'^(?:for|on) (?:project )?({NAME}),\s*', re.I)
OUTCOME = re.compile(r'(?:(?P<decision>(?:we|i) (?:decided to|agreed to|settled on|went with))|'
                     r'(?P<fix>the fix was|we fixed it by)|'
                     r'(?P<next_step>our next step is|the next step is|next step:))\s+(?P<value>.+)', re.I)
NOTE_ACTION = re.compile(r'(?:(?P<pin>pin) note\s+#?(?P<pin_id>[0-9]{1,18})|'
                         r'(?P<complete>complete) note\s+#?(?P<complete_id>[0-9]{1,18})|'
                         r'replace note\s+#?(?P<replace_id>[0-9]{1,18}) with (?P<value>.+))', re.I)
COMPLETION = re.compile(r'(?:i|we) (?:finished|completed) (.+)', re.I)
CHANGE = re.compile(r'\b(?:instead|changed our mind|changed my mind|switching from|replacing)\b', re.I)
RECALL = re.compile(r'^(?:what|why|how|when|which)\b.*\b(?:did we|have we|was our|were our)\b', re.I)
QUESTION = re.compile(r'^(?:what|why|how|when|which)\b', re.I)
NAMED_SCOPE = re.compile(rf'\s+(?:for|on|with) project ({NAME})[.?]?$', re.I)
SENSITIVE = re.compile(r'\b(?:passwords?|passphrases?|secrets?|credentials?|api[ _-]?keys?|tokens?|'
                       r'private[ _-]keys?|recovery[ _-]codes?|bank|medical|aadhaar|passport)\b|'
                       r'\b(?:sk-|nvapi-|ghp_|github_pat_)\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}', re.I)
UNCERTAIN = re.compile(r'\b(?:maybe|might|possibly|hypothetically|if|not yet)\b', re.I)


@dataclass(frozen=True)
class ProjectTurn:
    action: str
    project: str = ''
    label: str = ''
    value: str = ''
    note_id: int | None = None


def enabled() -> bool:
    return os.environ.get('LYA_PROJECT_MEMORY_AUTO') == '1'


def resume_scope(text):
    """Return the named project, an empty scope for saved focus, or None for another request."""
    text = ' '.join(text.replace('’', "'").split())
    text = re.sub(r'^(?:hey )?(?:lya|liya|laya|leah|buddy)[, ]+', '', text, flags=re.I)
    match = RECAP.fullmatch(text)
    if not match or match[1].casefold() != 'where did we leave off':
        return None
    return (match[2] or '').casefold().replace(' ', '-')


def classify(text: str, project: str) -> ProjectTurn | None:
    text = re.sub(r'^(?:hey\s+)?(?:lya|buddy)[, ]+', '', text.strip(), flags=re.I).replace('’', "'")
    if text.casefold().rstrip('.!') in ('close project context', 'leave this project'):
        return ProjectTurn('end')
    if match := START.fullmatch(text):
        return ProjectTurn('start', match[1].casefold().replace(' ', '-'))
    if match := RECAP.fullmatch(text):
        scope = match[2].casefold().replace(' ', '-') if match[2] else project
        return ProjectTurn('recap', scope, RECAPS[match[1].casefold()])
    if len(text) <= 26 and (near := get_close_matches(text.casefold().rstrip('?.'), RECAPS, n=1, cutoff=0.89)):
        return ProjectTurn('recap', project, RECAPS[near[0]])
    prefix = PROJECT_PREFIX.match(text)
    scope = prefix[1].casefold().replace(' ', '-') if prefix else project
    text = text[prefix.end():] if prefix else text
    if match := NOTE_ACTION.fullmatch(text.rstrip('.!')):
        if match['pin']:
            return ProjectTurn('pin', scope, note_id=int(match['pin_id']))
        if match['complete']:
            return ProjectTurn('complete', scope, note_id=int(match['complete_id']))
        value = match['value'].strip()
        if len(value) > 500 or SENSITIVE.search(value):
            return ProjectTurn('sensitive')
        if value.endswith('?') or UNCERTAIN.search(value):
            return ProjectTurn('uncertain')
        return ProjectTurn('replace', scope, value=value, note_id=int(match['replace_id']))
    if (scope or re.search(r'\b(?:the|our) next step\b', text, re.I)) and (match := COMPLETION.fullmatch(text)):
        if text.endswith('?') or UNCERTAIN.search(match[1]):
            return ProjectTurn('uncertain')
        return ProjectTurn('complete', scope, value=match[1])
    if match := OUTCOME.fullmatch(text):
        value = match['value'].strip()
        if len(value) > 500 or SENSITIVE.search(value):
            return ProjectTurn('sensitive')
        if value.endswith('?') or UNCERTAIN.search(value):
            return ProjectTurn('uncertain')
        if match['decision'] and CHANGE.search(value):
            return ProjectTurn('ask-replacement', scope)
        label = 'Decision' if match['decision'] else 'Fix' if match['fix'] else 'Next step'
        return ProjectTurn('capture', scope, label, value)
    if QUESTION.match(text) and (match := NAMED_SCOPE.search(text)):
        return ProjectTurn('lookup', match[1].casefold().replace(' ', '-'), value=text[:match.start()])
    if scope and RECALL.search(text):
        return ProjectTurn('lookup', scope, value=text)
    if prefix and (project or re.search(r'\bproject\b', prefix[0], re.I) or re.match(r'(?:we|i|our)\b', text, re.I)):
        return ProjectTurn('ambiguous', scope)
    return None


def note_key(label: str, value: str) -> str:
    normalized = ' '.join(value.casefold().rstrip('.!?').split())
    digest = hashlib.sha256(normalized.encode()).hexdigest()[:20]
    return f'{label} · {digest}'


def save_observation(person_id, project, label, value, *, db_path, now, check, select_project=False):
    from brain import notes

    kind = 'decision' if label == 'Decision' else 'lesson' if label == 'Fix' else 'fact'
    return notes.save(person_id, note_key(label, value), value, 'long', kind=kind, db_path=db_path,
                      now=now, project_id=project, idempotent=True, check=check,
                      single_next_step=label == 'Next step', select_project=select_project)


def set_focus(person_id, project, *, db_path, check):
    from brain import notes
    from storage import store

    project = store.normalize_project_id(project)
    with store.store_connection(db_path) as db:
        check()
        if not db.execute('SELECT 1 FROM people WHERE person_id=? AND active=1', (person_id,)).fetchone():
            raise PermissionError('An active identity is required.')
        notes.write_project_focus(db, person_id, project)


def latest_project(person_id, *, db_path, now, legacy=True):
    from storage import store

    with store.store_connection(db_path, read_only=True) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_focus'").fetchone():
            row = db.execute('SELECT project_id FROM project_focus WHERE person_id=?', (person_id,)).fetchone()
            if row is not None:
                return row[0]
        if not legacy:
            return ''
        # Old databases have no saved selection. Resume only if there is one possible project.
        rows = db.execute('''SELECT DISTINCT project_id FROM memories
            WHERE person_id=? AND project_id NOT IN ('', 'phone-approval')
              AND kind IN ('fact','preference','lesson','decision','private')
              AND (expires_at IS NULL OR expires_at>?) LIMIT 2''', (person_id, now)).fetchall()
    return rows[0][0] if len(rows) == 1 else ''


def update_note(person_id, project, turn, *, db_path, now, check):
    from brain import notes
    from security import vault
    from storage import store

    project = store.normalize_project_id(project)
    with store.store_connection(db_path) as db:
        check()
        rows = db.execute('''SELECT id, kind, key_enc, value_enc, source, retention FROM memories
            WHERE person_id=? AND project_id=? AND (expires_at IS NULL OR expires_at>?)
              AND EXISTS (SELECT 1 FROM people WHERE person_id=? AND active=1)
            ORDER BY id DESC''', (person_id, project, now, person_id)).fetchall()
        visible = [(row, vault.decrypt_text(row[2])) for row in rows if row[4] not in notes.PROJECT_HISTORICAL]
        steps = [(row, key) for row, key in visible if row[1] == 'fact' and key.startswith(notes.NEXT_STEP_PREFIX)]
        latest_step = steps[0] if steps else None
        if turn.note_id is not None:
            target = next(((row, key) for row, key in visible if row[0] == turn.note_id and row[1] in notes.KINDS), None)
        else:
            target = latest_step
        check()
        if target is None:
            return ('I found no matching active note in this project.' if turn.note_id is not None
                    else 'I found no open next step in this project.')
        row, key = target
        mid, kind, _, value_enc, _, retention = row
        if turn.action == 'pin':
            if retention != 'permanent':
                db.execute("""UPDATE memories SET retention='permanent',expires_at=NULL,revision=revision+1,updated_at=?
                    WHERE id=?""", (str(now), mid))
            return f'Pinned note #{mid}. It will stay available until you remove it.'
        if turn.action == 'replace':
            label = key.split(' · ', 1)[0]
            if kind != 'decision' or label != 'Decision':
                return 'Choose the note number of an automatic project decision.'
            replacement = note_key(label, turn.value)
            if replacement == key:
                return f'Note #{mid} already has that decision.'
            if any(other[0] != mid and other_key == replacement for other, other_key in visible):
                return 'That decision is already recorded in a different note. No notes changed.'
            db.execute('''UPDATE memories SET key_enc=?,value_enc=?,revision=revision+1,updated_at=?
                WHERE id=?''', (vault.encrypt_text(replacement), vault.encrypt_text(turn.value), str(now), mid))
            return f'Updated decision note #{mid}. It now contains the replacement.'
        if kind != 'fact' or not key.startswith(notes.NEXT_STEP_PREFIX):
            return 'Choose the note number of a next step.'
        if turn.note_id is None:
            said = turn.value.casefold().rstrip('.!').split()
            saved = vault.decrypt_text(value_enc).casefold().rstrip('.!').split()
            if saved[:1] == ['to']:
                saved = saved[1:]
            if said not in (['the', 'next', 'step'], ['our', 'next', 'step']) and not (
                    said and saved and said[1:] == saved[1:] and said[0] in (saved[0], saved[0] + 'ing', saved[0].removesuffix('e') + 'ing')):
                return 'I could not match that to the current next step. Use “complete note” with its number.'
        if target == latest_step:
            notes.close_older_steps(db, (candidate[0] for candidate, _ in steps if candidate[0] != mid), now)
        db.execute('UPDATE memories SET source=?,revision=revision+1,updated_at=? WHERE id=?',
                   (notes.PROJECT_COMPLETED, str(now), mid))
        return f'Completed next step #{mid}.'


def format_notes(records):
    lines = []
    for record in records:
        label = record['key'].split(' · ', 1)[0]
        lines.append(f"{label}: {record['value']} (saved note #{record['id']})")
    return '\n'.join(lines)


def briefing(person_id, project, *, db_path, now, check):
    """Gather each category separately so newer decisions cannot hide the open step."""
    from brain import notes

    sections = []
    for label, limit in (('Next step', 1), ('Decision', 3), ('Fix', 2)):
        check()
        rows = notes.retrieve(person_id, db_path=db_path, now=now, limit=limit, project_id=project,
                              label_prefix=label + ' · ', current_only=True)
        if rows:
            sections.append(format_notes(rows))
        elif label == 'Next step':
            sections.append('No open next step. What should happen next?')
    return '\n\n'.join([f'Project briefing · {project}', *sections])
