"""Score how reminder sentences are read. Run from the project root. No store is opened."""
import datetime
from pathlib import Path
import sys
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.modules.setdefault('win32crypt', types.ModuleType('win32crypt'))
from skills import reminders, when

NOW = datetime.datetime(2026, 12, 23, 14, 0).timestamp()


def read(sentence):
    request = reminders.find(sentence, NOW, {})
    if request is None:
        return 'chat'
    try:
        moment = when.settle(when.read(request.phrase, bare=True), NOW) if request.phrase else None
    except when.Unclear:
        moment = None
    return f"{when.say(moment.due, NOW, moment.repeat) if moment else 'ask'} | {request.text}"


if __name__ == '__main__':
    lines = [line.split(' => ') for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines()
             if line and not line.startswith('#')]
    wrong = [(sentence, wanted, got) for sentence, wanted in lines if (got := read(sentence)) != wanted]
    for sentence, wanted, got in wrong:
        print(f'X {sentence}\n    wanted {wanted}\n    got    {got}')
    print(f'{len(lines) - len(wrong)} of {len(lines)} right')
