"""Say requests to LYA's real brain with a fake owner, fake notes and fake hands, and score what really changed.

Run from the project folder:
  python review/2026-12-24-jarvis-core/run_requests.py            the 40 sealed requests
  python review/2026-12-24-jarvis-core/run_requests.py other.txt  another list in the same form
Nothing is opened, sent or saved outside temporary folders.
"""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from test_jarvis_core import World, judge, requests


class Requests(World):
    def test_requests(self):
        score = {}
        for said, expected in requests(LIST):
            self.setUp()
            self.prepare()
            before = self.state()
            for line in said:
                answer = self.say(line)
            found = self.changes(before)
            verdict = judge(expected, found, answer.text)
            score[verdict] = score.get(verdict, 0) + 1
            if verdict != 'right' or SHOW_ALL:
                print(f"\n{verdict.upper()}: {' || '.join(said)}\n  wanted: {expected}\n  found:  {'; '.join(found) or 'nothing'}"
                      f"\n  {'chat' if self.chats else answer.route}: {' / '.join(answer.text.splitlines())[:300]}")
        print('\nSCORE', score)


if __name__ == '__main__':
    lists = [part for part in sys.argv[1:] if part.endswith('.txt')]
    LIST, SHOW_ALL = lists[0] if lists else HERE / 'sealed-requests.txt', '-v' in sys.argv
    unittest.main(argv=sys.argv[:1])
