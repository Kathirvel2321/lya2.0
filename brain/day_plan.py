"""Read-only plans for independent local tasks with owner-supplied durations."""
from dataclasses import dataclass
import re

from brain import project_memory


BUDGET = re.compile(r'(?:(?:for|in|with) )?([0-9]{1,4}) *(h|hours?|m|mins?|minutes?)')
ESTIMATE = re.compile(r'^\[([0-9]{1,4}) *(m|mins?|minutes?|h|hours?)\]\s*(\[high\])?\s*(.+)$', re.I)
PROJECT_TAG = re.compile(r'^\[project ([a-z0-9_-]{1,64})\]\s*(.+)$', re.I | re.ASCII)


@dataclass(frozen=True)
class Task:
    id: int
    minutes: int
    high: bool
    title: str


def minutes(amount, unit):
    return int(amount) * (60 if unit.lower().startswith('h') else 1)


def limits(request):
    total, sep, estimate = request.partition(' assuming ')
    parsed = BUDGET.fullmatch(total or '60m')
    if not parsed or not 1 <= (budget := minutes(*parsed.groups())) <= 1440:
        raise ValueError('Choose 1 to 1440 minutes, for example “Plan my day for 90 minutes”.')
    if not sep:
        return budget, None
    parsed = BUDGET.fullmatch(estimate.removesuffix(' per task').removesuffix(' each'))
    if not parsed or not 1 <= (default := minutes(*parsed.groups())) <= 1440:
        raise ValueError('Give a duration for untimed tasks, for example “assuming 20 minutes each”.')
    return budget, default


def session_request(argument):
    name, sep, request = argument.casefold().partition(' for ')
    if not sep or not request or not re.fullmatch(project_memory.NAME, name, re.ASCII):
        raise ValueError('Try “Plan a session for project Atlas for 60 minutes”.')
    scope = name.replace(' ', '-')
    if len(scope) > 64:
        raise ValueError('Use a project ID of up to 64 characters.')
    return scope, *limits(request)


def select(tasks, budget, check):
    """0/1 knapsack. Prefer more high-priority tasks, then more tasks overall."""
    # For each exact duration retain the best (high count, total count, chosen IDs).
    best = {0: (0, 0, ())}
    for task in tasks:
        check()
        for used, (high, count, ids) in tuple(best.items()):
            end = used + task.minutes
            if end > budget:
                continue
            score = high + task.high, count + 1
            if end not in best or score > best[end][:2]:
                best[end] = (*score, ids + (task.id,))
    used = max(best, key=lambda m: (*best[m][:2], -m))
    return used, set(best[used][2])


def render(rows, budget, default, check, *, project=''):
    if not rows:
        if project:
            return f'No open tasks tagged [project {project}].'
        return 'No open tasks. Try “task add [20m] Review the prototype”.'
    timed, unestimated = [], []
    for row in rows:
        text = row['text']
        tag = PROJECT_TAG.fullmatch(text)
        if project and (not tag or tag[1].casefold() != project):
            continue
        text = tag[2] if tag else text
        prefix = f'[{tag[1]}] ' if tag and not project else ''
        match = ESTIMATE.fullmatch(text)
        if not match and default and not text.startswith('['):
            timed.append(Task(row['id'], default, False, prefix + text))
            continue
        if not match or not 1 <= (duration := minutes(match[1], match[2])) <= 1440:
            unestimated.append(row)
            continue
        timed.append(Task(row['id'], duration, bool(match[3]), prefix + match[4]))
    if project and not timed and not unestimated:
        return f'No open tasks tagged [project {project}].'
    timed.sort(key=lambda t: (not t.high, t.id))
    used, chosen = select(timed, budget, check)
    scheduled = [task for task in timed if task.id in chosen]
    remaining = [task for task in timed if task.id not in chosen]
    lines = [f'Suggested plan · {used} of {budget} minutes · {budget-used} free']
    if default:
        lines.append(f'Untimed tasks use {default} minutes each for this plan only.')
    offset = 0
    for task in scheduled[:10]:
        flag = ' [high]' if task.high else ''
        lines.append(f'{offset}–{offset+task.minutes} min · #{task.id}{flag} {task.title}')
        offset += task.minutes
    if len(scheduled) > 10:
        lines.append(f'Plus {len(scheduled)-10} more. Complete tasks and ask again for the next block.')
    if remaining:
        lines.append(f'Outside this plan ({len(remaining)}) · ' +
                     ', '.join(f'#{t.id} ({t.minutes} min)' for t in remaining[:8]))
    if unestimated:
        lines.append(f'No usable duration ({len(unestimated)}) · ' +
                     ', '.join(f"#{row['id']}" for row in unestimated[:8]))
        lines.append('Add “assuming 20 minutes each” to this request to include untimed tasks.')
    return '\n'.join(lines)
