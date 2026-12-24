"""Decide how long a spoken note is useful. Fixed rules plus a small local model.

Lasting facts stay until the owner says forget. Dated events go a week after
they are over. Passing details go sooner. The model is a table of word weights
trained by tools/train_retention.py on invented sentences. Notes are never sent
anywhere, and an unclear note is always kept.
"""
import calendar
from dataclasses import dataclass
import datetime
import functools
import json
import math
from pathlib import Path
import re

MODEL = Path(__file__).with_name('retention_model.json')
KINDS = ('lasting', 'season', 'moment')
AFTER_EVENT = 7  # Days a finished event is kept, so "how was my exam" still works.
# Keep a note when the chance that it is lasting is at least this. A date is itself a
# sign of a passing event, so an undated note needs stronger proof before it can expire.
UNSURE, UNSURE_DATED = 0.05, 0.35

MONTHS = {name.lower(): number for number in range(1, 13)
          for name in (calendar.month_name[number], calendar.month_abbr[number])} | {'sept': 9}
DAYS = {name.lower(): number for number, name in enumerate(calendar.day_name)}
UNITS = 'zero one two three four five six seven eight nine ten eleven twelve'.split()
ORDINALS = ('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth '
            'fifteenth sixteenth seventeenth eighteenth nineteenth twentieth').split()
SPOKEN = {word: number for number, word in enumerate(ORDINALS, 1)} | {
    f'twenty {word}': 20 + number for number, word in enumerate(ORDINALS[:9], 1)} | {'thirtieth': 30, 'thirty first': 31}
MONTH = '(?P<month>' + '|'.join(sorted(MONTHS, key=len, reverse=True)) + r')\b\.?'
DAY = r'(?P<day>\d{1,2})(?:st|nd|rd|th)?'
YEAR = r'(?:,? (?P<year>(?:19|20)\d\d))?'
COUNT = r'(?P<count>\d{1,3}|an?|' + '|'.join(UNITS[1:]) + '|couple of|few)'
WEEKDAY = '(?P<weekday>' + '|'.join(DAYS) + ')'
DATES = [(name, re.compile(pattern)) for name, pattern in (
    ('iso', r'\b(?P<year>20\d\d)-(?P<month>\d\d)-(?P<day>\d\d)\b'),
    ('slash', r'\b(?P<day>\d{1,2})[/.](?P<month>\d{1,2})(?:[/.](?P<year>20\d\d|\d\d))?\b(?! ?(?:am|pm|a\.m|p\.m))'),
    ('named', rf'\b{DAY} (?:of )?{MONTH}{YEAR}'),
    ('named', rf'\b{MONTH} {DAY}\b(?!:){YEAR}'),
    ('relative', r'\b(?P<word>day after tomorrow|tomorrow|today|tonight|this (?:morning|afternoon|evening|weekend|week|month|year)'
                 r'|next (?:weekend|week|month|year))\b'),
    ('weekday', rf'\b(?:(?P<next>next) )?{WEEKDAY}\b'),
    ('count', rf'\b(?:in|after|within|for|next) (?:the (?:next )?|a )?{COUNT} (?P<unit>day|week|month|year)s?\b'),
    ('month', rf'\b(?:in|by|until|till|this|next|end of|during) {MONTH}{YEAR}(?! \d)'),
    ('festival', r'\b(?:diwali|deepavali|pongal|christmas|xmas|new year|eid|ramadan|holi|onam|easter|navratri|dussehra)\b'),
)]
# Facts that must never be mistaken for a passing event.
ALWAYS = re.compile(r"\b(?:birthday|anniversary)\b(?! (?:party|dinner|lunch|celebration|function|gift|cake|trip|event))"
                    r"|\b(?:born|allerg\w*|blood (?:group|type)|diabet\w*|asthma)\b"
                    r"|\bnew (?:\w+ )?(?:address|number|name|job|house|school|college|baby)\b|\bturn(?:s|ing)? \d+\b"
                    r"|(?:\d[ -]?){6,}"  # A phone or account-style number.
                    rf"|\b(?:every|daily|weekly|monthly|yearly|each) |\b(?:{'|'.join(day + 's' for day in DAYS)})\b")

# "I moved here this week": the date says when it happened, not when the note ends.
HAPPENED = re.compile(r"\b(?:\w{2,}ed|was|were|had|became|began|bought|broke|built|came|fell|felt|found|gave|got|left|lost|"
                      r"made|met|paid|quit|said|sold|sent|spent|took|told|went|won|wore|ate|drank|saw|slept|wrote|born)\b")
AHEAD = re.compile(r"\b(?:will|shall|going to|tomorrow|next|by|before|until|till|due|need|needs|have to|has to|must|should|"
                   r"booked|reserved|scheduled|rescheduled|postponed|planned|delayed|confirmed|invited|supposed|to be)\b")

# Clear undated cases. Valuable or permanent things are left to the cautious model.
VALUABLE = re.compile(r"\b(?:passport|certificates?|documents?|papers?|licen[cs]e|card|will|deed|jewel\w*|gold|silver|cash|money|"
                      r"savings|photos?|albums?|spare|backup|medicines?|job|work|school|college|company|city|town|country|"
                      r"home|family|wife|husband|always|usually|never|forever)\b")
PLACED = re.compile(r"^i(?:'ve| have)? (?:just )?(?:left|kept|put|placed|parked|dropped|hid) (?:.+ )?"
                    r"(?:in|on|at|near|under|behind|inside|beside|outside|next to|by) |\bis parked\b")
RIGHT_NOW = re.compile(r"\b(?:right now|just now|at the moment|at present)\b|(?<!from )(?<!until )(?<!by )\bnow$")
FEELING = re.compile(r"^(?:i(?:'m| am) feeling|i(?:'ve| have)(?: got)? (?:a |an )?(?:\w+ )?(?:headache|fever|cold|cough|"
                     r"stomach ?ache|sore throat|cramps?)$)")
TO_DO = re.compile(r"^to (?!be |not |speak |talk |answer |reply |use |keep |stay )(?!.*\b(?:me|you|your|always|never|only|"
                   r"every|when|whenever|if)\b)")


@dataclass(frozen=True)
class Decision:
    retention: str              # A lifetime understood by brain.notes.save.
    until: float | None = None  # Used with 'until'.
    kept: str = ''              # How LYA says it.


def clean(text):
    text = ' '.join(text.replace('’', "'").casefold().split())
    return re.sub('|'.join(rf'\b{word}\b' for word in sorted(SPOKEN, key=len, reverse=True)),
                  lambda match: f'{SPOKEN[match[0]]}th' if near_month(text, match) else match[0], text)


def near_month(text, match):
    around = text[max(0, match.start() - 12):match.start()] + ' ' + text[match.end():match.end() + 14]
    return bool(re.search(rf'\b{MONTH}', around))


def month_end(year, month):
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def resolve(kind, match, today):
    """Return the last day a phrase can mean. A later guess is the safe one."""
    part = match.groupdict()
    if kind in ('iso', 'slash', 'named', 'month'):
        month = MONTHS.get(part['month']) or int(part['month'])
        day = int(part.get('day') or 0)
        if kind == 'slash' and month > 12 >= day:
            day, month = month, day  # 3/14 can only be a month-first date.
        year = part['year'] and int(part['year']) + (2000 if len(part['year']) == 2 else 0)
        for guess in ([year] if year else [today.year, today.year + 1]):
            found = month_end(guess, month) if kind == 'month' else datetime.date(guess, month, day)
            if found >= today:
                return found
        return None
    if kind == 'relative':
        word, sunday = part['word'], today + datetime.timedelta(days=6 - today.weekday())
        if word.endswith('tomorrow'):
            return today + datetime.timedelta(days=2 if word.startswith('day') else 1)
        if word in ('this week', 'this weekend', 'next week', 'next weekend'):
            return sunday + datetime.timedelta(days=7 * word.startswith('next'))
        if word.endswith('month'):
            return month_end(today.year, today.month + word.startswith('next'))
        if word.endswith('year'):
            return datetime.date(today.year + word.startswith('next'), 12, 31)
        return today
    if kind == 'weekday':
        ahead = (DAYS[part['weekday']] - today.weekday()) % 7 or 7
        return today + datetime.timedelta(days=ahead + 7 * bool(part['next']))
    if kind == 'count':
        word = part['count']
        count = int(word) if word.isdigit() else 1 if word in ('a', 'an') else 2 if word == 'couple of' else \
            5 if word == 'few' else UNITS.index(word)
        return today + datetime.timedelta(days=count * {'day': 1, 'week': 7, 'month': 31, 'year': 366}[part['unit']])
    return today + datetime.timedelta(days=370)  # A festival whose date is not known here.


def dates(text, today):
    """Return (future dates, text with every date replaced by a marker)."""
    found = []
    for kind, pattern in DATES:
        def mark(match):
            try:
                day = resolve(kind, match, today)
            except (ValueError, OverflowError):
                return match[0]
            if day is not None:
                found.append(day)
            return ' xdatex ' if day is not None else ' xpastx '
        text = pattern.sub(mark, text)
    return found, text


def features(text):
    words = re.findall(r"[^\W\d_]+|\d+", re.sub(r"'(?:s|m|re|ve|ll|d)\b", '', text.replace("n't", ' not')))
    words = ['xnumberx' if word.isdigit() else word for word in words]
    return set(words) | {' '.join(pair) for pair in zip(['^'] + words, words)}


@functools.cache
def model():
    return json.loads(MODEL.read_text(encoding='utf-8'))


def chances(text, weights=None):
    """Chance that marked text is lasting, for a season, or only for the moment."""
    weights = weights or model()
    known = [weights[item] for item in features(text) if item in weights]
    scores = [bias + sum(row[index] for row in known) for index, bias in enumerate(weights[''])]
    top = max(scores)
    parts = [math.exp(score - top) for score in scores]
    return [part / sum(parts) for part in parts]


def kind(text, today, weights=None):
    """Return ('lasting' | 'event' | 'season' | 'moment', last event day)."""
    text = clean(text)
    if ALWAYS.search(text):
        return 'lasting', None
    found, marked = dates(text, today)
    if found and HAPPENED.search(text) and not AHEAD.search(text):
        found, marked = [], marked.replace('xdatex', 'xpastx')
    if not found:
        passing = not VALUABLE.search(text)
        if text.startswith('to '):  # A to-do, or a standing instruction such as "to speak slowly".
            return ('season' if passing and TO_DO.search(text) else 'lasting'), None
        if passing and (PLACED.search(text) or RIGHT_NOW.search(text) or FEELING.search(text)):
            return 'moment', None
    lasting, season, moment = chances(marked, weights)
    if lasting >= (UNSURE_DATED if found else UNSURE):
        return 'lasting', None
    if found:
        return 'event', max(found)
    return ('season' if season >= moment else 'moment'), None


def end_of(day):
    return datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time()).timestamp()


def say(day, today):
    return f'{day.day} {calendar.month_name[day.month]}' + (f' {day.year}' if day.year != today.year else '')


def day_of(expiry, now):
    """The day a note goes. Limits fall at midnight, so name the day that just ended."""
    return say(datetime.date.fromtimestamp(expiry - 1), datetime.date.fromtimestamp(now))


def decide(text, now):
    today = datetime.date.fromtimestamp(now)
    found, last = kind(text, today)
    if found == 'event':
        day = last + datetime.timedelta(days=AFTER_EVENT)
        return Decision('until', end_of(day), f'until {say(day, today)}, a week after it is over')
    return {'lasting': Decision('permanent', None, 'until you ask me to forget it'),
            'season': Decision('long', None, 'for 90 days'),
            'moment': Decision('short', None, 'for 7 days')}[found]


def asked(span, now):
    """The owner's own limit, such as "for two weeks" or "until Friday"."""
    today = datetime.date.fromtimestamp(now)
    found, _ = dates(clean(span), today)
    return Decision('until', end_of(max(found)), f'until {say(max(found), today)}') if found else None
