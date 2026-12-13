"""Disposable signed fixtures, loopback HTTP and fake catalogue backups only."""
from contextlib import closing
from functools import partial
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from brain.memory_authority_transfer import _open_authority
from brain.memory_catalogue_backup import CatalogueBackup
from brain.memory_prototype import Conflict
from brain.memory_recovery_latest import SyntheticRecoveryLatest
from brain.shared_memory import SharedMemoryService
from cloud.shared_memory import configured_service
import test_shared_memory as fixtures
import test_shared_memory_http as http_fixtures


class CatalogueIntegrationChecks(unittest.TestCase):
    desktop = fixtures.SharedMemoryChecks.desktop
    post = http_fixtures.SharedMemoryHTTPChecks.post

    def setUp(self):
        survivor = tempfile.TemporaryDirectory(prefix='catalogue-survivor-')
        self.addCleanup(survivor.cleanup)
        self.survivor = Path(survivor.name)
        self.backup_path = self.survivor / 'catalogue.sqlite'
        self.latest_path = self.survivor / 'latest.sqlite'
        prepare = partial(fixtures.prepare, catalogue_backup=self.backup_path, latest_store=self.latest_path)
        with patch.object(fixtures, 'prepare', prepare):
            http_fixtures.SharedMemoryHTTPChecks.setUp(self)
        self.lineage = self.service.grant.lineage
        self.latest = SyntheticRecoveryLatest(self.latest_path, synthetic_only=True)
        self.backup = CatalogueBackup(self.backup_path, self.lineage, synthetic_only=True)

    def test_automatic_catalogue_follows_both_clients_through_source_loss(self):
        old = self.service.grant
        unlock = self.service.authority._unlock
        initial = self.backup.read(self.latest)[1]
        self.desktop('remember permanent colour = SYNTHETIC_BLUE')
        first = self.backup.read(self.latest)[1]
        self.assertNotEqual(initial, first)
        self.f.phone.app.shared_memory = configured_service(self.config, clock=lambda: self.f.now)
        change = {'id': 'a' * 32, 'text': 'shared memory demo: correct colour = SYNTHETIC_GREEN'}
        self.assertEqual(self.post('/chat', change)[0], 200)
        blob, second = self.backup.read(self.latest)
        self.assertNotEqual(first, second)
        self.assertNotIn(b'SYNTHETIC_GREEN', blob)
        self.assertIn('SYNTHETIC_GREEN', self.desktop('recall colour'))
        self.assertEqual(self.backup.read(self.latest)[1], second)
        self.assertEqual(self.post('/chat', change)[0], 200)
        self.assertEqual(self.backup.read(self.latest)[1], second)

        self.f.brain.shared_memory = self.f.phone.app.shared_memory = self.service = None
        self.source.cleanup()
        self.assertFalse(self.home.exists())
        target = self.survivor / 'recovery'
        out = self.backup.restore(target, latest=self.latest, unlock_key=unlock,
                                  approved=True, clock=lambda: self.f.now)
        self.assertTrue(out['quarantined'])
        self.assertEqual((out['active_bindings'], out['resumed_jobs']), (0, 0))
        head = self.latest.head(self.lineage)
        restored = _open_authority(target, self.latest, unlock, self.lineage, head.pins.keys_digest,
                                   lambda: self.f.now, catalogue=self.backup)
        with self.assertRaises(PermissionError):
            SharedMemoryService(restored, old, synthetic_only=True)
        self.f.fresh_phone_owner()
        reply = restored.activate_restored(
            self.lineage, out['quarantine'], self.f.phone_turn(), 'b' * 32,
            expected_anchor=out['anchor'], expected_epoch=out['writer_epoch'], approved=True)
        self.assertEqual((reply['active_bindings'], reply['resumed_jobs']), (1, 0))
        revived = SharedMemoryService(restored, reply['grant'], synthetic_only=True)
        self.f.brain.shared_memory = self.f.phone.app.shared_memory = revived
        self.assertIn('SYNTHETIC_GREEN', self.desktop('recall colour'))
        reactivated = self.backup.read(self.latest)[1]
        self.assertNotEqual(reactivated, second)
        forget = {'id': 'c' * 32, 'text': 'shared memory demo: forget colour'}
        self.assertEqual(self.post('/chat', forget)[0], 200)
        self.assertNotEqual(self.backup.read(self.latest)[1], reactivated)
        self.assertIn('No matching active', self.desktop('recall colour'))
        self.assertFalse(self.home.exists())
        self.assertEqual(self.f.phone.calls, [])

    def test_interrupted_receipt_commit_blocks_until_explicit_reconciliation(self):
        prior = self.backup.read(self.latest)[1]
        request = {'id': 'd' * 32, 'text': 'shared memory demo: remember permanent colour = SYNTHETIC_RED'}
        publisher = self.service.authority._catalogue
        publish = publisher.publish_authority

        def interrupt(*args):
            publish(*args)
            raise OSError('SYNTHETIC_ERROR_AFTER_BACKUP')

        with patch.object(publisher, 'publish_authority', side_effect=interrupt):
            status, body = self.post('/chat', request)
        self.assertEqual(status, 503)
        self.assertNotIn('SYNTHETIC', body)
        with self.latest._db() as trusted:
            _, slot, digest = self.backup._receipt(trusted)
            self.assertEqual(digest, prior)
            with self.backup._open_backup() as db:
                self.backup._verify_slot(db, slot, prior)
        with self.assertRaises(Conflict):
            self.backup.read(self.latest)
        self.assertEqual(self.post('/chat', request)[0], 503)
        reopened = configured_service(self.config, clock=lambda: self.f.now)
        reopened.authority.reconcile_publication(self.lineage, approved=True)
        published = self.backup.read(self.latest)[1]
        self.assertNotEqual(published, prior)
        self.assertEqual(self.post('/chat', request)[0], 200)
        self.assertEqual(self.backup.read(self.latest)[1], published)
        self.assertIn('SYNTHETIC_RED', self.desktop('recall colour'))
        with closing(sqlite3.connect(self.backup_path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM slots').fetchone()[0], 2)

    def test_missing_receipt_or_corrupt_active_slot_cannot_select_the_other_slot(self):
        self.desktop('remember permanent colour = SYNTHETIC_BLUE')
        old, _ = self.backup.read(self.latest)
        self.desktop('correct colour = SYNTHETIC_GREEN')
        with self.latest._db() as trusted:
            _, slot, _ = self.backup._receipt(trusted)
        with self.backup._open_backup() as conn:
            self.assertEqual(conn.execute('SELECT blob FROM slots WHERE slot=?', (1 - slot,)).fetchone()[0], old)
            conn.execute('UPDATE slots SET blob=? WHERE slot=?', (old, slot))
        target = self.survivor / 'refused'
        with self.assertRaises(Conflict):
            self.backup.restore(target, latest=self.latest, unlock_key=self.service.authority._unlock,
                                approved=True, clock=lambda: self.f.now)
        self.assertFalse(target.exists())
        with self.latest._db() as trusted:
            trusted.execute('DELETE FROM catalogue_receipts')
        with self.assertRaisesRegex(Conflict, 'Missing catalogue receipt'):
            self.backup.read(self.latest)
        with self.assertRaisesRegex(Conflict, 'Missing catalogue receipt'):
            self.service.authority.reconcile_publication(self.lineage, approved=True)
        with self.latest._db() as trusted:
            self.assertIsNone(trusted.execute('SELECT 1 FROM catalogue_receipts').fetchone())

    def test_cancelled_inactive_slot_write_never_replaces_the_current_receipt(self):
        blob, digest = self.backup.read(self.latest)
        with self.latest._db() as trusted:
            _, slot, _ = self.backup._receipt(trusted)
        checks = iter((False, True))
        with self.assertRaises(InterruptedError):
            self.backup._write_slot(1 - slot, b'SYNTHETIC_UNCONFIRMED', lambda: next(checks))
        self.assertEqual(self.backup.read(self.latest)[1], digest)
        with patch('brain.memory_catalogue_backup.MAX_BLOB', len(blob) - 1):
            with self.assertRaises(Conflict):
                self.backup.read(self.latest)
            with self.assertRaises(ValueError):
                self.backup._write_slot(1 - slot, blob, lambda: False)
        self.assertEqual(self.backup.read(self.latest)[1], digest)

    def test_missing_backup_returns_retryable_error_without_recreation(self):
        saved = self.backup_path.read_bytes()
        self.backup_path.unlink()
        request = {'id': 'b' * 32, 'text': 'shared memory demo: remember permanent colour = SYNTHETIC_BLUE'}
        status, body = self.post('/chat', request)
        self.assertEqual(status, 503)
        self.assertNotIn('SYNTHETIC_BLUE', body)
        self.assertFalse(self.backup_path.exists())
        with self.assertRaises(Conflict):
            self.service.authority.reconcile_publication(self.lineage, approved=True)
        self.assertFalse(self.backup_path.exists())
        self.backup_path.write_bytes(saved)
        self.service.authority.reconcile_publication(self.lineage, approved=True)
        self.assertEqual(self.post('/chat', request)[0], 200)
        self.assertIn('SYNTHETIC_BLUE', self.desktop('recall colour'))

    def test_wrong_lineage_and_unapproved_restore_refused_without_output(self):
        wrong = CatalogueBackup(self.backup_path, 'f' * 32, synthetic_only=True)
        with self.assertRaises(ValueError):
            wrong.read(self.latest)
        target = self.survivor / 'never-created'
        with self.assertRaises(PermissionError):
            self.backup.restore(target, latest=self.latest, unlock_key=self.service.authority._unlock,
                                approved=1, clock=lambda: self.f.now)
        self.assertFalse(target.exists())


class CatalogueSetupChecks(unittest.TestCase):
    def test_pair_and_paths_are_checked_before_creating_source(self):
        with tempfile.TemporaryDirectory() as folder:
            parent = Path(folder)
            home = parent / 'source'
            backup = parent / 'backup'
            latest = parent / 'latest'
            sentinel = parent / 'keep'
            sentinel.write_bytes(b'SYNTHETIC_KEEP')
            for dest, witness in ((backup, None), (None, latest), (backup, backup),
                                  (home / 'backup', latest), (sentinel, latest), (backup, sentinel)):
                with self.subTest(dest=dest, witness=witness), self.assertRaises(ValueError):
                    fixtures.prepare(home, 'a' * 64, approved=True, synthetic_only=True,
                                     catalogue_backup=dest, latest_store=witness)
                self.assertFalse(home.exists())
                self.assertFalse(backup.exists())
                self.assertFalse(latest.exists())
            self.assertEqual(sentinel.read_bytes(), b'SYNTHETIC_KEEP')

    def test_backup_has_no_implicit_real_data_mode(self):
        with self.assertRaises(PermissionError):
            CatalogueBackup('unused', 'a' * 32)
        with self.assertRaises(PermissionError):
            CatalogueBackup.create('unused', 'a' * 32, None, synthetic_only=True, approved=1)
