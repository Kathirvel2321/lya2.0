"""Read when something should happen, such as "tomorrow at 6 PM" or "every Monday morning".

Fixed rules, never a model. A phrase is accepted only when every word of it is
understood, so an unknown date is asked about instead of being guessed.
"""
import calendar
from dataclasses import dataclass
import datetime
import re

from brain.retention import DATES, DAYS, MONTHS, SPOKEN, UNITS, clean, resolve

TEENS = 'thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
NUMBERS = {word: value for value, word in enumerate(UNITS + TEENS)} | {
    word: value for ten, name in enumerate(TENS, 2) for one in range(10)
    for value, word in [(ten * 10 + one, f'{name} {UNITS[one]}' if one else name)]} | {'a': 1, 'an': 1, 'a couple of': 2}
NUM = r'(?:\d{1,3}|' + '|'.join(sorted(NUMBERS, key=len, reverse=True)) + ')'
HOUR = r'(?:\d{1,2}|' + '|'.join(sorted(UNITS[1:], key=len, reverse=True)) + ')'
MINUTE = r'(?:[0-5]\d|oh \w+|' + '|'.join(sorted((w for w, n in NUMBERS.items() if 10 <= n < 60), key=len, reverse=True)) + ')'
HALF = r"(?: ?(?P<half>[ap])\.? ?m\b\.?)?"
PART = '(?P<part>morning|afternoon|evening|night)'
WEEKDAY = '(?:' + '|'.join(DAYS) + ')'
UNIT = r'(?P<unit>second|sec|minute|min|hour|hr|day|week)s?'
AT = r'(?P<at>(?:(?:at|by|around|about|exactly) )+)?'
STARTS = {'morning': 9, 'afternoon': 14, 'evening': 18, 'night': 21}  # Used when no clock time is given.
MORNING = 9

RULES = [(name, re.compile(pattern + r"(?![\w'])")) for name, pattern in (
    ('after', rf'(?:in|after) (?:(?P<n>half an?|half|{NUM}) {UNIT}(?:(?: and)? (?P<more>a half|{NUM} (?:minute|min)s?))?'
              rf'|(?P<whole>{NUM}) and a half (?P<unit2>hour|hr|minute|min|day|week)s?)(?: from now)?(?: time)?'),
    ('after', rf'(?P<n>half an?|{NUM}) {UNIT} from now'),
    ('tonight', r'(?:for )?tonight'),
    ('today', r'(?:for )?today'),
    ('today', rf'this {PART}'),
    ('tomorrow', r'(?:on |for )?(?P<word>(?:the )?day after tomorrow|tomorrow)'),
    ('weekday', rf'(?:(?:on|by|this|coming|this coming|on the coming) )?(?P<next>next )?(?P<weekday>{WEEKDAY})'),
    ('monthday', r'(?:on )?the (?P<day>\d{1,2})(?:st|nd|rd|th)'),
    ('clock', rf"{AT}(?P<hour>{HOUR})(?:[:.](?P<minute>[0-5]\d)| (?P<said>{MINUTE}))?{HALF}(?P<sharp> o'? ?clock)?(?: sharp)?"),
    ('past', rf'{AT}(?P<n>half|(?:a )?quarter|{NUM})(?: minutes?)? (?P<side>past|to) (?P<hour>{HOUR}){HALF}'),
    ('named', r'(?:at )?(?:12 )?(?P<name>noon|midday|midnight)'),
    ('part', rf'(?:(?:in the |at |early in the )(?P<lead>)|early )?{PART}'),
    ('odd', rf'every (?:(?:other|second|third|few|half(?: an)?|{NUM}) )?(?:second|minute|min|hour|hr)s?|hourly|fortnightly|'
            rf'every (?:other|second|third|few|{NUM}) (?:day|week|month|year|{WEEKDAY})s?'),
    ('daily', rf'(?:every ?day|each day|daily)|(?:every|each) (?:single )?{PART}'),
    ('days', r'(?:(?:every|each|on) )?(?P<group>weekdays?|weekends?|working days?)'),
    ('days', rf'(?P<every>every|each|on) (?P<list>{WEEKDAY}s?(?:(?:,? and|,) (?:every |on )?{WEEKDAY}s?)*)'),
    ('weekly', r'every week|weekly'),
    ('monthly', r'(?:of )?(?:every|each) month|monthly'),
    ('yearly', r'(?:every|each) year|yearly'),
)]
CLOCK = next(pattern for name, pattern in RULES if name == 'clock')
DAY_KINDS = {'today', 'tonight', 'tomorrow', 'weekday', 'monthday', 'date'}
REPEATS = {'daily', 'days', 'weekly', 'monthly', 'yearly'}


class Unclear(ValueError):
    """Why a phrase cannot be used: 'clock', 'date', 'past', 'odd' or 'mixed'."""


@dataclass(frozen=True)
class When:
    due: float
    repeat: str = ''  # Such as 'daily@08:00', 'days:0,3@09:00', 'monthly:5@09:00' or 'yearly:3-14@09:00'.
    other: str = ''   # The other half of the day, when "at 6" needed a guess.


def number(word):
    return int(word) if word.isdigit() else NUMBERS[word]


def dated(text):
    """A calendar date at the start of the text, as understood for saved notes."""
    lead = re.match(r'(?:on |by )?(?:the )?', text).end()
    found = [(kind, match) for kind, pattern in DATES if kind in ('iso', 'slash', 'named')
             if (match := pattern.match(text, lead))]
    return max(found, key=lambda pair: pair[1].end(), default=None)


def read(text, bare=False):
    """Return the parts of a phrase that is only about time, or None.

    A lone number is a time only when the caller has just asked for one.
    """
    text = re.sub(r'\b(?:tmrw|tmr|tomorow|tommorow|tommorrow)\b', 'tomorrow', clean(text)).strip(' ,.!:;')
    text = re.sub('|'.join(rf'\bthe {word}\b' for word in sorted(SPOKEN, key=len, reverse=True)),
                  lambda match: f'the {SPOKEN[match[0][4:]]}th', text)
    text = re.sub(r'\b(\d+)\.5 (?=hours?|days?|weeks?)', r'\1 and a half ', text)
    parts = {}
    while text:
        found = [(name, match) for name, pattern in RULES if (match := pattern.match(text))]
        if day := dated(text):
            found.append(('date', day))
        found = [(name, match) for name, match in found if allowed(name, match, parts, bare)]
        if not found:
            return None
        name, match = max(found, key=lambda pair: (pair[1][1] if pair[0] == 'date' else pair[1]).end())
        if name in parts:
            return None
        parts[name] = match
        text = text[(match[1] if name == 'date' else match).end():].lstrip(' ,')
    return parts if parts and not two_times(parts) else None


def two_times(parts):
    """True for "5 at midnight". "12:00 midnight" is one time said twice."""
    clock = parts.get('clock')
    if clock and 'named' in parts and number(clock['hour']) == 12 and not clock['said'] and clock['minute'] in (None, '00'):
        return 'past' in parts
    return len({'clock', 'past', 'named'} & set(parts)) > 1


def allowed(name, match, parts, bare):
    if name == 'clock':
        return bool(bare or match['at'] or match['minute'] or match['half'] or match['sharp']
                    or {'part', 'tonight'} & set(parts))
    if name == 'part':  # "enjoy the morning" is not a time, "tomorrow morning" and "morning 7" are.
        return bool(match['lead'] is not None or parts or CLOCK.match(match.string[match.end():].lstrip()))
    if name == 'days' and match.groupdict().get('list'):  # "on Monday" is one day, "on Mondays" repeats.
        return match['every'] != 'on' or match['list'].endswith('s')
    if name == 'days':  # "enjoy my weekend" is not a time, "weekends at 9" is.
        return ' ' in match[0].replace('working day', '') or match['group'].endswith('s')
    return True


def clock_of(parts):
    """Return (hour, minute, 'a' | 'p' | '' when it was not said)."""
    if 'named' in parts:
        return (0, 0, 'a') if parts['named']['name'] == 'midnight' else (12, 0, 'p')
    match = parts.get('clock') or parts.get('past')
    if match is None:
        return None
    hour, half = number(match['hour']), match['half'] or ''
    if 'past' in parts:
        word = match['n']
        minute = 30 if word == 'half' else 15 if word.endswith('quarter') else number(word)
        if not 0 < minute < 60:
            raise Unclear('clock')
        if match['side'] == 'to':
            hour, minute = (hour - 1) or 12, 60 - minute
            if hour == 11 and half:  # "quarter to 12 pm" is still the morning.
                half = {'a': 'p', 'p': 'a'}[half]
    else:
        said = match['minute'] or match['said'] or '0'
        minute = number(said.removeprefix('oh '))
        if match['hour'].isdigit() and len(match['hour']) == 2 and match['hour'][0] == '0' and not half:
            half = 'a' if hour else ''
    if hour > 23 or half and not 1 <= hour <= 12:
        raise Unclear('clock')
    if half:
        hour = hour % 12 + 12 * (half == 'p')
    elif hour == 0 or hour > 12:
        half = 'p' if hour else 'a'
    return hour, minute, half


def clock_said(parts):
    """True when the owner said AM, PM or a 24-hour time."""
    try:
        clock = clock_of(parts)
    except Unclear:
        return True
    return clock is None or bool(clock[2])


def span(match):
    """The length of "in an hour and a half", in seconds."""
    sizes = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400, 'w': 604800}
    part = match.groupdict()
    if part.get('whole'):
        return (number(part['whole']) + .5) * sizes[part['unit2'][0]], part['unit2'][0]
    size, word = sizes[part['unit'][0]], part['n']
    length = size / 2 if word.startswith('half') else number(word) * size
    if part.get('more'):
        length += size / 2 if part['more'] == 'a half' else number(re.sub(r' min.*', '', part['more'])) * 60
    return length, part['unit'][0]


def day_named(parts, today):
    """Return (the day that was named or None, True when it may also mean a week later)."""
    if 'today' in parts or 'tonight' in parts:
        return today, False
    if 'tomorrow' in parts:
        return today + datetime.timedelta(days=1 + ('after' in parts['tomorrow']['word'])), False
    if 'weekday' in parts:
        match = parts['weekday']
        ahead = (DAYS[match['weekday']] - today.weekday()) % 7
        if match['next']:  # The one in next week, but never tomorrow: people would say "tomorrow".
            ahead = 7 - today.weekday() + DAYS[match['weekday']]
            ahead += 7 * (ahead == 1)
        return today + datetime.timedelta(days=ahead), not match['next']
    if 'monthday' in parts:
        wanted = int(parts['monthday']['day'])
        for ahead in range(12):
            year, month = today.year + (today.month - 1 + ahead) // 12, (today.month - 1 + ahead) % 12 + 1
            if wanted <= calendar.monthrange(year, month)[1] and datetime.date(year, month, wanted) >= today:
                return datetime.date(year, month, wanted), False
        raise Unclear('date')
    if 'date' in parts:
        try:
            day = resolve(*parts['date'], today)
        except (ValueError, OverflowError):
            raise Unclear('date') from None
        if day is None:
            raise Unclear('past')
        return day, False
    return None, False


def rule_of(parts, today):
    """Return how it repeats, without the clock time."""
    kinds = REPEATS & set(parts)
    if not kinds:
        return ''
    if len(kinds) > 1:
        raise Unclear('mixed')
    kind, days = kinds.pop(), DAY_KINDS & set(parts)
    if kind == 'daily':
        if days:
            raise Unclear('mixed')
        return 'daily'
    if kind == 'days':
        if days:
            raise Unclear('mixed')
        part = parts['days'].groupdict()
        if group := part.get('group'):
            return 'days:5,6' if group.startswith('weekend') else 'days:0,1,2,3,4'
        return 'days:' + ','.join(map(str, sorted({DAYS[name] for name in re.findall(WEEKDAY, part['list'])})))
    day, _ = day_named(parts, today)
    if day is None:
        raise Unclear('date')
    return f'days:{day.weekday()}' if kind == 'weekly' else f'monthly:{day.day}' if kind == 'monthly' else \
        f'yearly:{day.month}-{day.day}'


def happens(rule, day):
    kind, _, detail = rule.partition(':')
    if kind == 'days':
        return str(day.weekday()) in detail.split(',')
    if kind == 'yearly' and day.month != int(detail.split('-')[0]):
        return False
    if kind in ('monthly', 'yearly'):  # The 31st means the last day of a shorter month.
        return day.day == min(int(detail.split('-')[-1]), calendar.monthrange(day.year, day.month)[1])
    return True


def next_time(repeat, after):
    """The first moment after the given time at which a repeating reminder is due."""
    rule, _, clock = repeat.partition('@')
    start, clock = datetime.date.fromtimestamp(after), datetime.time.fromisoformat(clock)
    return next(due for ahead in range(400) if happens(rule, day := start + datetime.timedelta(days=ahead))
                if (due := datetime.datetime.combine(day, clock).timestamp()) > after)


def settle(parts, now, near=None):
    """Turn parts into a When. Give near, an earlier due time, to change only what was said."""
    if 'odd' in parts:
        raise Unclear('odd')
    current = datetime.datetime.fromtimestamp(now)
    today = current.date()
    if 'after' in parts:
        length, unit = span(parts['after'])
        if unit in 'dw' and len(parts) > 1:  # "in 3 days at 5 PM"
            parts = {name: match for name, match in parts.items() if name != 'after'}
            if (DAY_KINDS | REPEATS) & set(parts):
                raise Unclear('mixed')
            return at(parts, today + datetime.timedelta(seconds=length), False, now)
        if len(parts) > 1 or not length:
            raise Unclear('mixed')
        return When(now + length)
    rule = rule_of(parts, today)
    if rule:
        clock, part = clock_of(parts), part_of(parts)
        if clock is None:
            if part is None and rule.startswith('da'):  # Daily or on weekdays: the time matters, so ask.
                raise Unclear('clock')
            clock = (STARTS[part] if part else MORNING, 0, 'p')
        shift, hour, other = hours(clock, part)[0]
        repeat = f'{rule}@{hour:02}:{clock[1]:02}'
        return When(next_time(repeat, now), repeat, other)
    day, weekly = day_named(parts, today)
    if near is not None and day is None:
        before = datetime.datetime.fromtimestamp(near)
        try:  # "Make it 7" keeps the day and the half of the day.
            return at(parts, before.date(), False, now, 'p' if before.hour >= 12 else 'a')
        except Unclear:
            pass
    if near is not None and clock_of(parts) is None and part_of(parts) is None:
        before = datetime.datetime.fromtimestamp(near)
        due = datetime.datetime.combine(day, before.time()).timestamp()
        if due <= now:
            raise Unclear('past')
        return When(due)
    return at(parts, day, weekly, now)


def part_of(parts):
    if 'tonight' in parts:
        return 'night'
    return next((match['part'] for name in ('part', 'today', 'daily')
                 if (match := parts.get(name)) and match.groupdict().get('part')), None)


def hours(clock, part):
    """Possible (days later, hour, the other half of the day) for a clock time, the likely one first."""
    hour, minute, half = clock

    def said(value):
        return f"{value % 12 or 12}{f':{minute:02}' if minute else ''} {'PM' if value % 24 >= 12 else 'AM'}"
    if half:
        return [(0, hour, '')]
    if part == 'morning':
        return [(0, hour % 12, '')]
    if part == 'night' and (hour == 12 or hour < 5):
        return [(1, hour % 12, '')]
    if part:
        return [(0, hour % 12 + 12, '')]
    early, late = (0, hour % 12, said(hour % 12 + 12)), (0, hour % 12 + 12, said(hour % 12))
    return [early, late] if 7 <= hour <= 11 else [late, early]


def at(parts, day, weekly, now, half=''):
    """Find the moment for a day and clock time. A missing day means the next time the clock shows it."""
    clock, part = clock_of(parts), part_of(parts)
    today = datetime.date.fromtimestamp(now)
    if clock is None:
        if part is None and day == today and not weekly:
            raise Unclear('clock')
        clock = (STARTS[part] if part else MORNING, 0, 'p')

    def moment(date, choice):
        shift, hour, other = choice
        return datetime.datetime.combine(date + datetime.timedelta(days=shift),
                                         datetime.time(hour, clock[1])).timestamp(), other
    if half and not clock[2] and not part:
        clock = (clock[0] % 12 + 12 * (half == 'p'), clock[1], half)
    choices = hours(clock, part)
    midnight = clock[:2] == (0, 0)
    if day is None or day == today:
        late = [(1, hour, other) for _, hour, other in choices] if day is None or midnight else []
        later = sorted(found for found in (moment(today, choice) for choice in choices + late) if found[0] > now)
        # "At 2" in the evening means tomorrow afternoon, not the middle of the night.
        awake = [found for found in later if not found[1] or datetime.datetime.fromtimestamp(found[0]).hour >= 5]
        if awake:
            due, other = awake[0]
            return When(due, '', '' if datetime.date.fromtimestamp(due) == today else other)
        if weekly:
            day = today + datetime.timedelta(days=7)
        else:
            raise Unclear('past')
    due, other = moment(day, choices[0])
    if due <= now:
        raise Unclear('past')
    return When(due, '', other)


def say_clock(stamp):
    moment = datetime.datetime.fromtimestamp(stamp)
    if moment.hour in (0, 12) and not moment.minute:
        return 'noon' if moment.hour else 'midnight'
    return f"{moment.hour % 12 or 12}{f':{moment.minute:02}' if moment.minute else ''} {'PM' if moment.hour >= 12 else 'AM'}"


def say_day(stamp, now):
    day, today = datetime.date.fromtimestamp(stamp), datetime.date.fromtimestamp(now)
    ahead = (day - today).days
    if ahead in (-1, 0, 1):
        return ('yesterday', 'today', 'tomorrow')[ahead + 1]
    return (f'on {calendar.day_name[day.weekday()]}, {day.day} {calendar.month_name[day.month]}'
            + (f' {day.year}' if day.year != today.year else ''))


def say(due, now, repeat=''):
    """The time in LYA's words, such as "tomorrow at 6 PM" or "every Monday at 9 AM"."""
    if not repeat:
        midnight = say_clock(due) == 'midnight'  # It closes the day before, as people say it.
        day = say_day(due - 60 * midnight, now)
        return f"{'tonight' if midnight and day == 'today' else day} at {say_clock(due)}"
    kind, _, detail = repeat.partition('@')[0].partition(':')
    if kind == 'days':
        names = [calendar.day_name[int(number)] for number in detail.split(',')]
        words = {'0,1,2,3,4': 'every weekday', '5,6': 'every Saturday and Sunday'}.get(
            detail, 'every ' + (', '.join(names[:-1]) + ' and ' if names[1:] else '') + names[-1])
    elif kind == 'monthly':
        words = f'on day {detail} of every month'
    elif kind == 'yearly':
        month, day = map(int, detail.split('-'))
        words = f'every year on {day} {calendar.month_name[month]}'
    else:
        words = 'every day'
    return f'{words} at {say_clock(due)}'
