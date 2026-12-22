"""Desktop-only lookup of explicit dated Markdown facts. Never infer from file dates."""
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import re
import unicodedata

from brain import obsidian


FIELDS = {
    'Colour': 'color colour shade நிறம் நிற நிறத்தை வண்ணம் கலர் niram nera vannam coloru colouru kalar',
    'Location': 'location located place where site இடம் எங்கே எங்கு எங்க இடத்தில் idam edam edathula idathula enga enge engay locationla',
    'Count': 'count number quantity many total எண்ணிக்கை எத்தனை ennikkai ennikai ethana ethanai eththanai evlo evvalavu',
    'Lead': 'lead leader leads leading heads incharge தலைமை தலைவர் பொறுப்பாளர் பொறுப்பு வழிநடத்துகிறார்கள் வழிநடத்தியது thalaivar thalaivi thalaimai poruppu poruppula poruppalar nadathuranga leadu',
    'Status': 'status state நிலை நிலவரம் nilai nilavaram',
    'Decision': 'decision decided முடிவு mudivu',
    'Deadline': 'deadline due காலக்கெடு kedu',
    'Blocker': 'blocker blocked blocking தடை thadai',
    'Fix': 'fix fixed solution தீர்வு theervu',
    'Next step': 'next அடுத்த adutha',
}
SUFFIXES = ('இன்', 'யின்', 'வின்', 'க்கான', 'க்குரிய', 'க்கு', 'க்குத்', 'வை', 'யை', 'இல்',
            'யில்', 'வில்', 'உடைய', 'oda', 'udaya', 'la', 'ku', 'ukku', 'kkaana', 'in')
STAMP = re.compile(r'(?<!\d)[0-9]{4}-[0-9]{2}-[0-9]{2}(?!\d)')
RELATIVE = set(('yesterday tomorrow last previous before after ago week month year '
                'january february march april may june july august september october november december '
                'monday tuesday wednesday thursday friday saturday sunday '
                'நேற்று நாளை கடந்த netru nethu naalai pona').split())


def tokens(text):
    folded = unicodedata.normalize('NFC', text.casefold())
    return ''.join(ch if unicodedata.category(ch)[0] in 'LMN' else ' ' for ch in folded).split()


def forms(end):
    # Tamil case endings sometimes replace the final pulli or short u.
    variants = {end, *(end + suffix for suffix in SUFFIXES)}
    if end.endswith('ம்'):
        variants.update(end[:-2] + suffix for suffix in ('த்தின்', 'த்தில்', 'த்தை', 'த்துக்கு'))
    elif end.endswith(('்', 'ு')):
        variants.update(end[:-1] + suffix for suffix in ('ின்', 'ை', 'ில்', 'ுக்கு'))
    elif end.endswith('ை'):
        variants.update(end + suffix for suffix in ('க்குத்', 'க்கு', 'யின்'))
    return variants


FIELD_WORDS = {word: field for field, names in FIELDS.items()
               for name in names.split() for word in forms(name)}


@dataclass(frozen=True)
class Reply:
    state: str
    text: str


def _subjects(words, check, *, exact=False):
    """Keep separate mentions, dropping only shorter names inside longer matches."""
    hits = {}
    for source, lines, _ in obsidian.read_notes(obsidian._vault_root(), check):
        check()
        if not lines:
            continue
        names = [Path(source).stem]
        start = 0
        if lines[0].startswith('# '):
            names.append(lines[0][2:])
            start += 1
        if start < len(lines) and lines[start].casefold().startswith('aliases:'):
            names.extend(lines[start].split(':', 1)[1].split(' / '))
            start += 1
        for name in names:
            key = tokens(name)
            if not key or len(key) > len(words):
                continue
            if exact and key != words:
                continue
            endings = {key[-1]} if exact else forms(key[-1])
            for left in range(len(words) - len(key) + 1):
                right = left + len(key)
                if words[left:right-1] != key[:-1] or words[right-1] not in endings:
                    continue
                span = left, right
                # Four sources suffice to reject a broad match without retaining the vault.
                group = hits.setdefault(span, {})
                if len(group) < 4:
                    group[source] = lines[start:]
    choices, covered = {}, set()
    for (left, right), group in hits.items():
        if any(a <= left and right <= b and b-a > right-left for a, b in hits):
            continue
        choices.update(group)
        covered.update(range(left, right))
    return choices, set(word for i, word in enumerate(words) if i not in covered)


_LABELS = {label: field for field, names in FIELDS.items()
           for label in (field.casefold(), *names.split())}


def _cutoff(text, today):
    if text in ('today', 'இன்று', 'indru', 'innaiku'):
        return today
    if text in ('yesterday', 'நேற்று', 'netru', 'nethu'):
        return today - timedelta(days=1)
    count = re.fullmatch(r'(a|one|[1-9][0-9]{0,3}) (day|week)s? ago', text)
    if count:
        units = 1 if count[1] in ('a', 'one') else int(count[1])
        return today - timedelta(days=units * (7 if count[2] == 'week' else 1))
    if STAMP.fullmatch(text):
        when = date.fromisoformat(text)
        if when <= today:
            return when
    raise ValueError


def report(query, *, today, changes, check):
    """Read one exact note and compare its dated values at two local day boundaries."""
    name, sep, period = query.casefold().rpartition(' since ' if changes else ' as of ')
    if not sep and not changes:
        name, period = query, 'today'
    words = tokens(name)
    help_reply = Reply('help', 'Try “Obsidian changes Atlas since yesterday” or '
                       '“Obsidian snapshot Atlas as of 2026-01-01”. Use a date through today.')
    if not words or len(words) > 80 or len(query) > 500:
        return help_reply
    try:
        cutoff = _cutoff(period, today)
    except (ValueError, OverflowError):
        return help_reply
    choices, _ = _subjects(words, check, exact=True)
    check()
    if not choices:
        return Reply('absent', 'I could not find a note with that exact title, filename or alias.')
    if len(choices) != 1:
        return Reply('clarify', 'Several notes match. Use a unique note title or alias.')
    source, lines = next(iter(choices.items()))
    # Retain only the latest evidence per field at each boundary, even for unsorted notes.
    before, current = {}, {}
    for line in lines:
        check()
        stamp, _, rest = line.removeprefix('- ').partition('|')
        label, bar, value = rest.partition('|')
        field = _LABELS.get(label.strip().casefold())
        if not field:
            continue
        stamp = stamp.strip()
        try:
            if not STAMP.fullmatch(stamp):
                raise ValueError
            day = date.fromisoformat(stamp)
        except ValueError:
            return Reply('invalid', 'A matching entry has an invalid date. Check ' + source)
        if day > (today if changes else cutoff):
            continue
        if not bar or not value.strip() or len(line) > 400:
            return Reply('invalid', 'A matching entry is incomplete or too long. Check ' + source)
        for target in (before, current) if changes and day <= cutoff else (current,):
            if field not in target or day > target[field][0]:
                target[field] = (day, {value.strip()})
            elif day == target[field][0]:
                target[field][1].add(value.strip())
    if not current:
        return Reply('absent', 'I found no dated fields for that period in ' + source)
    if any(len(values) > 1 for group in (before, current) for _, values in group.values()):
        return Reply('conflict', 'Entries disagree for the same date. Check ' + source)

    heading = f'Changes from {cutoff} to {today}' if changes else f'Snapshot as of {cutoff}'
    rows = []
    for field in FIELDS:
        if field not in current:
            continue
        day, values = current[field]
        value = next(iter(values))
        if changes and field in before:
            previous_day, previous = before[field]
            if previous == values:
                continue
            rows.append(f'{field} · {previous_day} {next(iter(previous))} → {day} {value}')
        else:
            prefix = 'New · ' if changes else ''
            rows.append(f'{prefix}{field} · {day} {value}')
    if not rows:
        rows.append('No net changes in the recorded fields.')
    body = '\n'.join([heading, 'Obsidian · ' + source, *rows])
    if len(body) > 8000:
        return Reply('help', 'This report exceeds the desktop panel limit. Ask for one field with Obsidian timeline.')
    return Reply('matches', body)


def lookup(query, *, today, timeline, check):
    if not query or len(query) > 500:
        return Reply('help', 'Ask about one subject and field, for example “Obsidian answer Atlas status”.')
    dates = STAMP.findall(query)
    date_help = Reply('help', 'Use one date through today in YYYY-MM-DD form, or omit it for the latest entry.')
    try:
        when = date.fromisoformat(dates[0]) if dates else today
    except ValueError:
        return date_help
    if len(dates) > 1 or when > today:
        return date_help
    words = tokens(STAMP.sub(' ', query))
    if len(words) > 80:
        return Reply('help', 'Please shorten the question to one subject and field.')
    choices, other = _subjects(words, check)
    check()
    if other & RELATIVE or any(ch.isdigit() for word in other for ch in word):
        return date_help
    absent = Reply('absent', 'I found no matching dated fact in the notes I could read.')
    if not choices:
        return absent
    if other & {'and', 'or', 'versus', 'vs', 'மற்றும்'} and len(choices) == 1:
        return Reply('help', 'Ask about just one subject and field at a time.')
    if len(choices) > 3:
        return Reply('clarify', 'Several notes match. Please use a more specific project name.')
    if len(choices) > 1:
        return Reply('clarify', 'Which note did you mean?\n' + '\n'.join(sorted(choices)))
    fields = {FIELD_WORDS[word] for word in other if word in FIELD_WORDS}
    if len(fields) != 1:
        return Reply('help', 'Ask for one field from this list. ' + ', '.join(FIELDS))
    field = fields.pop()
    labels = {field.casefold(), *FIELDS[field].split()}
    source, lines = next(iter(choices.items()))
    history = {}
    for line in lines:
        stamp, sep, rest = line.removeprefix('- ').partition('|')
        key, bar, value = rest.partition('|')
        if not sep or key.strip().casefold() not in labels:
            continue
        if not bar:
            return Reply('invalid', 'A matching entry is incomplete. Check ' + source)
        stamp = stamp.strip()
        try:
            if not STAMP.fullmatch(stamp):
                raise ValueError
            day = date.fromisoformat(stamp)
        except ValueError:
            return Reply('invalid', 'A matching entry has an invalid date. Check ' + source)
        if day <= when:
            history.setdefault(day, set()).add(line)
    if not history:
        return absent
    days = sorted(history, reverse=True)[:5 if timeline else 1]
    if any(len(history[day]) != 1 for day in days):
        return Reply('conflict', 'Entries disagree for the same date. Check ' + source)
    evidence = [next(iter(history[day])) for day in days]
    if any(not line.split('|', 2)[2].strip() or len(line) > 400 for line in evidence):
        return Reply('invalid', 'A matching value is blank or too long. Check ' + source)
    return Reply('matches', '\n'.join(['Obsidian · ' + source, *evidence]))
