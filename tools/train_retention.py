"""Train LYA's small note-lifetime table from invented examples. Needs numpy; no network or notes."""
import argparse
import itertools
import json
from pathlib import Path
import re
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import retention

EXAMPLES = Path(__file__).with_name('retention_examples.txt')
VARIANTS = 12  # Keep long choice lists from outweighing short ones.


def variants(line, seed=0):
    parts = [part[1:-1].split('|') if part.startswith('(') else [part] for part in re.split(r'(\([^)]*\))', line)]
    every = [' '.join(''.join(choice).split()) for choice in itertools.product(*parts)]
    order = np.random.default_rng(seed + len(every)).permutation(len(every))
    return [every[index] for index in order[:VARIANTS]]


def load(path=EXAMPLES):
    """Return (sentence, class, template) rows. Events share the season class; their date decides."""
    rows, kind = [], None
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines()):
        if line.startswith('['):
            kind = {'event': 'season'}.get(line[1:-1], line[1:-1])
        elif line and not line.startswith('#'):
            rows += [(retention.clean(text), retention.KINDS.index(kind), number) for text in variants(line)]
    return rows


def train(rows, *, classes=3, steps=400, decay=0.004):
    sets = [retention.features(text) for text, _, _ in rows]
    counts = {}
    for items in sets:
        for item in items:
            counts[item] = counts.get(item, 0) + 1
    names = sorted(name for name, count in counts.items() if count > 1)
    index = {name: number for number, name in enumerate(names)}
    x = np.zeros((len(rows), len(names)))
    for row, items in enumerate(sets):
        x[row, [index[item] for item in items if item in index]] = 1
    y = np.eye(classes)[[kind for _, kind, _ in rows]]
    share = y.sum(0)
    weight = (y / share).sum(1)[:, None] * len(rows) / classes
    w, b, square = np.zeros((len(names), classes)), np.zeros(classes), np.full((len(names), classes), 1e-8)
    for _ in range(steps):
        z = x @ w + b
        p = np.exp(z - z.max(1, keepdims=True))
        p /= p.sum(1, keepdims=True)
        error = (p - y) * weight / len(rows)
        slope = x.T @ error + decay * w / classes
        square += slope ** 2
        w -= 0.3 * slope / np.sqrt(square)
        b -= 0.5 * error.sum(0)
    table = {name: [round(float(value), 2) for value in w[number]] for number, name in enumerate(names)
             if np.abs(w[number]).max() >= 0.05}
    return {'': [round(float(value), 2) for value in b], **table}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only', action='store_true', help='Cross-check without replacing the model.')
    args = parser.parse_args()
    rows = load()
    lines = sorted({number for _, _, number in rows})
    order = np.random.default_rng(1).permutation(lines)
    right = lost = lasting = total = 0
    for fold in range(5):  # Whole templates are held out, not only their variants.
        held = set(order[fold::5])
        table = train([row for row in rows if row[2] not in held])
        for text, kind, _ in (row for row in rows if row[2] in held):
            chance = retention.chances(text, table)
            limit = retention.UNSURE_DATED if 'xdatex' in text else retention.UNSURE
            guess = 0 if chance[0] >= limit else 1 + int(chance[2] > chance[1])
            total, right = total + 1, right + (guess == kind)
            lasting, lost = lasting + (kind == 0), lost + (kind == 0 and guess != 0)
    print(f'{len(rows)} sentences. Held-out templates: {right / total:.0%} right, '
          f'{lost / lasting:.1%} of lasting facts would expire.')
    if not args.check_only:
        table = train(rows)
        lines = ',\n'.join(json.dumps(name, ensure_ascii=False) + ':' + json.dumps(value, separators=(',', ':'))
                           for name, value in table.items())
        retention.MODEL.write_text('{\n' + lines + '\n}\n', encoding='utf-8')
        print(f'Saved {len(table) - 1} word weights ({retention.MODEL.stat().st_size / 1024:.0f} KB).')


if __name__ == '__main__':
    main()
