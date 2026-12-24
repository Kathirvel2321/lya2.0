"""Say the sealed advice list to LYA with a fake owner, fake notes and a fake clock, and score what really happened.

Run from the project folder:
  python review/2026-12-24-jarvis-advice/run_advice.py            the sealed list
  python review/2026-12-24-jarvis-advice/run_advice.py other.txt  another list in the same form
Add -v to see every answer. Nothing is opened, sent or saved outside temporary folders.
"""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from test_jarvis_advice import AdviceWorld, requests, verdict


class Requests(AdviceWorld):

    def test_requests(self):
        score = {}
        for said, expected in requests(LIST):
            found, renamed, answer, chatted = self.result(said)
            result = verdict(expected, found, renamed, answer, chatted)
            score[result] = score.get(result, 0) + 1
            if result != 'right' or SHOW_ALL:
                print(f"\n{result.upper()}: {' || '.join(said)}\n  wanted: {expected}\n  found:  {'; '.join(found) or 'nothing'}\n  answer: {' / '.join(answer.splitlines())[:300]}")
        print('\nSCORE', score)


if __name__ == '__main__':
    lists = [part for part in sys.argv[1:] if part.endswith('.txt')]
    SHOW_ALL = '-v' in sys.argv
    LIST = Path(lists[0]) if lists else HERE / 'sealed-requests.txt'
    unittest.main(argv=sys.argv[:1], defaultTest='Requests.test_requests')
