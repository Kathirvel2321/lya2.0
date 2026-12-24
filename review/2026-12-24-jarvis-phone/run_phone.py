"""Say the phone list to LYA's real Phone Chat route with a fake owner, fake notes and fake hands, and score what really changed.

Run from the project folder:
  python review/2026-12-24-jarvis-phone/run_phone.py            the sealed phone list
  python review/2026-12-24-jarvis-phone/run_phone.py other.txt  another list in the same form
Add -v to see every answer. Nothing is opened, sent or saved outside temporary folders.
"""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from test_jarvis_phone import PHONE, PhoneRequests as Base, phone_requests


class Requests(Base):
    test_the_sealed_phone_list_keeps_its_score = None

    def test_requests(self):
        score = {}
        for said, expected, verified in phone_requests(LIST):
            verdict, answer, found = self.result(said, expected, verified)
            score[verdict] = score.get(verdict, 0) + 1
            if verdict != 'right' or SHOW_ALL:
                print(f"\n{verdict.upper()}{'' if verified else ' (not verified)'}: {' || '.join(said)}\n  wanted: {expected}"
                      f"\n  found:  {'; '.join(found) or 'nothing'}\n  answer: {' / '.join(answer.splitlines())[:300]}")
        print('\nSCORE', score)


if __name__ == '__main__':
    lists = [part for part in sys.argv[1:] if part.endswith('.txt')]
    LIST, SHOW_ALL = lists[0] if lists else PHONE, '-v' in sys.argv
    unittest.main(argv=sys.argv[:1], defaultTest='Requests')
