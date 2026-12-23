"""Score the rules that keep private facts on the laptop. Run from the project root."""
from pathlib import Path
import sys
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.modules.setdefault('win32crypt', types.ModuleType('win32crypt'))  # Never used: no store is opened.
from brain.about_me import private_reason

section, counts = '', {}
for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines():
    if line.startswith('['):
        section = line[1:-1]
    elif line and not line.startswith('#'):
        reason, private = private_reason(line), section.startswith('must')
        right = bool(reason) == private
        total = counts.setdefault(section, [0, 0])
        total[0], total[1] = total[0] + right, total[1] + 1
        if not right:
            print(f'X {line}  ->  {reason or "could be offered for approval"}')
for section, (right, total) in counts.items():
    print(f'{section}: {right} of {total} right')
