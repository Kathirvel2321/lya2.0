"""Crash only a synthetic maintenance worker inside a disposable, generated service."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'review/2026-12-13-catalogue-resources'))
from measure import NOW, OWNER, configured_service, footprint, prepare, request
from brain.catalogue_pin import CataloguePin, capture_pin, restore_pinned
from brain import generation_retention as retention
from brain.memory_prototype import Conflict

FLAGS = dict(approved=True, synthetic_only=True)
PREFIX = '.maintenance-restart-'


def service_at(root):
    config = {'shared_memory': {'mode': 'synthetic', 'state_file': str(root / 'source/shared-memory.local.json')}}
    return configured_service(config, clock=lambda: NOW)


def worker(action):
    root = Path.cwd().resolve()
    if root.parent != ROOT or not root.name.startswith(PREFIX):
        raise SystemExit('Expected a disposable service.')
    packet = json.loads(sys.stdin.buffer.read(1024))
    service = service_at(root)
    pin = CataloguePin(**packet)
    if action == 'during':
        original = Path.unlink

        def stop_after_first(path, *args, **kwargs):
            original(path, *args, **kwargs)
            if path.name == 'backup.enc' and path.parent.name == 'pack':
                os._exit(71)

        with patch.object(Path, 'unlink', stop_after_first):
            retention.retire_recorded(service, pin, **FLAGS)
        raise AssertionError('First retirement was not interrupted.')
    if action == 'uncommitted':
        save = retention.save_queue

        def stop_after_save(db, cipher, tickets):
            save(db, cipher, tickets)
            if len(tickets) == 2 and db.in_transaction:
                os._exit(72)

        with patch.object(retention, 'save_queue', stop_after_save):
            retention.retire_recorded(service, pin, **FLAGS)
        raise AssertionError('Receipt transaction was not interrupted.')
    if action != 'resume':
        raise ValueError('Unknown test boundary.')
    result = retention.retire_recorded(service, pin, **FLAGS)
    print(json.dumps(result))


class RestartChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix=PREFIX, dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        prepare(self.root / 'source', OWNER, clock=lambda: NOW, catalogue_backup=self.root / 'backup.sqlite',
                latest_store=self.root / 'latest.sqlite', **FLAGS)
        self.service = service_at(self.root)
        self.backup = self.service.authority._catalogue
        self.latest = self.service.authority._latest
        self.pin = capture_pin(self.backup, self.latest, **FLAGS)

    def remember(self, initialize=False):
        self.pin = capture_pin(self.backup, self.latest, **FLAGS)
        return retention.record_generation(self.service, self.pin, initialize=initialize, **FLAGS)

    def populate(self):
        self.assertEqual(self.remember(initialize=True), 1)
        request(self.service, 1, 'remember permanent fixture = SYNTHETIC_BLUE')
        self.assertEqual(self.remember(), 2)
        request(self.service, 2, 'correct fixture = SYNTHETIC_GREEN')
        self.assertEqual(self.remember(), 3)
        self.assertEqual(self.remember(), 3)
        self.assertEqual(footprint(self.root)['version_dirs'], 6)

    def run_worker(self, action, expected):
        result = subprocess.run(
            [sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--worker', action],
            cwd=self.root, timeout=60, capture_output=True,
            input=json.dumps(vars(self.pin)).encode('ascii'),
            env={k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ} |
                {'TEMP': str(self.root), 'TMP': str(self.root), 'TMPDIR': str(self.root)},
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertEqual(result.returncode, expected, 'Unexpected child exit at ' + action)
        if expected:
            self.assertFalse(result.stdout)
            return
        return json.loads(result.stdout)

    def crash(self, action, code, remaining):
        self.populate()
        self.service = None
        self.run_worker(action, code)
        self.assertEqual(self.pin, capture_pin(self.backup, self.latest, **FLAGS))
        result = self.run_worker('resume', 0)
        self.assertEqual((result['files_removed'], result['retained']), (remaining, 2))
        self.assertEqual(footprint(self.root)['version_dirs'], 4)
        self.service = service_at(self.root)
        self.assertEqual(self.remember(), 2)
        self.assertEqual(retention.retire_recorded(self.service, self.pin, **FLAGS)['files_removed'], 0)
        self.assertIn('SYNTHETIC_GREEN', request(self.service, 3, 'recall fixture'))
        request(self.service, 4, 'forget fixture')
        self.assertEqual(self.remember(), 3)
        self.assertEqual(self.run_worker('resume', 0)['files_removed'], 7)
        self.assertEqual(footprint(self.root)['version_dirs'], 4)
        self.assertIn('No matching active', request(self.service, 5, 'recall fixture'))
        result = restore_pinned(self.backup, self.root / 'quarantine', latest=self.latest, pin=self.pin,
                                retrieve_unlock=lambda: self.service.authority._unlock,
                                clock=lambda: NOW, **FLAGS)
        self.assertTrue(result['quarantined'])
        self.assertEqual((result['active_bindings'], result['resumed_jobs']), (0, 0))

    def test_exit_after_first_file(self):
        self.crash('during', 71, 6)

    def test_exit_after_files_before_sqlite_commit(self):
        self.crash('uncommitted', 72, 0)

    def test_uninitialized_and_corrupted_history_are_never_rebuilt(self):
        with self.assertRaisesRegex(RuntimeError, "queue table missing"):
            self.remember()
        with self.assertRaises(PermissionError):
            retention.record_generation(self.service, self.pin, initialize=True, synthetic_only=True, approved=1)
        self.populate()
        with self.backup._open_backup() as db:
            column = db.execute('PRAGMA table_info(maintenance_receipts)').fetchall()
            self.assertEqual(len(column), 2)
            # Use fixed test schema with a single sealed BLOB.
            db.execute("UPDATE maintenance_receipts SET payload=zeroblob(length(payload))")
        for setup in [False, True]:
            with self.assertRaises(ValueError):
                self.remember(initialize=setup)
        with self.assertRaises(ValueError):
            retention.retire_recorded(self.service, self.pin, **FLAGS)
        self.assertEqual(footprint(self.root)['version_dirs'], 6)
        self.assertEqual(self.pin, capture_pin(self.backup, self.latest, **FLAGS))

    def test_capacity_preserves_pending_work_and_does_not_overwrite(self):
        self.populate()
        before = self.pin
        request(self.service, 3, 'correct fixture = SYNTHETIC_AMBER')
        with self.assertRaises(Conflict):
            self.remember()
        with self.assertRaises(Conflict):
            retention.retire_recorded(self.service, before, **FLAGS)
        self.assertEqual(footprint(self.root)['version_dirs'], 8)
        self.assertEqual(self.run_worker('resume', 0)['files_removed'], 7)
        self.assertEqual(self.remember(), 3)
        self.assertEqual(self.run_worker('resume', 0)['files_removed'], 7)
        self.assertEqual(footprint(self.root)['version_dirs'], 4)
        self.assertIn('SYNTHETIC_AMBER', request(self.service, 4, 'recall fixture'))


if __name__ == '__main__':
    if sys.argv[1:2] == ['--worker']:
        worker(sys.argv[2])
    else:
        unittest.main()
