"""Daily encrypted backup of the owner's notes, tasks, reminders and routines to a folder they chose.

Set up once with owner approval. A passphrase opens the file on any computer
through the existing restore screen. Identity, faces, voices, passkeys and API
keys are never included. The passphrase itself is not stored.
"""
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import time
import unicodedata

from cryptography.fernet import Fernet, InvalidToken

from brain.notes import KINDS, MAX_NOTES
from security import vault
from storage import recovery, safety, store

MAGIC = b'LYA-BACKUP-1\n'
FIELDS = {'format', 'created_at', 'notes', 'tasks'}
FORMAT, FORMAT_2 = 'lya-backup/v1', 'lya-backup/v2'  # The second one also has reminders and routines.
KEEP = 3
EVERY = 20 * 3600  # Slightly under a day, so a daily session never skips one.
MIN_PASSPHRASE = 16
MAX_TASKS = 5000


def _wrapping(passphrase, salt):
    if isinstance(passphrase, bytes):
        passphrase = passphrase.decode('utf-8')
    words = ' '.join(unicodedata.normalize('NFC', passphrase).split())
    if len(words) < MIN_PASSPHRASE:
        raise ValueError(f'Use a passphrase of at least {MIN_PASSPHRASE} characters, such as four unrelated words.')
    return Fernet(base64.urlsafe_b64encode(hashlib.scrypt(
        words.encode(), salt=salt, n=2**16, r=8, p=1, maxmem=128 * 1024 * 1024, dklen=32)))


def _new_key(passphrase):
    """Return a random backup key and a header that only the passphrase can open."""
    key, salt = Fernet.generate_key(), secrets.token_bytes(16)
    header = {'salt': salt.hex(), 'key': _wrapping(passphrase, salt).encrypt(key).decode()}
    return key, recovery._encode(header)


def _more():
    """What the second format adds, and the module that packs, checks and unpacks each kind."""
    from brain import routines
    from skills import reminders
    return {'reminders': reminders, 'routines': routines}


def counted(counts, names=('notes', 'tasks', 'reminders', 'routines')):
    """ "3 notes, 2 tasks and 1 routine": notes always, the others when there are some."""
    said = [f"{counts[name]} {name if counts[name] != 1 else name[:-1]}" for name in names if counts.get(name) or name == 'notes']
    return ' and '.join(filter(None, (', '.join(said[:-1]), *said[-1:])))


def _open(body, key):
    data = json.loads(Fernet(key).decrypt(body))
    more = _more() if type(data) is dict and data.get('format') == FORMAT_2 else {}
    if type(data) is not dict or data.get('format') not in (FORMAT, FORMAT_2) or set(data) != FIELDS | set(more):
        raise ValueError('Unsupported backup.')
    for name, kind in more.items():
        kind.check_packed(data[name])
    notes, tasks = data['notes'], data['tasks']
    if notes is None:
        notes = {'format': 'lya-selected-notes/v1', 'created_at': data['created_at'], 'notes': [], 'links': []}
    else:
        recovery._validate(notes)
    if type(tasks) is not list or len(tasks) > MAX_TASKS:
        raise ValueError('Invalid task count.')
    for row in tasks:
        if (type(row) is not dict or set(row) != {'text', 'done', 'created_at', 'updated_at'}
                or type(row['text']) is not str or not 1 <= len(row['text']) <= 300 or type(row['done']) is not bool
                or any(type(row[name]) not in (int, float) for name in ('created_at', 'updated_at'))):
            raise ValueError('Invalid task.')
    return {**notes, 'tasks': tasks, **{name: data[name] for name in more}}


def decode(blob, passphrase):
    """Open a backup with its passphrase alone, for example on a new computer."""
    try:
        header, body = blob[len(MAGIC):].split(b'\n', 1)
        header = json.loads(header)
        key = _wrapping(passphrase, bytes.fromhex(header['salt'])).decrypt(header['key'].encode())
        return _open(body, key)
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError('The passphrase is wrong or the backup is damaged.') from None


def _build(db, person_id, key, header, now):
    """Return the encrypted file and how much of each kind is in it. The file is None when there is nothing to save."""
    ids = [mid for mid, kind in db.execute(
        'SELECT id,kind FROM memories WHERE person_id=? AND (expires_at IS NULL OR expires_at>?) ORDER BY id LIMIT ?',
        (person_id, now, MAX_NOTES + 1)) if kind in KINDS]
    tasks = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone():
        tasks = [dict(text=vault.decrypt_text(text), done=bool(done), created_at=created, updated_at=updated)
                 for text, done, created, updated in db.execute(
                     'SELECT text_enc,done,created_at,updated_at FROM tasks WHERE person_id=? ORDER BY id DESC LIMIT ?',
                     (person_id, MAX_TASKS))][::-1]
    more = {name: kind.pack(db, person_id) for name, kind in _more().items()}
    counts = {'notes': len(ids), 'tasks': len(tasks), **{name: len(rows) for name, rows in more.items()}}
    if not any(counts.values()):
        return None, counts
    data = {'format': FORMAT, 'created_at': now, 'tasks': tasks,
            'notes': recovery._collect(db, person_id, ids, now) if ids else None}
    if any(more.values()):  # Without them an older LYA can still open the file.
        data.update(more, format=FORMAT_2)
    blob = MAGIC + header + b'\n' + Fernet(key).encrypt(recovery._encode(data))
    if len(blob) > recovery.MAX_BYTES:
        raise ValueError('The backup is larger than the restore limit.')
    return blob, counts


def _publish(folder, series, blob, key, today):
    """Write, read back and open the file before removing this series' older ones."""
    if not folder.is_dir():
        raise FileNotFoundError('The backup folder is not available.')
    target = folder / f'LYA-backup-{series}-{today.isoformat()}.lya-notes'
    safety.write(target, blob)
    saved = target.read_bytes()
    if saved != blob:
        raise OSError('The backup could not be verified.')
    _open(saved[len(MAGIC):].split(b'\n', 1)[1], key)
    mine = re.compile(rf'LYA-backup-{series}-\d{{4}}-\d{{2}}-\d{{2}}\.lya-notes')
    for old in sorted((path for path in folder.iterdir() if mine.fullmatch(path.name)), reverse=True)[KEEP:]:
        old.unlink(missing_ok=True)
    return target


def _table(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='backup_settings'").fetchone()


def _settings(db, person_id=None):
    if not _table(db):
        return None
    row = db.execute("""SELECT b.person_id,b.series,b.folder_enc,b.key_enc,b.header,b.last_at FROM backup_settings b
        JOIN people p USING(person_id) WHERE p.active=1 AND p.role='admin' AND (? IS NULL OR b.person_id=?)
        ORDER BY b.last_at DESC LIMIT 1""", (person_id, person_id)).fetchone()
    return row and dict(person_id=row[0], series=row[1], folder=Path(vault.decrypt_text(row[2])),
                        key=vault.decrypt_text(row[3]).encode(), header=row[4].encode(), last_at=row[5])


def _path(db_path):
    return Path(db_path).resolve() if db_path is not None else store.get_data_dir() / 'lya.db.enc'


def enable(folder, passphrase, *, get_session, db_path=None, approve=None, cancelled=lambda: False, clock=time.time):
    """Approve daily backups, make the first one, and only then remember the choice."""
    db_path, folder = _path(db_path), Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError('Choose an existing folder.')
    if folder.is_relative_to(db_path.parent):
        raise ValueError("Choose a folder outside LYA's own data, such as a USB drive or cloud folder.")
    key, header = _new_key(passphrase)
    s = recovery._authorize('memory_backup', {'operation': 'daily-automatic-backup', 'contents': 'all notes, tasks, reminders and routines',
                            'folder': str(folder), 'database': str(db_path)}, get_session, approve, db_path, clock)
    if cancelled():
        raise PermissionError('Cancelled.')
    now, series = clock(), secrets.token_hex(3)
    with store.store_connection(db_path) as db:
        recovery._owner(db, s)
        blob, counts = _build(db, s.person_id, key, header, now)
        if blob is None:
            raise ValueError('There is nothing to back up yet.')
        decode(blob, passphrase)  # Prove the passphrase works before relying on it.
        target = _publish(folder, series, blob, key, datetime.date.fromtimestamp(now))
        db.execute("""CREATE TABLE IF NOT EXISTS backup_settings (
            person_id TEXT PRIMARY KEY REFERENCES people(person_id), series TEXT NOT NULL,
            folder_enc TEXT NOT NULL, key_enc TEXT NOT NULL, header TEXT NOT NULL, last_at REAL NOT NULL)""")
        db.execute('INSERT OR REPLACE INTO backup_settings VALUES (?,?,?,?,?,?)',
                   (s.person_id, series, vault.encrypt_text(str(folder)), vault.encrypt_text(key.decode()),
                    header.decode(), now))
    return {**counts, 'file': str(target)}


def disable(*, get_session, db_path=None, approve=None, cancelled=lambda: False, clock=time.time):
    """Stop future backups. Files already in the chosen folder stay there."""
    db_path = _path(db_path)
    s = recovery._authorize('memory_backup', {'operation': 'stop-automatic-backup', 'database': str(db_path)},
                            get_session, approve, db_path, clock)
    with store.store_connection(db_path) as db:
        recovery._owner(db, s)
        if cancelled():
            raise PermissionError('Cancelled.')
        if _table(db):
            db.execute('DELETE FROM backup_settings WHERE person_id=?', (s.person_id,))
    return {'stopped': True}


def status(person_id, db_path=None):
    with store.store_connection(_path(db_path), read_only=True) as db:
        settings = _settings(db, person_id)
    return settings and {'folder': str(settings['folder']), 'last_at': settings['last_at']}


def run_due(db_path=None, *, clock=time.time):
    """Make today's approved backup. Return None when nothing is due."""
    db_path, now = _path(db_path), clock()
    if not db_path.exists():
        return None
    with store.store_connection(db_path, read_only=True) as db:
        settings = _settings(db)
        if not settings or 0 <= now - settings['last_at'] < EVERY:
            return None
        blob, counts = _build(db, settings['person_id'], settings['key'], settings['header'], now)
    if blob is None:
        return None  # Never replace a good backup with an empty one.
    _publish(settings['folder'], settings['series'], blob, settings['key'], datetime.date.fromtimestamp(now))
    with store.store_connection(db_path) as db:
        db.execute('UPDATE backup_settings SET last_at=? WHERE person_id=? AND series=?',
                   (now, settings['person_id'], settings['series']))
    return counts
