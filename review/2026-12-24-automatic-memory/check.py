"""Score the automatic sorter on invented messages. Run: python review/2026-12-24-automatic-memory/check.py sealed"""
import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from brain import filing

KNOWN = ('Robot arm', 'Website')  # The owner's projects in these examples.


def score(name, show=True):
    keep = found = right = talk = wrong = 0
    for line in (Path(__file__).parent / (name + '.txt')).read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('#'):
            continue
        want, text = (part.strip() for part in line.split('|', 1))
        if want == '?':
            continue
        items = filing.sort(text, datetime.date(2026, 12, 24), KNOWN)
        got = items[0].kind if items and items[0].kind != filing.PASSED else '-'
        if want == '-':
            talk, wrong = talk + 1, wrong + (got != '-')
        else:
            keep, found, right = keep + 1, found + (got != '-'), right + (got == want)
        if show and got != want:
            print(f'  wanted {want}, got {got}: {text}')
    print(f'{name}: {found}/{keep} worth keeping were kept, {right}/{keep} in the right kind; '
          f'{wrong}/{talk} ordinary messages were saved by mistake.')


if __name__ == '__main__':
    score(sys.argv[1] if len(sys.argv) > 1 else 'sealed', '--quiet' not in sys.argv)
