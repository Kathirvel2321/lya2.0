"""Automatic copies, repair and daily backups with fake people and temporary keys."""
import contextlib
import datetime
import io
import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from PySide6.QtWidgets import QApplication, QMessageBox

sys.path.insert(0, str(Path(__file__).parent / 'desktop'))
from brain import notes, tasks
from desktop.recovery import RecoveryDialog
from security import vault
from security.approval import ApprovalGate
from security.policy import Session
from storage import backup, recovery, safety, store
from tools import check_storage

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)
PHRASE = 'synthetic river lamp ticket'


class StorageCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='lya-safety-')
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.key = self.start(patch.object(vault, '_F', Fernet(Fernet.generate_key())))
        self.start(patch.dict(os.environ, {'LYA_DATA_DIR': str(self.home / 'data')}))
        self.db = self.home / 'data/lya.db.enc'
        self.usb = self.home / 'usb'
        self.usb.mkdir()
        self.owner = store.create_person('Fake owner', 'admin', db_path=self.db)
        self.now = time.time()
        self.approvals = []

    def start(self, patcher):
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def note(self, label, value='Synthetic value'):
        return notes.save(self.owner, label, value, 'permanent', db_path=self.db)

    def labels(self, db=None, owner=None):
        return {row['key'] for row in notes.retrieve(owner or self.owner, '', db_path=db or self.db)}

    def options(self, owner=None, db=None):
        session = Session('admin', 'Fixture', 'session', owner or self.owner, self.now + 90 * 86400)

        def approve(challenge):
            self.approvals.append(challenge)
            return challenge
        return dict(get_session=lambda: session, db_path=db or self.db, clock=lambda: self.now,
                    approve=ApprovalGate(approve, wall_clock=lambda: self.now))


class CopyTests(StorageCase):
    def dated(self):
        return sorted(path.name for path in safety.folder(self.db).glob('????-??-??.enc'))

    def test_every_save_updates_the_latest_copy(self):
        self.note('First')
        copy = safety.folder(self.db) / 'latest.enc'
        self.assertEqual(copy.read_bytes(), self.db.read_bytes())
        self.assertNotIn(b'First', copy.read_bytes())

    def test_lost_or_damaged_memory_is_never_replaced_by_an_empty_one(self):
        self.note('Precious')
        good = self.db.read_bytes()
        for damage in (lambda: self.db.unlink(), lambda: self.db.write_bytes(b''),
                       lambda: self.db.write_bytes(good[:len(good) // 2])):
            self.db.write_bytes(good)
            damage()
            before = self.db.read_bytes() if self.db.exists() else None
            for read_only in (True, False):
                with self.assertRaises(store.StoreDamaged):
                    with store.store_connection(self.db, read_only=read_only):
                        pass
            self.assertEqual(self.db.read_bytes() if self.db.exists() else None, before)
            safety.restore(self.db, safety.copies(self.db)[0])
            self.assertEqual(self.labels(), {'Precious'})

    def test_dated_copies_hold_the_day_before_and_expire(self):
        target = self.home / 'plain.enc'
        for day in range(1, 11):
            today = datetime.date(2030, 1, day)
            safety.keep(target, b'before %d' % day, b'after', today=today)
            safety.keep(target, b'later change', b'after', today=today)
        dated = safety.copies(target)[1:]
        self.assertEqual([path.stem for path in dated], [f'2030-01-{day:02}' for day in range(10, 3, -1)])
        self.assertEqual(dated[0].read_bytes(), b'before 10')

    def test_forgetting_removes_older_copies(self):
        self.note('Private thing')
        self.note('Other')
        self.assertTrue(self.dated())
        self.assertEqual(store.forget(self.owner, 'No such note', db_path=self.db), 0)
        self.assertTrue(self.dated())
        store.forget(self.owner, 'Private thing', db_path=self.db)
        for path in safety.copies(self.db):
            with store.store_connection(path, read_only=True) as db:
                kept = {vault.decrypt_text(row[0]) for row in db.execute('SELECT key_enc FROM memories')}
            self.assertNotIn('Private thing', kept)

    def test_a_failed_copy_does_not_fail_the_save(self):
        real = safety.write

        def full(path, data):
            if path.parent == safety.folder(self.db):
                raise OSError('synthetic full disk')
            real(path, data)
        with patch.object(safety, 'write', full):
            self.note('Saved anyway')
        self.assertEqual(self.labels(), {'Saved anyway'})

    def test_missing_key_is_restored_and_never_replaced(self):
        folder = self.home / 'keys'
        folder.mkdir()
        fake = types.SimpleNamespace(CryptProtectData=lambda raw, *a: b'wrapped' + raw,
                                     CryptUnprotectData=lambda blob, *a: ('', blob.removeprefix(b'wrapped')))
        path = folder / 'master.key.dpapi'
        with patch.object(vault, 'KEY_PATH', str(path)), patch.object(vault, '_NEW_KEY_PATH', str(path)), patch.object(vault, 'win32crypt', fake), \
             patch.object(vault, '_F', None), patch.object(vault, '_BLOB', None), \
             patch.dict(os.environ, {'LYA_DATA_DIR': str(self.home / 'second')}):
            target = self.home / 'second/lya.db.enc'
            owner = store.create_person('Fake owner', 'admin', db_path=target)
            original = path.read_bytes()
            path.unlink()
            vault._F = None
            with self.assertRaises(vault.KeyMissing):
                store.get_person(owner, db_path=target)
            self.assertFalse(path.exists())
            self.assertTrue(safety.restore_key(target))
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(store.get_person(owner, db_path=target)['display_name'], 'Fake owner')

    def tool(self, *args, answer=''):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = check_storage.main(list(args), ask=lambda prompt: answer)
        return code, output.getvalue()

    def test_check_tool_reports_counts_and_repairs_on_request(self):
        self.note('Private label')
        code, text = self.tool()
        self.assertEqual(code, 0)
        self.assertIn('healthy, 1 notes', text)
        self.assertNotIn('Private label', text)
        self.db.write_bytes(b'damaged')
        self.assertEqual(self.tool()[0], 1)
        self.assertEqual(self.db.read_bytes(), b'damaged')
        self.assertEqual(self.tool(answer='1')[0], 0)
        self.assertEqual(self.labels(), {'Private label'})
        self.assertEqual([path.read_bytes() for path in self.db.parent.glob('*.replaced-*')], [b'damaged'])

    def test_desktop_offers_repair_before_starting(self):
        from desktop.app import memory_ready
        self.note('Precious')
        self.assertTrue(memory_ready())
        self.db.write_bytes(b'damaged')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No):
            self.assertFalse(memory_ready())
        self.assertEqual(self.db.read_bytes(), b'damaged')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(memory_ready())
        self.assertEqual(self.labels(), {'Precious'})


class BackupTests(StorageCase):
    def files(self):
        return sorted(self.usb.glob('*.lya-notes'))

    def enable(self, **changes):
        return backup.enable(self.usb, PHRASE, **(self.options() | changes))

    def test_restores_on_another_computer_with_only_the_passphrase(self):
        a, b = self.note('Exam', 'Synthetic exam note')['id'], self.note('Topic')['id']
        notes.save(self.owner, 'Step', 'Project value', 'long', project_id='atlas', db_path=self.db)
        with store.store_connection(self.db) as db:
            db.execute("INSERT INTO memory_links VALUES (?,?,'supports')", (a, b))
        tasks.add(self.owner, 'Buy synthetic milk', db_path=self.db)
        tasks.complete(self.owner, tasks.add(self.owner, 'Finished thing', db_path=self.db), db_path=self.db)
        result = self.enable()
        self.assertEqual((result['notes'], result['tasks']), (3, 2))
        self.assertEqual(json.loads(self.approvals[0].parameters)['folder'], str(self.usb))
        blob = self.files()[0].read_bytes()
        for secret in (b'Synthetic', b'Fake owner', PHRASE.encode()):
            self.assertNotIn(secret, blob)

        vault._F = Fernet(Fernet.generate_key())  # Another computer has another Windows key.
        other = self.home / 'other/lya.db.enc'
        owner = store.create_person('Fake owner again', 'admin', db_path=other)
        options = self.options(owner, other)
        found = recovery.preview_file(self.files()[0], PHRASE.encode(), **options)
        self.assertEqual((found['available'], found['tasks'], found['empty']), (3, 2, True))
        with self.assertRaises(ValueError):
            recovery.preview_file(self.files()[0], b'wrong synthetic passphrase', **options)
        restored = recovery.restore_file(self.files()[0], PHRASE.encode(), found['digest'], **options)
        self.assertEqual((restored['restored'], restored['tasks']), (3, 2))
        self.assertEqual(self.labels(other, owner), {'Exam', 'Topic'})
        self.assertEqual(notes.graph(owner, db_path=other), [('Exam', 'supports', 'Topic')])
        self.assertEqual(notes.retrieve(owner, project_id='atlas', db_path=other)[0]['value'], 'Project value')
        self.assertEqual([(row['text'], row['done']) for row in tasks.list_tasks(owner, include_done=True, db_path=other)],
                         [('Buy synthetic milk', False), ('Finished thing', True)])
        with self.assertRaises(PermissionError):  # Existing notes are never merged or replaced.
            recovery.restore_file(self.files()[0], PHRASE.encode(), found['digest'], **options)

    def test_runs_daily_without_a_session_and_keeps_three(self):
        self.note('First')
        self.assertIsNone(backup.run_due(self.db, clock=lambda: self.now))
        self.enable()
        foreign = self.usb / 'LYA-backup-ffffff-2020-01-01.lya-notes'
        foreign.write_bytes(b'another computer')
        self.assertIsNone(backup.run_due(self.db, clock=lambda: self.now + 3600))
        self.note('Second')
        for day in range(1, 6):
            self.assertEqual(backup.run_due(self.db, clock=lambda: self.now + day * 86400)['notes'], 2)
        self.assertEqual(len(self.files()), 4)
        self.assertTrue(foreign.exists())
        self.assertEqual(len(backup.decode(self.files()[-2].read_bytes(), PHRASE)['notes']), 2)

    def test_failures_keep_the_good_backup_and_retry(self):
        self.note('Only note')
        self.enable()
        good = self.files()[0].read_bytes()
        later = lambda: self.now + 86400
        moved = self.usb.rename(self.home / 'unplugged')
        with self.assertRaises(FileNotFoundError):
            backup.run_due(self.db, clock=later)
        moved.rename(self.usb)
        store.forget(self.owner, 'Only note', db_path=self.db)
        self.assertIsNone(backup.run_due(self.db, clock=later))  # Nothing left to save.
        self.assertEqual([path.read_bytes() for path in self.files()], [good])
        self.note('New note')
        self.assertEqual(backup.run_due(self.db, clock=later)['notes'], 1)

    def test_setup_needs_approval_a_safe_folder_and_a_long_passphrase(self):
        self.note('First')
        with self.assertRaises(PermissionError):
            self.enable(approve=lambda *args: False)
        for folder, phrase in ((self.db.parent, PHRASE), (self.home / 'missing', PHRASE), (self.usb, 'too short')):
            with self.assertRaises(ValueError):
                backup.enable(folder, phrase, **self.options())
        self.assertEqual(self.files(), [])
        self.assertIsNone(backup.status(self.owner, self.db))
        self.enable()
        self.assertEqual(backup.status(self.owner, self.db)['folder'], str(self.usb))
        backup.disable(**self.options())
        self.assertIsNone(backup.status(self.owner, self.db))
        self.assertIsNone(backup.run_due(self.db, clock=lambda: self.now + 86400))

    def test_changed_backup_files_are_rejected(self):
        self.note('First')
        self.enable()
        blob = self.files()[0].read_bytes()
        for bad in (blob[:-5], blob[:len(backup.MAGIC)], blob.replace(b'"salt":"', b'"salt":"zz'), backup.MAGIC + b'[]\nx'):
            with self.assertRaises(ValueError):
                backup.decode(bad, PHRASE)

    def test_daily_backup_screen(self):
        self.note('First')
        dialog = RecoveryDialog(**self.options())
        self.addCleanup(dialog.deleteLater)
        dialog.show()

        def settle():
            for _ in range(500):
                APP.processEvents()
                if not dialog.busy:
                    return
                time.sleep(.01)
            self.fail('The screen did not finish.')
        dialog.tabs.setCurrentIndex(2)
        self.assertIn('Off', dialog.daily_status.text())
        dialog.daily_folder.setText(str(self.usb))
        dialog.phrase.setText(PHRASE)
        dialog.confirm_phrase.setText(PHRASE + 'x')
        dialog.phrase_kept.setChecked(True)
        self.assertFalse(dialog.daily_on.isEnabled())
        dialog.confirm_phrase.setText(PHRASE)
        self.assertTrue(dialog.daily_on.isEnabled())
        if os.environ.get('LYA_SHOT'):
            dialog.grab().save(os.environ['LYA_SHOT'])
        dialog.enable_daily()
        settle()
        self.assertIn('Daily backup is on', dialog.status.text())
        self.assertIn(str(self.usb), dialog.daily_status.text())
        self.assertEqual(dialog.phrase.text(), '')
        dialog.disable_daily()
        settle()
        self.assertIn('Off', dialog.daily_status.text())
        dialog.reject()


if __name__ == '__main__':
    unittest.main()
