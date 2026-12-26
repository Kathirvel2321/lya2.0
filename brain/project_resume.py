"""Project recap and owner-approved next steps in the connected Notion page."""
from dataclasses import dataclass
import re

from brain import day_plan, filing, notes, project_memory, project_sources, tasks
from security import vault
from storage import places, store


APPROVE = re.compile(r"(?:save (?:it|that)(?: as (?:the |my )?next step)?|save the next step)", re.I)


@dataclass(frozen=True)
class Proposal:
    project: str
    person: str
    owner_binding: str
    expires: float
    task_id: int
    task_text: str
    title: str
    focus: str | None
    page: str


def handle(brain, text, scope, check, commit_check=None, *, verified=True):
    """Return (reply, evidence), or let the next local or public route handle the turn."""
    from brain.core import NO, WAIT, YES

    core = brain.core
    waiting = core.waiting if 'project_resume' in (core.waiting or {}) else None
    if waiting or scope is not None:
        core.waiting = None
    if scope is not None:
        if not verified:
            raise PermissionError('Verify owner to review your project.')
        core.advised = None
        core.story = ''
        brain.skill_state.clear()
        return review(brain, text, scope, check, WAIT)
    if not waiting:
        return None

    words = ' '.join(text.split()).strip(' .!?')
    if NO.fullmatch(words):
        return 'Okay. I saved nothing.', []
    if not (YES.fullmatch(words) or APPROVE.fullmatch(words)):
        return None
    proposal = waiting['project_resume']
    if not verified or brain.session.person_id != proposal.person or brain.session.owner_binding != proposal.owner_binding:
        raise PermissionError('Verify again and ask for a fresh project recap.')
    if brain.clock() >= proposal.expires:
        return 'That next-step proposal expired. Ask where we left off again.', []
    return save(brain, proposal, check, commit_check or check), []


def connected_page(brain, person):
    chosen = places.choices(brain.db_path)
    setup = chosen.get('notion') or {}
    return places.notion(chosen) if setup.get('person') == person else None


def shareable(project, title):
    text = f'{project.replace("-", " ")} {title}'
    return not (project_memory.SENSITIVE.search(text) or filing.SECRET.search(text)
                or filing.private_reason(text, 'Next step'))


def review(brain, text, scope, check, wait):
    person = brain._authorize('memory_read', text)
    if brain._authorize('tasks', text) != person:
        raise PermissionError('Owner access changed.')
    check()
    now = brain.clock()
    location = dict(db_path=brain.db_path, now=now)
    focus = None if scope else project_memory.latest_project(person, legacy=False, **location)
    project = scope or focus or project_memory.latest_project(person, **location)
    if not project:
        return 'Which project are we continuing? Say “Where did we leave off on project Atlas?”', []
    store.normalize_project_id(project)

    def records(label, limit):
        check()
        return notes.retrieve(person, project_id=project, current_only=True, limit=limit,
                              label_prefix=f'{label} · ' if label else '', **location)

    current = records('Next step', 1)
    evidence = current + records('Decision', 3) + records('Fix', 2)
    if not evidence:
        evidence = records('', 4)  # Older or manually recorded notes can still be recalled.
    check()
    problems = []
    vault_rows, notion_rows = [], []
    try:
        vault_rows = project_sources.vault_notes(project, check)
    except (OSError, ValueError):
        problems.append('The configured Obsidian vault could not be read.')
    check()
    page = connected_page(brain, person)
    if page:
        try:
            notion_rows = project_sources.notion_notes(page, project, check)
        except places.PlaceUnavailable as problem:
            problems.append(f'Notion could not be read. {problem}')
    else:
        problems.append('Connect Notion for the verified owner on Desktop to save a next step.')
    check()
    open_tasks = []
    for row in tasks.list_tasks(person, db_path=brain.db_path):
        tag = day_plan.PROJECT_TAG.fullmatch(row['text'])
        if tag and tag[1].casefold() == project:
            task = tag[2]
            estimate = day_plan.ESTIMATE.fullmatch(task)
            open_tasks.append((not (estimate and estimate[3]), row, estimate[4] if estimate else task))
    open_tasks.sort(key=lambda task: (task[0], task[1]['id']))

    lines = [f'Project recap for {project}']
    if evidence:
        lines.append(project_memory.format_notes([{**row, 'value': row['value'][:400]} for row in evidence]))
    for name, rows in (('Obsidian', vault_rows), ('Notion', notion_rows)):
        rows = [(kind, value) for kind, value in rows if kind != 'Completed next step']
        if rows:
            step = project_sources.active_step(rows)
            recent = list(dict.fromkeys((kind, value) for kind, value in reversed(rows) if kind != 'Next step'))[:3]
            details = ([('Next step', step)] if step else []) + recent
            lines.append(name + '\n' + '\n'.join(f'{kind} · {value[:350]}' for kind, value in details))
    if not (evidence or vault_rows or notion_rows):
        lines.append('No matching saved project notes were found in the sources I could read.')
    if open_tasks:
        lines.append(f'Open project tasks ({len(open_tasks)})\n' +
                     '\n'.join(f"#{row['id']} {title}" for _, row, title in open_tasks[:6]))
    else:
        lines.append(f'No open tasks tagged [project {project}].')
    lines.extend(problems)
    completed = project_sources.completed_steps(notion_rows)
    candidate = next(((row, title) for _, row, title in open_tasks
                      if title.casefold() not in completed and shareable(project, title)), None)
    if current or project_sources.active_step(vault_rows) or project_sources.active_step(notion_rows):
        lines.append('The next step above is already saved.')
    elif candidate and not problems:
        row, title = candidate
        check()
        proposal = Proposal(project, person, brain.session.owner_binding, min(now + wait, brain.session.verified_until),
                            row['id'], row['text'], title, focus, page.page)
        core_question = f'I suggest “{title}” as the next step for {project}. Should I save it in Notion?'
        lines.append(core_question)
        check()
        brain.core.waiting = {'project_resume': proposal}
    elif not problems and open_tasks:
        lines.append('I found no open project task suitable to share with Notion.')
    elif not problems:
        lines.append('Which task should come next?')
    return '\n\n'.join(lines), evidence


def save(brain, proposal, check, commit_check):
    from security.owner_push import binding

    # The owner-approved Notion connection authorizes the destination. This yes authorizes one task.
    command = f'project {proposal.project}: remember next step = {proposal.title}'
    if brain._authorize('memory_write', command) != proposal.person:
        raise PermissionError('Owner access changed.')
    check()

    def still_current(db):
        if db.execute("SELECT 1 FROM people WHERE person_id=? AND role='admin' AND active=1",
                      (proposal.person,)).fetchone() is None:
            raise PermissionError('Owner access changed.')
        if proposal.owner_binding:
            owner = store.owner_passkey_in(db)
            if not owner or binding(owner) != proposal.owner_binding:
                raise PermissionError('Owner verification changed.')
        if proposal.focus is not None:
            row = db.execute('SELECT project_id FROM project_focus WHERE person_id=?', (proposal.person,)).fetchone() \
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_focus'").fetchone() else None
            if (row[0] if row else '') != proposal.focus:
                raise ValueError('The active project changed. Ask for a new recap.')
        task = db.execute('SELECT text_enc FROM tasks WHERE person_id=? AND id=? AND done=0',
                          (proposal.person, proposal.task_id)).fetchone()
        if not task or vault.decrypt_text(task[0]) != proposal.task_text:
            raise ValueError('That task changed or was completed. Ask for a new recap.')
        step = db.execute('''SELECT 1 FROM memories WHERE person_id=? AND project_id=? AND kind='fact'
                            AND source NOT IN (?,?) AND (expires_at IS NULL OR expires_at>?)
                            AND substr(lya_decrypt(key_enc),1,?)=? LIMIT 1''',
                          (proposal.person, proposal.project, *notes.PROJECT_HISTORICAL, brain.clock(),
                           len(notes.NEXT_STEP_PREFIX), notes.NEXT_STEP_PREFIX)).fetchone()
        if step:
            raise ValueError('A next step was saved since this proposal. Ask for a new recap.')

    def active():
        commit_check()
        if brain.clock() >= proposal.expires:
            raise ValueError('That next-step proposal expired. Ask for a new recap.')

    def approved_page():
        page = connected_page(brain, proposal.person)
        if not page or page.page != proposal.page:
            raise ValueError('The approved Notion page changed. Ask for a new recap.')
        return page

    writing = False
    try:
        with places.notion_write_lock(brain.db_path):
            active()
            page = approved_page()
            notion_rows = project_sources.notion_notes(page, proposal.project, check)
            if project_sources.active_step(notion_rows):
                raise ValueError('A next step was saved in Notion since this proposal. Ask for a new recap.')
            if proposal.title.casefold() in project_sources.completed_steps(notion_rows):
                raise ValueError('That step is already complete in Notion. Ask for a new recap.')
            if project_sources.active_step(project_sources.vault_notes(proposal.project, check)):
                raise ValueError('A next step was saved in Obsidian since this proposal. Ask for a new recap.')
            with store.store_connection(brain.db_path, read_only=True) as db:
                still_current(db)
            page = approved_page()
            if not shareable(proposal.project, proposal.title):
                raise ValueError('The suggested task contains details I cannot share with Notion.')
            check()
            active()
            line = f'{brain.librarian.today():%Y-%m-%d} | Next step | [project {proposal.project}] {proposal.title}'
            writing = True
            block = page.add_todo(line)
            check()
            if not page.confirmed_todo(block, line):
                raise places.PlaceUnavailable('Notion did not confirm the saved task.')
    except PermissionError:
        raise
    except (places.PlaceUnavailable, OSError, ValueError) as problem:
        if writing:
            return 'I could not confirm the Notion save. Check the project recap before trying again.'
        reason = str(problem) if isinstance(problem, (ValueError, places.PlaceUnavailable)) else 'A project source was unavailable.'
        return f'{reason} No next step was sent to Notion.'
    return f'Saved the next step for {proposal.project} in Notion.'
