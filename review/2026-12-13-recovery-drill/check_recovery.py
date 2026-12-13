"""Offline loss drill. No caller-selected configuration, host, key file or network."""
from contextlib import closing
import json
import os
import re
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'review/2026-10-12-memory-hardening/.drivers')]

from brain.catalogue_pin import CataloguePin, capture_pin, restore_pinned
from brain.conversation import Context, PublicTurn
from brain.memory_authority_transfer import _open_authority
from brain.memory_catalogue_backup import CatalogueBackup
from brain.memory_prototype import Conflict
from brain.memory_recovery import SyntheticRecovery
from brain.memory_recovery_latest import SyntheticRecoveryLatest
from brain.shared_memory import SharedMemoryService
from cloud.shared_memory import configured_service
from tools.prepare_shared_memory import prepare

NOW = 2_000_000_000.0
OWNER = 'a' * 64
FLAGS = dict(approved=True, synthetic_only=True)
PREFIX = '.synthetic-loss-'
SOURCE = 'source'
CATALOGUE = 'encrypted/catalogue.sqlite'
LATEST = 'witness/latest.sqlite'


def clock():
    return NOW


def turn(text, owner=OWNER, device='phone'):
    context = Context(owner, device, secrets.token_hex(32), owner, NOW + 300, True)
    return PublicTurn(secrets.token_hex(16), 'shared memory demo: ' + text, context,
                      time.monotonic() + 60, lambda: context, clock, threading.Event())


def snapshot(source, destination):
    # Only fixture databases, after the writer has exited.
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as original:
        with closing(sqlite3.connect(destination)) as copy:
            original.backup(copy)


def require(value):
    if not value:
        raise AssertionError('Unexpected recovery outcome.')


def process(home, action, payload):
    if action == 'write':
        state = home / SOURCE / 'shared-memory.local.json'
        config = {'shared_memory': {'mode': 'synthetic', 'state_file': str(state)}}
        service = configured_service(config, clock=clock)
        for text in payload['commands']:
            require(service.respond(turn(text))['publication_confirmed'])
        return

    require(not (home / SOURCE).exists())
    pin = CataloguePin(**payload['pin'])
    lineage = pin.lineage
    backup = CatalogueBackup(home / CATALOGUE, lineage, synthetic_only=True)
    latest = SyntheticRecoveryLatest(home / LATEST, synthetic_only=True)
    name = payload['destination']
    require(name == 'second' or re.fullmatch(r'tmp[a-zA-Z0-9_-]+/quarantine', name))
    target = home / name
    unlock = payload['unlock'].encode('ascii')
    if action == 'restore':
        result = restore_pinned(backup, target, latest=latest, pin=pin, retrieve_unlock=lambda: unlock,
                                clock=clock, **FLAGS)
        require(result['quarantined'] and result['publication_confirmed'])
        require(result['active_bindings'] == result['resumed_jobs'] == 0)
        require(not (target / 'shared-memory.local.json').exists())
        return

    require(action in ('corrected', 'deleted'))
    head = latest.head(lineage)
    authority = _open_authority(target, latest, unlock, lineage, head.pins.keys_digest,
                                clock, catalogue=backup)
    status = authority.head(lineage)
    require(status['recovery_pending'] and not status['writer_active'])

    def activate(owner):
        return authority.activate_restored(
            lineage, target / 'quarantine.sqlite', turn('recall colour', owner), secrets.token_hex(16),
            expected_anchor=status['anchor'], expected_epoch=status['writer_epoch'], approved=True)

    try:
        activate('f' * 64)
    except PermissionError:
        pass
    else:
        raise AssertionError('Unexpected owner admission.')
    # Even a denied operation reserves the witness first. Confirm the fence,
    # then use the explicit operator path to reconcile the rolled-back source.
    try:
        capture_pin(backup, latest, **FLAGS)
    except Conflict:
        pass
    else:
        raise AssertionError('Unresolved recovery allowed a new pin.')
    authority.reconcile_publication(lineage, approved=True)
    require(authority.head(lineage) == status)
    reply = activate(OWNER)
    require(reply['publication_confirmed'] and reply['active_bindings'] == 1 and reply['resumed_jobs'] == 0)
    revived = SharedMemoryService(authority, reply['grant'], synthetic_only=True)
    response = revived.respond(turn('recall colour', device='laptop'))['text']
    if action == 'corrected':
        require('SYNTHETIC_GREEN' in response and 'SYNTHETIC_BLUE' not in response)
        require(revived.respond(turn('forget colour'))['publication_confirmed'])
    else:
        require('No matching active' in response and 'SYNTHETIC_' not in response)
    require(capture_pin(backup, latest, **FLAGS) != pin)


class RecoveryDrill(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=ROOT, prefix=PREFIX)
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)
        for folder in ('encrypted', 'witness'):
            (self.home / folder).mkdir()
        self.source = tempfile.TemporaryDirectory(dir=self.home)
        self.addCleanup(self.source.cleanup)
        # Each child has a fixed relative source path. The test owns both directories.
        self.origin = Path(self.source.name)
        self.catalogue = self.home / CATALOGUE
        self.witness = self.home / LATEST
        config = prepare(self.origin / SOURCE, OWNER, catalogue_backup=self.catalogue,
                         latest_store=self.witness, clock=clock, **FLAGS)
        settings = json.loads(Path(config['shared_memory']['state_file']).read_text(encoding='utf-8'))
        self.unlock = settings['unlock']
        self.lineage = settings['lineage']

    def child(self, action, **data):
        # Hand generated inputs over an anonymous pipe. Do not surface child logs,
        # command text, fingerprints or credential material in test diagnostics.
        result = subprocess.run(
            [sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--fixture', action],
            cwd=self.origin if action == 'write' else self.home, input=json.dumps(data).encode('ascii'),
            env={k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ} |
                {'TMP': str(self.home), 'TEMP': str(self.home), 'TMPDIR': str(self.home)},
            capture_output=True, timeout=90, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        error = result.stderr.decode('ascii', 'ignore').strip()
        detail = error if re.fullmatch(r'\w+ [\w.-]+\.py \d+', error) else 'details withheld'
        self.assertEqual(result.returncode, 0, 'Synthetic child failed at ' + action + ' ' + detail)
        self.assertEqual(len(result.stdout), 0)

    def read_pin(self):
        backup = CatalogueBackup(self.catalogue, self.lineage, synthetic_only=True)
        latest = SyntheticRecoveryLatest(self.witness, synthetic_only=True)
        return capture_pin(backup, latest, **FLAGS)

    def test_correction_then_deletion_survive_two_source_losses(self):
        self.child('write', commands=['remember permanent colour = SYNTHETIC_BLUE'])
        old = self.read_pin()
        self.child('write', commands=['correct colour = SYNTHETIC_GREEN'])
        current = self.read_pin()
        self.assertNotEqual(old, current)
        self.source.cleanup()
        self.assertFalse(self.origin.exists())
        with tempfile.TemporaryDirectory(dir=self.home) as first:
            data = dict(destination=Path(first).name + '/quarantine', unlock=self.unlock,
                        pin=dict(lineage=self.lineage, envelope_sha256=current.envelope_sha256))
            self.child('restore', **data)
            self.child('corrected', **data)
            latest = self.read_pin()
            self.assertNotEqual(latest, current)
        self.assertFalse(Path(first).exists())
        data = dict(destination='second', unlock=self.unlock,
                    pin=dict(lineage=self.lineage, envelope_sha256=latest.envelope_sha256))
        self.child('restore', **data)
        self.child('deleted', **data)

    def test_paired_rollback_is_refused_before_key_retrieval(self):
        self.child('write', commands=['remember permanent colour = SYNTHETIC_BLUE'])
        previous = self.read_pin()
        snapshot(self.catalogue, self.home / 'old-catalogue.sqlite')
        snapshot(self.witness, self.home / 'old-latest.sqlite')
        self.child('write', commands=['forget colour'])
        current = self.read_pin()
        self.source.cleanup()
        old_copy = CatalogueBackup(self.home / 'old-catalogue.sqlite', self.lineage, synthetic_only=True)
        old_latest = SyntheticRecoveryLatest(self.home / 'old-latest.sqlite', synthetic_only=True)
        self.assertEqual(capture_pin(old_copy, old_latest, **FLAGS), previous)
        with self.assertRaises(ValueError):
            restore_pinned(old_copy, self.home / 'denied', latest=old_latest, pin=current,
                           retrieve_unlock=lambda: self.fail('Key requested for stale pair'), clock=clock, **FLAGS)
        self.assertFalse((self.home / 'denied').exists())

    def test_wrong_key_and_missing_approval_cannot_create_destination(self):
        pin = self.read_pin()
        self.source.cleanup()
        backup = CatalogueBackup(self.catalogue, self.lineage, synthetic_only=True)
        latest = SyntheticRecoveryLatest(self.witness, synthetic_only=True)
        target = self.home / 'denied'
        for approval, exception in [(1, PermissionError), (True, ValueError)]:
            with self.assertRaises(exception):
                restore_pinned(backup, target, latest=latest, pin=pin, retrieve_unlock=SyntheticRecovery.new_key,
                               clock=clock, synthetic_only=True, approved=approval)
            self.assertFalse(target.exists())
            self.assertEqual(self.read_pin(), pin)

    def test_change_during_key_retrieval_blocks_stale_recovery(self):
        pin = self.read_pin()
        backup = CatalogueBackup(self.catalogue, self.lineage, synthetic_only=True)
        latest = SyntheticRecoveryLatest(self.witness, synthetic_only=True)
        target = self.home / 'stale'

        def retrieve():
            self.child('write', commands=['remember permanent colour = SYNTHETIC_BLUE'])
            return self.unlock.encode('ascii')

        with self.assertRaises(Conflict):
            restore_pinned(backup, target, latest=latest, pin=pin, retrieve_unlock=retrieve,
                           clock=clock, **FLAGS)
        self.assertNotEqual(self.read_pin(), pin)
        self.assertFalse(target.exists())

    def test_rejects_existing_destination_and_unavailable_custody(self):
        pin = self.read_pin()
        backup = CatalogueBackup(self.catalogue, self.lineage, synthetic_only=True)
        latest = SyntheticRecoveryLatest(self.witness, synthetic_only=True)
        with self.assertRaises(FileExistsError):
            restore_pinned(backup, self.origin, latest=latest, pin=pin, clock=clock,
                           retrieve_unlock=lambda: self.fail('Key requested before path check'), **FLAGS)

        def unavailable():
            raise RuntimeError('fixture provider diagnostic')

        with self.assertRaisesRegex(PermissionError, '^Unlock provider unavailable[.]$'):
            restore_pinned(backup, self.home / 'missing', latest=latest, pin=pin, clock=clock,
                           retrieve_unlock=unavailable, **FLAGS)
        self.assertFalse((self.home / 'missing').exists())
        self.assertFalse(list(self.home.glob('.pinned-*')))
        self.assertEqual(self.read_pin(), pin)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--fixture']:
        cwd = Path.cwd().resolve()
        home = cwd.parent if sys.argv[2] == 'write' else cwd
        if home.parent != ROOT or not home.name.startswith(PREFIX):
            raise SystemExit('Disposable fixture required.')
        try:
            process(cwd, sys.argv[2], json.loads(sys.stdin.buffer.read(4096)))
        except Exception as exc:
            # Report only a type and line number for isolated failure diagnosis.
            trace = exc.__traceback__
            while trace.tb_next:
                trace = trace.tb_next
            raise SystemExit(type(exc).__name__ + ' ' + Path(trace.tb_frame.f_code.co_filename).name +
                             ' ' + str(trace.tb_lineno)) from None
    else:
        unittest.main()
