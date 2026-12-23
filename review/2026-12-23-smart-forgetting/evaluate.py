"""Score the separately written sentences. Run from the project root."""
import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from brain import retention

today, wanted, results = datetime.date(2026, 12, 23), None, []
path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name('heldout.txt')
for line in path.read_text(encoding='utf-8').splitlines():
    if line.startswith('['):
        wanted = line[1:-1]
    elif line and not line.startswith('#'):
        found, day = retention.kind(line, today)
        results.append((wanted, found))
        if found != wanted or found == 'event':
            print(f'{"  " if found == wanted else "X "}{wanted:8} {found:8} {str(day or ""):10}  {line}')
for name in dict.fromkeys(want for want, _ in results):
    rows = [found for want, found in results if want == name]
    print(f'{name}: {rows.count(name)} of {len(rows)} right')
lost = sum(want == 'lasting' != found for want, found in results)
print(f'Lasting facts that would be deleted: {lost}. Total right: {sum(a == b for a, b in results)} of {len(results)}')
