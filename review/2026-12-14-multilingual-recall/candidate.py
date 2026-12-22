"""Offline comparison for explicitly dated Markdown facts in generated notes only."""
from datetime import date
import re
import unicodedata

FIELDS = {
    'Colour': 'color colour shade நிறம் நிற நிறத்தை வண்ணம் கலர் niram nera vannam coloru colouru kalar',
    'Location': 'location located place where site இடம் எங்கே எங்கு எங்க இடத்தில் idam edam edathula idathula enga enge engay locationla',
    'Count': 'count number quantity many total எண்ணிக்கை எத்தனை ennikkai ennikai ethana ethanai eththanai evlo evvalavu',
    'Lead': 'lead leader leads leading heads incharge தலைமை தலைவர் பொறுப்பாளர் பொறுப்பு வழிநடத்துகிறார்கள் வழிநடத்தியது thalaivar thalaivi thalaimai poruppu poruppalar nadathuranga leadu',
}
SUFFIXES = ('இன்', 'யின்', 'வின்', 'க்கான', 'க்குரிய', 'க்கு', 'க்குத்', 'வை', 'யை', 'இல்', 'யில்', 'வில்',
            'உடைய', 'oda', 'udaya', 'la', 'ku', 'ukku', 'kkaana', 'in')
STAMP = re.compile(r'(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)')


def tokens(text):
    text = unicodedata.normalize('NFC', text.casefold())
    return ''.join(ch if unicodedata.category(ch)[0] in 'LMN' else ' ' for ch in text).split()


def spans(words, name):
    key = tokens(name)
    if not key:
        return
    end = key[-1]
    last = {end, *(end + suffix for suffix in SUFFIXES)}
    # The Tamil vowel sign for i replaces the final pulli or short u in
    # common genitives. Preserve marks, so distinct names stay distinct.
    if end.endswith('ம்'):
        last.update(end[:-2] + suffix for suffix in ('த்தின்', 'த்தில்', 'த்தை', 'த்துக்கு'))
    elif end.endswith(('்', 'ு')):
        last.update(end[:-1] + suffix for suffix in ('ின்', 'ை', 'ில்', 'ுக்கு'))
    for i in range(len(words) - len(key) + 1):
        stop = i + len(key)
        if words[i:stop-1] == key[:-1] and words[stop-1] in last:
            yield (i, stop)


def find(query, documents, today):
    """Use explicit aliases and the last unambiguous effective date, never mtime."""
    absent = {'state': 'absent', 'items': []}
    words = tokens(query)
    dates = STAMP.findall(query)
    if len(dates) > 1 or any(ch.isdigit() for ch in STAMP.sub('', query)):
        return absent
    try:
        when = date.fromisoformat(dates[0]) if dates else today
    except ValueError:
        return absent
    if when > today:
        return absent
    fields = [key for key, names in FIELDS.items() if any(span for n in names.split() for span in spans(words, n))]
    if len(fields) != 1:
        return absent
    hits = []
    partials = []
    for source, text in documents.items():
        heading, names, *facts = text.splitlines()
        aliases = [heading.removeprefix('# '), *names.removeprefix('Aliases: ').split(' / ')]
        for alias in aliases:
            positions = set(spans(words, alias))
            for start, stop in positions:
                hits.append((start, stop, source, facts))
            # A near-match on a longer name must not resolve to the parent.
            # For example, a declined lab name can resemble a standalone project.
            key = tokens(alias)
            if len(key) >= 2:
                stem = key[-1].removesuffix('ம்').rstrip('்ு')
                for start in range(len(words) - len(key) + 1):
                    stop = start + len(key)
                    if (words[start:stop-1] == key[:-1] and len(stem) >= 3
                            and words[stop-1].startswith(stem) and (start, stop) not in positions):
                        partials.append((start, stop))
    if not hits or any(not any(a <= left and b >= right for a, b, _, _ in hits)
                       for left, right in partials):
        return absent
    # Drop only contained mentions such as Kadal inside Kadal Lab.
    # A second, separate subject must never vanish just because it is shorter.
    choices = {}
    for left, right, src, lines in hits:
        if not any(a <= left and right <= b and b-a > right-left for a, b, _, _ in hits):
            choices[src] = lines
    if len(choices) > 3:
        return absent
    if len(choices) > 1:
        return {'state': 'clarify', 'items': [(src, []) for src in sorted(choices)]}
    source, lines = next(iter(choices.items()))
    eligible = []
    for line in lines:
        stamp, key, value = line.split(' | ', 2)
        day = date.fromisoformat(stamp)
        if key == fields[0] and day <= when and value.strip():
            eligible.append((day, line))
    if not eligible:
        return absent
    latest = max(d for d, _ in eligible)
    evidence = {line for d, line in eligible if d == latest}
    if len(evidence) != 1:
        return absent
    return {'state': 'matches', 'items': [(source, list(evidence))]}
