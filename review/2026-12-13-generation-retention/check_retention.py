"""Only generated service state in a new disposable directory. No external inputs."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'review/2026-12-13-catalogue-resources'))
from measure import NOW, OWNER, configured_service, footprint, prepare, request
from brain.catalogue_pin import capture_pin, restore_pinned
from brain.generation_retention import capture_generation, retire_generation
from brain.memory_prototype import Conflict

FLAGS = dict(synthetic_only=True, approved=True)


class MaintenanceChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='.retirement-check-', dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = prepare(self.root / 'source', OWNER, **FLAGS, clock=lambda: NOW,
                              catalogue_backup=self.root / 'backup.sqlite', latest_store=self.root / 'latest.sqlite')
        self.open_service()
        self.initial = self.current()
        self.old = capture_generation(self.service, self.initial, **FLAGS)
        self.obj, = (self.root / 'source/authority/objects').iterdir()
        self.pub, = (self.root / 'source/publications').iterdir()

    def open_service(self):
        self.service = configured_service(self.config, clock=lambda: NOW)
        self.latest = self.service.authority._latest
        self.backup = self.service.authority._catalogue

    def current(self):
        return capture_pin(self.backup, self.latest, **FLAGS)

    def advance(self):
        request(self.service, 1, 'remember permanent fixture = SYNTHETIC_BLUE')
        previous = capture_generation(self.service, self.current(), **FLAGS)
        request(self.service, 2, 'correct fixture = SYNTHETIC_GREEN')
        return previous

    def test_current_inactive_stale_damaged_receipts_and_approval(self):
        previous = self.advance()
        pin = self.current()
        current = capture_generation(self.service, pin, **FLAGS)
        for token, fingerprint in [(current, pin), (previous, pin), (self.old, self.initial),
                                   (self.old[:50], pin), (b'', pin)]:
            with self.assertRaises(ValueError):
                retire_generation(self.service, fingerprint, token, **FLAGS)
        with self.assertRaises(PermissionError):
            retire_generation(self.service, pin, self.old, approved=1, synthetic_only=True)
        self.assertEqual(footprint(self.root)['version_dirs'], 6)
        self.assertEqual(self.current(), pin)

    def test_unknown_content_and_replaced_file_preserved(self):
        self.advance()
        pin = self.current()
        extra = self.obj / 'untracked.txt'
        extra.write_bytes(b'fixture')
        with self.assertRaises(ValueError):
            retire_generation(self.service, pin, self.old, **FLAGS)
        self.assertEqual(extra.read_bytes(), b'fixture')
        extra.unlink()
        changed = self.obj / 'live.sqlite'
        original = changed.read_bytes()
        changed.write_bytes(b'X' + original[1:] if original[0] != 88 else b'Y' + original[1:])
        with self.assertRaises(ValueError):
            retire_generation(self.service, pin, self.old, **FLAGS)
        self.assertEqual(len(list(self.obj.iterdir())), 3)
        self.assertEqual(len(list((self.pub / 'pack').iterdir())), 3)
        self.assertEqual(self.current(), pin)

    def test_damaged_previous_copy_prevents_removing_an_older_one(self):
        request(self.service, 1, 'remember permanent fixture = SYNTHETIC_BLUE')
        previous, = [item for item in self.obj.parent.iterdir() if item != self.obj]
        request(self.service, 2, 'correct fixture = SYNTHETIC_GREEN')
        pin = self.current()
        (previous / 'live.sqlite').write_bytes(b'broken synthetic copy')
        with self.assertRaises(Conflict):
            retire_generation(self.service, pin, self.old, **FLAGS)
        self.assertEqual(len(list(self.obj.iterdir())), 3)
        self.assertEqual(len(list((self.pub / 'pack').iterdir())), 3)
        self.assertEqual(self.current(), pin)

    def test_restart_after_partial_retirement_and_repeated_call(self):
        self.advance()
        pin = self.current()
        unrelated = self.root / 'source/publications/unrelated'
        unrelated.mkdir()
        sentinel = unrelated / 'fixture'
        sentinel.write_bytes(b'untouched')
        def cancel():
            return not (self.pub / 'pack/backup.enc').exists()

        with self.assertRaises(InterruptedError):
            retire_generation(self.service, pin, self.old, cancelled=cancel, **FLAGS)
        self.assertFalse((self.pub / 'pack/backup.enc').exists())
        self.assertEqual(self.current(), pin)
        self.open_service()
        result = retire_generation(self.service, pin, self.old, **FLAGS)
        self.assertEqual(result['files_removed'], 6)
        self.assertFalse(self.obj.exists())
        self.assertFalse(self.pub.exists())
        self.assertEqual(retire_generation(self.service, pin, self.old, **FLAGS)['files_removed'], 0)
        self.assertEqual(sentinel.read_bytes(), b'untouched')
        self.assertIn('SYNTHETIC_GREEN', request(self.service, 3, 'recall fixture'))
        self.assertEqual(self.current(), pin)
        restored = restore_pinned(self.backup, self.root / 'restored', latest=self.latest, pin=pin,
                                  retrieve_unlock=lambda: self.service.authority._unlock,
                                  clock=lambda: NOW, **FLAGS)
        self.assertTrue(restored['quarantined'])
        self.assertEqual(restored['active_bindings'], 0)
        self.assertEqual(restored['resumed_jobs'], 0)

    def test_pending_witness_and_recovery_block_maintenance(self):
        self.advance()
        pin = self.current()
        # Roll back a test-only reservation without opening any operator settings.
        with self.latest._db() as db:
            db.execute("UPDATE heads SET pending='pending'")
        with self.assertRaises(Conflict):
            retire_generation(self.service, pin, self.old, **FLAGS)
        with self.latest._db() as db:
            db.execute('UPDATE heads SET pending=NULL')
        restore_pinned(self.backup, self.root / 'target', latest=self.latest, pin=pin,
                       retrieve_unlock=lambda: self.service.authority._unlock, clock=lambda: NOW, **FLAGS)
        with self.assertRaises(Conflict):
            retire_generation(self.service, pin, self.old, **FLAGS)
        self.assertTrue(self.obj.exists())
        self.assertTrue(self.pub.exists())


if __name__ == '__main__':
    unittest.main()
