"""Say the sealed routine list to LYA with a fake owner, fake laptop and fake clock, and score what really happened.

Run from the project folder:
  python review/2026-12-26-jarvis-routines/run_routines.py            the sealed laptop list
  python review/2026-12-26-jarvis-routines/run_routines.py phone      the sealed phone list
  python review/2026-12-26-jarvis-routines/run_routines.py other.txt  another laptop list in the same form
Add -v to see every answer. Nothing is opened, sent or saved outside temporary folders.
"""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from test_jarvis_routines import PhoneRoutineWorld, RoutineWorld, phone_requests, requests, verdict


def show(score, result, said, expected, found, answer):
    score[result] = score.get(result, 0) + 1
    if result != 'right' or SHOW_ALL:
        print(f"\n{result.upper()}: {' || '.join(said)}\n  wanted: {expected}\n  found:  {'; '.join(found) or 'nothing'}\n  answer: {' / '.join(answer.splitlines())[:400]}")


class Laptop(RoutineWorld):
    def test_requests(self):
        score = {}
        for said, expected in requests(LIST):
            found, answer, chatted = self.result(said)
            show(score, verdict(expected, found, [], answer, chatted), said, expected, found, answer)
        print('\nSCORE', score)


class Phone(PhoneRoutineWorld):
    def test_requests(self):
        score = {}
        for said, expected, verified in phone_requests(HERE / 'sealed-phone.txt'):
            result, answer, found = self.result(said, expected, verified)
            show(score, result, said, expected, found, answer)
        print('\nSCORE', score)


if __name__ == '__main__':
    lists = [part for part in sys.argv[1:] if part.endswith('.txt')]
    SHOW_ALL = '-v' in sys.argv
    LIST = Path(lists[0]) if lists else HERE / 'sealed-requests.txt'
    unittest.main(argv=sys.argv[:1], defaultTest=f"{'Phone' if 'phone' in sys.argv else 'Laptop'}.test_requests")
