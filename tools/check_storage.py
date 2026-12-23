"""Check LYA's memory file, or repair it from an automatic copy. Shows counts only."""
import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from storage import safety, store


def describe(found):
    return f"{found['notes']} notes, {found['tasks']} open tasks, {found['people']} people"


def saved(path):
    return time.strftime('%d %b %Y %H:%M', time.localtime(path.stat().st_mtime))


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--go-back', action='store_true', help='Choose an older copy even if the current file is healthy.')
    args = parser.parse_args(argv)
    target = store.get_data_dir() / 'lya.db.enc'
    print(f'LYA memory file: {target}')
    choices = safety.copies(target)
    if not target.exists() and not choices:
        print('Nothing is saved yet.')
        return 0
    if safety.restore_key(target):
        print('The missing key file was put back from its copy.')
    current = safety.usable(target)
    print('Current file: ' + (f'healthy, {describe(current)}' if current else 'MISSING OR DAMAGED'))
    good = [(path, found) for path in choices if (found := safety.usable(path))]
    for number, (path, found) in enumerate(good, 1):
        when = 'last save' if path.stem == 'latest' else f'before changes on {path.stem}'
        print(f'  {number}. {when}: {describe(found)} (written {saved(path)})')
    if not good:
        print('No usable copy was found. ' + ('One is made at the next save.' if current else
              'If you set up automatic backup, use "restore notes" in LYA with your passphrase.'))
        return 0 if current else 1
    if current and not args.go_back:
        return 0
    answer = ask('Close LYA first. Type a number to use that copy, or press Enter to change nothing: ').strip()
    if not answer.isdecimal() or not 1 <= int(answer) <= len(good):
        print('Nothing was changed.')
        return 0 if current else 1
    found, aside = safety.restore(target, good[int(answer) - 1][0])
    print(f'Restored: {describe(found)}.' + (f'\nThe replaced file was kept as {aside.name}.' if aside else ''))
    print('People and settings also went back to that time. Check them when you open LYA.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
