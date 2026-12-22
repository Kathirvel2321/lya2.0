"""Explicit retirement for generated two-slot catalogues in exclusive test folders.

Capture a sealed receipt while a generation is current. Keep the receipt until
a later approved maintenance pass succeeds. No directory discovery or scheduling.
"""
import base64
from contextlib import contextmanager
import hashlib
import json

from cryptography.fernet import InvalidToken
from brain.catalogue_pin import CataloguePin
from brain.generation_files import generation_layout, inspect_generation
from brain.memory_authority_transfer import MAGIC, MARKER, MAX_BLOB
from brain.memory_catalogue_backup import CatalogueBackup
from brain.memory_custody import _approval, _cipher
from brain.memory_prototype import Conflict, _id, _json, _unlinked
from brain.memory_recovery import _integer, _unique
from brain.memory_recovery_latest import _decode
from brain.retention_queue import load_queue, save_queue
from brain.shared_memory import SharedMemoryService

DOMAIN = b'LYA-SYNTHETIC-RETIRE-1\n'


def _directories(authority, object_id, epoch):
    objects = authority._repository.path / 'objects' / _id(object_id)
    publication = authority._publications / f'{object_id}-{_integer(epoch)}'
    return objects, publication


def _envelope_header(blob, cipher):
    if not blob.startswith(MAGIC):
        raise Conflict('Expected encrypted catalogue.')
    try:
        data = json.loads(cipher.decrypt(blob[len(MAGIC):]), object_pairs_hook=_unique)
        live = base64.b64decode(data['files']['live.sqlite'], validate=True)
        return _id(data['object_id']), _decode(_json(data['head'])), hashlib.sha256(live).hexdigest()
    except (InvalidToken, KeyError, ValueError, TypeError, RecursionError):
        raise Conflict('Invalid encrypted catalogue.') from None


@contextmanager
def _locked(service, pin):
    if type(service) is not SharedMemoryService or type(pin) is not CataloguePin:
        raise TypeError('Exact synthetic service and current fingerprint required.')
    pin.__post_init__()
    auth = service.authority
    backup = auth._catalogue
    if type(backup) is not CatalogueBackup or backup.lineage != pin.lineage:
        raise Conflict('Expected the matching two-slot catalogue.')
    base = auth._repository.path.parent
    marker = base / MARKER
    _unlinked(marker)
    if marker.exists() or auth._publications != base / 'publications':
        raise Conflict('Expected an active service with the standard layout.')
    # Same lock order as publication. The source lock also serializes other processes.
    with service.lock, auth._repository._db() as db, auth._latest._db() as trusted:
        auth._grant(db, service.grant)
        if (db.execute('SELECT COUNT(*) FROM latest').fetchone()[0] != 1
                or db.execute('SELECT 1 FROM recoveries').fetchone()
                or trusted.execute('SELECT 1 FROM heads WHERE pending IS NOT NULL').fetchone()):
            raise Conflict('Require one idle, active publication.')
        row, head, _, entry, _ = auth._link(db, pin.lineage)
        receipt, slot, digest = backup._receipt(trusted)
        if (row['operation_id'] is not None or head != receipt or digest != pin.envelope_sha256
                or auth._latest._confirmed(trusted, pin.lineage) != head):
            raise Conflict('Current publication differs from the trusted fingerprint.')
        with backup._open_backup() as slots:
            blob = backup._verify_slot(slots, slot, digest)
            cipher = _cipher(auth._unlock)
            object_id, observed, sealed_live = _envelope_header(blob, cipher)
            if observed != head or entry['object_id'] != object_id:
                raise Conflict('Backup and active source disagree.')
            epoch = head.pins.state.writer_epoch
            paths = _directories(auth, object_id, epoch)
            files = inspect_generation(*paths)
            live = db.execute('SELECT live_sha256 FROM writers WHERE lineage=?', (pin.lineage,)).fetchone()[0]
            if sealed_live != live:
                raise Conflict('Encrypted snapshot differs from the committed database.')
            _verify_files(files, head, live)
            yield cipher, slots, slot, dict(lineage=pin.lineage, epoch=epoch, object_id=object_id,
                                            sequence=head.pins.state.anchor.sequence, files=files)


def capture_generation(service, pin, *, synthetic_only=False, approved=False):
    """Issue an authenticated receipt for the exact files of one confirmed version."""
    _approval(synthetic_only, approved, lambda: False)
    with _locked(service, pin) as (cipher, _, _, current):
        return cipher.encrypt(DOMAIN + _json(current).encode('ascii'))


def _open_receipt(ticket, cipher):
    if type(ticket) is not bytes or not 0 < len(ticket) <= 8192:
        raise ValueError('Expected a bounded generation receipt.')
    try:
        payload = cipher.decrypt(ticket)
        if not payload.startswith(DOMAIN):
            raise ValueError
        data = json.loads(payload[len(DOMAIN):], object_pairs_hook=_unique)
        if type(data) is not dict or set(data) != {'lineage', 'epoch', 'object_id', 'sequence', 'files'}:
            raise ValueError
        _id(data['lineage'])
        _id(data['object_id'])
        _integer(data['epoch'])
        _integer(data['sequence'])
        return data
    except (InvalidToken, ValueError, TypeError, RecursionError):
        raise Conflict('Invalid generation receipt.') from None


def _verify_files(files, head, live):
    pins = head.pins
    expected = {
        'object/live.sqlite': live,
        'object/backup.enc': pins.backup_sha256,
        'object/checkpoint.enc': pins.state.anchor.sha256,
        'publication/trust.enc': head.trust_digest,
        'publication/pack/backup.enc': pins.backup_sha256,
        'publication/pack/checkpoint.enc': pins.state.anchor.sha256,
        'publication/pack/keys.enc': pins.keys_digest,
    }
    if any(files[name][3] != digest for name, digest in expected.items()):
        raise Conflict('Retained files differ from their confirmed records.')


def _targets(obj, pub):
    for name, folder, files in reversed(generation_layout(obj, pub)):
        for filename in files:
            yield f'{name}/{filename}', folder / filename, False
        yield name, folder, True


def _check_age(auth, old, current, slots, slot, cipher):
    if (old['lineage'] != current['lineage'] or old['epoch'] != current['epoch']
            or old['object_id'] == current['object_id'] or old['sequence'] >= current['sequence']):
        raise Conflict('Require an older version from the same writer generation.')
    row = slots.execute("SELECT blob FROM slots WHERE slot=? AND typeof(blob)='blob' "
                        "AND length(blob) BETWEEN 1 AND ?", (1 - slot, MAX_BLOB)).fetchone()
    if not row:
        raise Conflict('Two recoverable generations required.')
    previous_id, previous, live = _envelope_header(row[0], cipher)
    if (previous is None or previous_id in (old['object_id'], current['object_id'])
            or previous.pins.state.anchor.lineage != current['lineage']
            or previous.pins.state.writer_epoch != current['epoch']
            or not old['sequence'] < previous.pins.state.anchor.sequence < current['sequence']):
        raise Conflict('Both catalogue generations are protected.')
    # Do not retire a third copy if the previous one has already been damaged.
    paths = _directories(auth, previous_id, current['epoch'])
    _verify_files(inspect_generation(*paths), previous, live)


def retire_generation(service, pin, ticket, *, synthetic_only=False, approved=False, cancelled=lambda: False):
    """Retire exactly one previously captured pair. Repeat with the same receipt after interruption."""
    _approval(synthetic_only, approved, cancelled)
    with _locked(service, pin) as (cipher, slots, slot, current):
        old = _open_receipt(ticket, cipher)
        _check_age(service.authority, old, current, slots, slot, cipher)
        return _retire_files(service.authority, old, current, cancelled)


def _retire_files(auth, old, current, cancelled):
    obj, pub = _directories(auth, old['object_id'], old['epoch'])
    expected = old['files']
    if type(expected) is not dict or set(expected) != set(current['files']):
        raise Conflict('Expected the complete generation manifest.')
    remaining = inspect_generation(obj, pub, expected=expected)
    removed = 0
    size = 0
    for name, path, directory in _targets(obj, pub):
        if name not in remaining:
            continue
        _approval(True, True, cancelled)
        # Recheck after cancellation callbacks and before each individual change.
        if name not in inspect_generation(obj, pub, expected=expected):
            raise Conflict('Generation changed during maintenance.')
        if directory:
            path.rmdir()
        else:
            path.unlink()
            removed += 1
            size += remaining[name][2]
    if inspect_generation(obj, pub, expected=expected):
        raise Conflict('Unexpected remaining files.')
    return dict(files_removed=removed, bytes_removed=size, synthetic_only=True)


def _history(tickets, cipher, current):
    """A saved receipt can only select an older version of this same writer."""
    records = [_open_receipt(token, cipher) for token in tickets]
    previous = -1
    for item in records:
        if (item['lineage'] != current['lineage'] or item['epoch'] != current['epoch']
                or not previous < item['sequence'] <= current['sequence']
                or (item['sequence'] == current['sequence'] and item != current)):
            raise Conflict('Saved history does not match this writer.')
        previous = item['sequence']
    if len({rec['object_id'] for rec in records}) != len(records):
        raise Conflict('Duplicate generation in saved history.')
    return records


def record_generation(service, pin, *, initialize=False, synthetic_only=False, approved=False):
    """Persist the current receipt before any cleanup, with room for one pending pair."""
    _approval(synthetic_only, approved, lambda: False)
    with _locked(service, pin) as (cipher, slots, _, current):
        tickets = load_queue(slots, cipher, initialize=initialize)
        history = _history(tickets, cipher, current)
        if history and history[-1] == current:
            return len(tickets)
        if len(tickets) >= 3:
            raise Conflict('Finish the pending retirement before recording another generation.')
        tickets.append(cipher.encrypt(DOMAIN + _json(current).encode('ascii')))
        save_queue(slots, cipher, tickets)
        return len(tickets)


def retire_recorded(service, pin, *, synthetic_only=False, approved=False, cancelled=lambda: False):
    """Retire one explicitly recorded old pair. Never infer a ticket from directory names."""
    _approval(synthetic_only, approved, cancelled)
    with _locked(service, pin) as (cipher, slots, slot, current):
        tickets = load_queue(slots, cipher)
        history = _history(tickets, cipher, current)
        if len(tickets) < 3:
            return dict(files_removed=0, bytes_removed=0, synthetic_only=True, retained=len(tickets))
        old = history[0]
        _check_age(service.authority, old, current, slots, slot, cipher)
        result = _retire_files(service.authority, old, current, cancelled)
        # The sealed oldest receipt stays committed until all removals finish.
        # Process death rolls this SQLite update back. Already absent files are
        # accepted only against the original authenticated manifest on retry.
        _approval(synthetic_only, approved, cancelled)
        save_queue(slots, cipher, tickets[1:])
        return {**result, 'retained': len(tickets) - 1}
