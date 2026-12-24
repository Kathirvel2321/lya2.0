"""Train the small table that tells a fact about the owner from ordinary talk. Needs numpy; no network or notes."""
import argparse
import json
from pathlib import Path
import re
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]
from brain import filing, retention
import train_retention

EXAMPLES = Path(__file__).with_name('filing_examples.txt')
CLASSES = ('personal', 'talk')
# Notes that only make sense after "remember", such as "to call the bank" or "I am tired".
NOT_SAID = re.compile(r"(?:to|always|never|call|don't|temporarily|for the moment|\(temporarily.*|i want you|it is|there is no|the score|"
                      r"i am (?:feeling|cooking|driving|tired|hungry|sitting|standing|going|heading|leaving)|i (?:just|already)|"
                      r"the (?:food|clothes|washing|oven|power|internet|water|wifi)|i wore|i am wearing)\b", re.I)


def load():
    """Return (sentence, class, template) rows."""
    rows, kind = [], None
    for number, line in enumerate(EXAMPLES.read_text(encoding='utf-8').splitlines()):
        if line.startswith('['):
            kind = CLASSES.index(line[1:-1])
        elif line and not line.startswith('#'):
            rows += [(retention.clean(text), kind, number) for text in train_retention.variants(line)]
    rows += [(text, 0, 10_000 + number) for text, _, number in train_retention.load()
             if not NOT_SAID.match(text) and 'you' not in text.split()]
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only', action='store_true', help='Cross-check without replacing the table.')
    args = parser.parse_args()
    rows = load()
    order = np.random.default_rng(1).permutation(sorted({number for _, _, number in rows}))
    counts = np.zeros((2, 2), int)
    for fold in range(5):  # Whole templates are held out, not only their variants.
        held = set(order[fold::5])
        table = train_retention.train([row for row in rows if row[2] not in held], classes=2)
        for text, kind, _ in (row for row in rows if row[2] in held):
            counts[kind, int(retention.chances(text, table)[0] >= filing.SURE)] += 1
    print(f'{len(rows)} sentences. Held-out templates: {counts[0, 1] / counts[0].sum():.0%} of facts found, '
          f'{counts[1, 1] / counts[1].sum():.1%} of ordinary talk taken for a fact.')
    if not args.check_only:
        table = train_retention.train(rows, classes=2)
        lines = ',\n'.join(json.dumps(name, ensure_ascii=False) + ':' + json.dumps(value, separators=(',', ':'))
                           for name, value in table.items())
        filing.MODEL.write_text('{\n' + lines + '\n}\n', encoding='utf-8')
        print(f'Saved {len(table) - 1} word weights ({filing.MODEL.stat().st_size / 1024:.0f} KB).')


if __name__ == '__main__':
    main()
