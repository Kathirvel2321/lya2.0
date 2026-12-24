"""Open one listed app, or a page of search results, and look whether it is really running.

Only the names below can be opened. The owner's words reach a program only as the
encoded search part of a fixed Google or YouTube address.
"""
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlencode

from skills import limited_apps

NAMES = {'calculator': 'the calculator', 'notepad': 'Notepad', 'chrome': 'Chrome', 'file explorer': 'File Explorer', 'youtube': 'YouTube'}
PROGRAMS = {'calculator': ('calculatorapp.exe', 'calculator.exe', 'calc.exe', 'win32calc.exe'), 'notepad': ('notepad.exe',),
            'chrome': ('chrome.exe',), 'youtube': ('chrome.exe',)}  # Windows always runs explorer.exe, so it proves nothing.
RESULTS = {'chrome': ('https://www.google.com/search?', 'q'), 'youtube': ('https://www.youtube.com/results?', 'search_query')}


def chrome():
    for key in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        path = Path(os.environ.get(key, '')) / 'Google/Chrome/Application/chrome.exe'
        if os.environ.get(key) and path.is_file():
            return str(path)
    return ''


def start(name, query='', opener=None):
    """Ask Windows to open it. ValueError or OSError means that nothing was opened."""
    if name in ('calculator', 'youtube') and not query:
        return limited_apps.launch(name)
    address = ''
    if query:
        page, field = RESULTS[name]
        address = page + urlencode({field: query})
    if name in RESULTS:
        browser = chrome()
        if browser:
            return subprocess.Popen([browser, address] if address else [browser])
        if address and opener is not None and opener(address):
            return None  # The owner's default browser shows the results instead.
        raise ValueError('I could not find Chrome on this laptop.')
    return subprocess.Popen([{'notepad': 'notepad.exe', 'file explorer': 'explorer.exe'}[name]])


def running(name, wait=0):
    """True or False when Windows can tell, otherwise None. A new app gets a moment to appear."""
    if name not in PROGRAMS:
        return None
    end = time.monotonic() + wait
    while True:
        try:
            listed = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, timeout=5,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout.casefold()
        except (OSError, subprocess.SubprocessError):
            return None
        if any(f'"{program}"' in listed for program in PROGRAMS[name]):
            return True
        if not listed or time.monotonic() >= end:
            return False if listed else None
        time.sleep(.3)
