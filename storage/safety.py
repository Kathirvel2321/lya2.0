"""Automatic encrypted copies of LYA's store on this laptop.

"latest" matches the last completed save. Dated copies hold the state before the
first change of that day and are kept for seven days. They use the same Windows
protected key as the store, so they repair a damaged file but do not replace a
backup kept away from this laptop.
"""
import contextlib
import datetime
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

from security import vault

DAYS = 7
DATED = re.compile(r'\d{4}-\d{2}-\d{2}\.enc')
KEY_COPY = 'key.dpapi'


class StoreDamaged(RuntimeError):
    def __init__(self):
        super().__init__("LYA's memory file is missing or damaged. Nothing was changed. "
                         'Close LYA and run check-lya-storage.cmd to repair it.')


def folder(target):
    return Path(str(target) + '.copies')


def copies(target):
    """Existing copies, newest state first."""
    home = folder(target)
    if not home.is_dir():
        return []
    dated = sorted((path for path in home.iterdir() if DATED.fullmatch(path.name)), reverse=True)
    latest = home / 'latest.enc'
    return ([latest] if latest.is_file() else []) + dated


def write(path, data):
    """Replace a file only after its new contents are on disk."""
    temporary = path.with_name(f'{path.name}.tmp.{secrets.token_hex(4)}')
    try:
        with open(temporary, 'xb') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def keep(target, previous, current, *, erased=False, today=None):
    """Record a completed save while its store lock is held.

    After a deliberate removal the dated copies go too, so a forgotten note does
    not live on in them. The save itself is already complete: a copy that cannot
    be written must not turn it into a failure.
    """
    today = today or datetime.date.today()
    home = folder(target)
    oldest = (today - datetime.timedelta(days=DAYS - 1)).isoformat()
    for path in copies(target):
        if DATED.fullmatch(path.name) and (erased or path.stem < oldest):
            with contextlib.suppress(OSError):
                path.unlink()
    with contextlib.suppress(OSError):
        home.mkdir(exist_ok=True)
        write(home / 'latest.enc', current)
        if (blob := vault.key_blob()) and not (home / KEY_COPY).exists():
            write(home / KEY_COPY, blob)
        dated = home / f'{today.isoformat()}.enc'
        if previous and not erased and not dated.exists():
            write(dated, previous)


def inspect(path):
    """Open one encrypted store without changing it. Return counts, never contents."""
    db = sqlite3.connect(':memory:')
    try:
        db.deserialize(vault.decrypt(Path(path).read_bytes()))
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('The database structure is damaged.')
        tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return dict(
            notes=db.execute('SELECT count(*) FROM memories WHERE expires_at IS NULL OR expires_at>?',
                             (time.time(),)).fetchone()[0],
            tasks=db.execute('SELECT count(*) FROM tasks WHERE done=0').fetchone()[0] if 'tasks' in tables else 0,
            people=db.execute('SELECT count(*) FROM people WHERE active=1').fetchone()[0])
    finally:
        db.close()


def usable(path):
    try:
        return inspect(path)
    except Exception:
        return None


def restore_key(target):
    """Put the protected key back only when the original file is gone."""
    copy = folder(target) / KEY_COPY
    if os.path.exists(vault.KEY_PATH) or not copy.is_file():
        return False
    os.makedirs(os.path.dirname(vault.KEY_PATH), exist_ok=True)
    write(Path(vault.KEY_PATH), copy.read_bytes())
    return True


def restore(target, source):
    """Use one checked copy as the store. The replaced file is kept beside it."""
    from storage.store import locked
    target, source = Path(target), Path(source)
    with locked(target):
        found = inspect(source)
        data = source.read_bytes()
        aside = None
        if target.exists():
            aside = target.with_name(f'{target.name}.replaced-{time.strftime("%Y%m%d-%H%M%S")}-{secrets.token_hex(2)}')
            write(aside, target.read_bytes())
        write(target, data)
        write(folder(target) / 'latest.enc', data)
    return found, aside
