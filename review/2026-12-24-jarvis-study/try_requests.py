"""Say every line of requests.txt to LYA's real brain with a fake owner, fake notes and a silent chat model.

Run from the project folder: python review/2026-12-24-jarvis-study/try_requests.py
Nothing is opened, sent or saved outside temporary folders.
"""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
import webbrowser

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from test_automatic_memory import Home

BEFORE = ('We decided to use servo motors for my robot arm project', 'My exam is on Friday',
          'task add buy solder wire', 'task add finish the lab report')


class Requests(Home):
    def test_requests(self):
        talked, touched = [], []
        self.lya.client = self.lya.local_client = lambda messages: talked.append(1) or '(only the chat model answered)'
        for line in BEFORE:
            self.say(line)
        lines = (HERE / 'requests.txt').read_text(encoding='utf-8').splitlines()
        with (patch.object(subprocess, 'Popen', lambda command, **_: touched.append(command)),
              patch.object(webbrowser, 'open', lambda url: touched.append(url) or True),
              patch.object(os, 'system', lambda command: touched.append(command) or 0)):
            for line in lines:
                if line.startswith('#'):
                    continue
                request = line.split(' => ')[0]
                talked.clear(), touched.clear()
                answer = self.say(request)
                print(f"\n{request}\n  {'CHAT ONLY' if talked else 'LYA'} | {answer.route} | opened {len(touched)} | "
                      f"{' / '.join(answer.text.splitlines())[:200]}")


if __name__ == '__main__':
    unittest.main()
