"""Encrypted copies in the owner's own private Backblaze B2 bucket.

Notes, tasks, reminders and routines use the daily backup format, so LYA's
Restore screen opens them.
Obsidian notes go in a second file. Both are encrypted on the laptop with the
daily-backup passphrase, so Backblaze holds only unreadable files. Nothing is
deleted there by LYA.
"""
import base64
import datetime
import json
from pathlib import Path
import re
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken

from brain import obsidian
from brain.memory_b2_backup import _B2, _token, _url
from storage import backup, places, safety, store

MAGIC = b'LYA-FILES-1\n'
FORMAT = 'lya-obsidian-files/v1'
NEEDS = {'listBuckets', 'listFiles', 'readFiles', 'writeFiles'}
NAME = re.compile(r'lya/([0-9a-f]{6})/(notes|obsidian)-(\d{4}-\d{2}-\d{2})\.(?:lya-notes|lya-files)')
KEY_ID, BUCKET = re.compile(r'[A-Za-z0-9]{12,64}'), re.compile(r'[a-zA-Z0-9][a-zA-Z0-9.-]{4,61}[a-zA-Z0-9]')
MAX_FILES_BYTES = 32 * 1024 * 1024


class Bucket(_B2):
    """One private bucket, opened with a key that is limited to it."""

    def __init__(self, cancelled=lambda: False):
        super().__init__(cancelled)
        self.deadline = time.monotonic() + 180  # A few files over a slow home connection.

    def open(self, key_id, key):
        basic = base64.b64encode(f'{_token(key_id)}:{_token(key)}'.encode()).decode()
        auth = self.decode(self.request('GET', 'https://api.backblazeb2.com/b2api/v4/b2_authorize_account',
                                        headers={'Authorization': 'Basic ' + basic}))
        try:
            space = auth['apiInfo']['storageApi']
            allowed = space['allowed']
            if not allowed.get('buckets') or len(allowed['buckets']) != 1:
                raise ValueError('Make a Backblaze key that is limited to one bucket.')
            if not NEEDS <= set(allowed['capabilities']) or not 'lya/'.startswith(allowed.get('namePrefix') or ''):
                raise ValueError('The Backblaze key needs "Read and Write" access.')
            self.bucket_id, self.bucket_name = allowed['buckets'][0]['id'], allowed['buckets'][0]['name']
            if not BUCKET.fullmatch(self.bucket_name or ''):
                raise ValueError('The Backblaze bucket name is not valid.')
            self.api, self.download = _url(space['apiUrl'], 'api'), _url(space['downloadUrl'], 'download')
            self.headers = {'Authorization': _token(auth['authorizationToken'])}
            found = self.call('b2_list_buckets', {'accountId': _token(auth['accountId']), 'bucketId': self.bucket_id})['buckets']
            if len(found) != 1 or found[0]['bucketType'] != 'allPrivate':
                raise ValueError('Use a private Backblaze bucket. This one is public.')
        except (KeyError, TypeError, AttributeError):
            raise ValueError('Backblaze sent an unexpected reply.') from None
        return self

    def names(self):
        """LYA's file names and sizes in the bucket."""
        found, start = {}, None
        for _ in range(4):
            query = {'bucketId': self.bucket_id, 'prefix': 'lya/', 'maxFileCount': 1000}
            reply = self.decode(self.request('POST', self.api + '/b2api/v4/b2_list_file_names', headers=self.headers,
                                             metadata={**query, 'startFileName': start} if start else query, limit=4_000_000))
            found.update({row['fileName']: row['contentLength'] for row in reply['files'] if NAME.fullmatch(row['fileName'])})
            start = reply.get('nextFileName')
            if not start:
                break
        return found


def seal_files(root, key, header, now, check=lambda: None):
    """Encrypt every Obsidian note that LYA can read, or return None when there is none."""
    files = {}
    for path in obsidian._markdown_files(root, check):
        raw = path.read_bytes()
        if len(raw) <= obsidian.MAX_NOTE_BYTES:
            files[path.relative_to(root).as_posix()] = base64.b64encode(raw).decode()
    if not files:
        return None, 0
    body = json.dumps({'format': FORMAT, 'created_at': now, 'files': files}, ensure_ascii=False).encode()
    blob = MAGIC + header + b'\n' + Fernet(key).encrypt(body)
    if len(blob) > MAX_FILES_BYTES:
        raise ValueError('The Obsidian notes are too large for one copy.')
    return blob, len(files)


def open_files(blob, passphrase):
    """Return {note name: bytes} from an encrypted Obsidian copy. Only the passphrase is needed."""
    try:
        if not blob.startswith(MAGIC):
            raise ValueError
        header, body = blob[len(MAGIC):].split(b'\n', 1)
        header = json.loads(header)
        key = backup._wrapping(passphrase, bytes.fromhex(header['salt'])).decrypt(header['key'].encode())
        data = json.loads(Fernet(key).decrypt(body))
        if data['format'] != FORMAT:
            raise ValueError
        files = {}
        for name, raw in data['files'].items():
            parts = name.split('/')
            if (parts[0] not in obsidian.FOLDERS or len(parts) < 2 or not name.casefold().endswith('.md')
                    or any(part in ('', '.', '..') or re.search(r'[<>:"\\|?*\x00-\x1f]', part) for part in parts)):
                raise ValueError
            files[name] = base64.b64decode(raw, validate=True)
        return files
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError):
        raise ValueError('The passphrase is wrong or the copy is damaged.') from None


def save(bucket, person_id, db_path=None, now=None):
    """Send today's encrypted copies and read them back. Return counts."""
    now = time.time() if now is None else now
    with store.store_connection(db_path, read_only=True) as db:
        settings = backup._settings(db, person_id)
        if not settings:
            raise ValueError('Turn on the daily backup first. Its passphrase protects the Backblaze copy.')
        blob, counts = backup._build(db, settings['person_id'], settings['key'], settings['header'], now)
    day = datetime.date.fromtimestamp(now).isoformat()
    parts = {} if blob is None else {f"lya/{settings['series']}/notes-{day}.lya-notes": blob}
    count = 0
    if obsidian.available():
        blob, count = seal_files(obsidian._vault_root(), settings['key'], settings['header'], now)
        if blob:
            parts[f"lya/{settings['series']}/obsidian-{day}.lya-files"] = blob
    for name, blob in parts.items():
        bucket.put(name, blob)
        if bucket.get(name, len(blob)) != blob:
            raise ValueError('Backblaze returned a different file.')
    return {**counts, 'files': count, 'bytes': sum(map(len, parts.values()))}


def run_due(db_path=None, *, clock=time.time, connect=None):
    """Send the approved daily copy. Return None when it is not connected or not due."""
    path = backup._path(db_path)
    if not path.exists():
        return None
    setup = places.choices(path).get('backblaze')
    if not setup or not setup.get('on') or 0 <= clock() - setup.get('last', 0) < backup.EVERY:
        return None
    key = places.key('BACKBLAZE_KEY')
    if not key:
        raise PermissionError('The Backblaze key is not available. Unlock Bitwarden or save the key again.')
    done = save((connect or Bucket)().open(setup['key_id'], key), setup['person'], path, clock())
    places.choose('backblaze', {**setup, 'last': clock()}, path, expected=setup)
    return done


def newest(names):
    """The latest notes copy and Obsidian copy, which may be from different days."""
    latest = {}
    for name in names:
        found = NAME.fullmatch(name)
        if found and found[3] > latest.get(found[2], ('', ''))[0]:
            latest[found[2]] = found[3], name
    return {kind: name for kind, (_, name) in latest.items()}


def bring_back(bucket, passphrase, folder):
    """Download the newest copies, prove the passphrase, and write them into a new folder."""
    sizes = bucket.names()
    chosen = newest(sizes)
    if not chosen:
        raise ValueError('There are no LYA copies in this bucket.')
    blobs = {}
    for kind, name in chosen.items():
        if sizes[name] > MAX_FILES_BYTES + 1024 or (blob := bucket.get(name, sizes[name])) is None:
            raise ValueError('A copy could not be downloaded.')
        blobs[kind] = blob
    notes = backup.decode(blobs['notes'], passphrase) if 'notes' in blobs else None
    files = open_files(blobs['obsidian'], passphrase) if 'obsidian' in blobs else {}
    target = Path(folder).resolve() / f'LYA from Backblaze {secrets.token_hex(2)}'
    target.mkdir()
    if notes is not None:
        safety.write(target / Path(chosen['notes']).name, blobs['notes'])
    for name, raw in files.items():
        path = target / 'LYA Knowledge' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        safety.write(path, raw)
    return {'folder': target, 'files': len(files),
            **{name: len((notes or {}).get(name, ())) for name in ('notes', 'tasks', 'reminders', 'routines')}}
