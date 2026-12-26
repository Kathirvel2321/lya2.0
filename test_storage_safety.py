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
from brain import notes, routines, tasks
from desktop.recovery import RecoveryDialog
from security import vault
from security.approval import ApprovalGate
from security.policy import Session
from skills import reminders, when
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

    def fill(self):
        """Reminders of every kind that can be said, and two routines, one with an older version."""
        for number, words in enumerate(('today at 23:59', 'every day at 8 am', 'every weekend at 9 am', 'every monday and friday at 7 pm', 'every month on the 31st at 6 pm',
                                        'every year on 14 march at 10 am', 'every tuesday at 5 pm', 'every weekday at 6:30 am')):
            moment = when.settle(when.read(words, bare=True), self.now)
            reminders.save(self.owner, f'Synthetic reminder {number}', moment, private=number == 1, db_path=self.db, now=self.now)
        reminders.save(self.owner, 'x' * reminders.MAX_TEXT, when.When(self.now - 5 * 86400), db_path=self.db, now=self.now - 6 * 86400)  # Missed.
        chrome, mute = ['open chrome', ['open', 'chrome']], ['mute the volume', ['volume', 'mute']]
        number = routines.replace(self.owner, None, {'names': ['synthetic mode'], 'steps': [chrome], 'older': [], 'taught': self.now}, db_path=self.db, now=self.now)
        row = routines.rows(self.owner, db_path=self.db)[0]
        routines.replace(self.owner, row, {**row, 'names': ['synthetic mode', 'start synthesis'], 'steps': [chrome, mute], 'older': [[chrome]]}, db_path=self.db, now=self.now)
        routines.replace(self.owner, None, {'names': ['I am going to the lab'], 'steps': [mute], 'older': [], 'taught': self.now}, db_path=self.db, now=self.now)
        routines.replace(self.owner, None, {'jobs': ['open chrome']}, kind='offer', db_path=self.db, now=self.now)
        self.assertEqual(number, row['id'])
        self.saved_before = self.saved()

    def saved(self, owner=None, db=None):
        """The reminders and routines as LYA herself reads them, without the numbers that differ between computers."""
        place = dict(db_path=db or self.db)
        return tuple([{name: value for name, value in row.items() if name not in ('id', 'person_id')} for row in found]
                     for found in (reminders.rows(owner or self.owner, **place), routines.rows(owner or self.owner, **place)))

    def another_computer(self):
        vault._F = Fernet(Fernet.generate_key())
        db = self.home / f'other{len(self.approvals)}/lya.db.enc'
        owner = store.create_person('Fake owner again', 'admin', db_path=db)
        return db, owner, self.options(owner, db)

    def test_reminders_and_routines_come_back_too(self):
        self.note('Exam')
        self.fill()
        before = self.saved()
        self.assertEqual((len(before[0]), len(before[1])), (9, 2))
        result = self.enable()
        self.assertEqual(backup.counted(result), '1 note, 9 reminders and 2 routines')
        self.assertIn('reminders and routines', json.loads(self.approvals[0].parameters)['contents'])
        blob = self.files()[0].read_bytes()
        for word in (b'Synthetic reminder', b'synthetic mode', b'open chrome', b'going to the lab'):
            self.assertNotIn(word, blob)
        db, owner, options = self.another_computer()
        routines.replace(owner, None, {'jobs': ['open spotify']}, kind='offer', db_path=db, now=self.now)  # Only a question she asked: not in the way.
        found = recovery.preview_file(self.files()[0], PHRASE.encode(), **options)
        self.assertEqual((found['available'], found['reminders'], found['routines'], found['blocked']), (1, 9, 2, []))
        restored = recovery.restore_file(self.files()[0], PHRASE.encode(), found['digest'], **options)
        self.assertEqual((restored['restored'], restored['reminders'], restored['routines']), (1, 9, 2))
        self.assertEqual(self.saved(owner, db), before)
        self.assertEqual([row['jobs'] for row in routines.rows(owner, kind='offer', db_path=db)], [['open spotify']])  # The old one stays out.
        self.assertEqual([row['text'] for row in reminders.board(self.now, db_path=db)[0]], ['x' * reminders.MAX_TEXT])  # The missed one is told.
        for word in (b'Synthetic reminder', b'synthetic mode', b'open chrome'):
            self.assertNotIn(word, vault.decrypt(db.read_bytes()))  # Encrypted one by one as well.

    def test_a_backup_of_only_reminders_or_only_routines(self):
        reminders.save(self.owner, 'Synthetic', when.When(self.now + 60), db_path=self.db, now=self.now)
        self.assertEqual(backup.counted(self.enable()), '0 notes and 1 reminder')
        db, owner, options = self.another_computer()
        found = recovery.preview_file(self.files()[0], PHRASE.encode(), **options)
        self.assertEqual((found['available'], found['empty']), (0, True))
        self.assertEqual(recovery.restore_file(self.files()[0], PHRASE.encode(), found['digest'], **options)['reminders'], 1)

    def test_the_daily_run_follows_what_changed(self):
        self.note('Exam')
        self.enable()
        self.fill()
        self.assertEqual(backup.run_due(self.db, clock=lambda: self.now + 86400), {'notes': 1, 'tasks': 0, 'reminders': 9, 'routines': 2})
        for row in routines.rows(self.owner, db_path=self.db):
            routines.replace(self.owner, row, None, db_path=self.db, now=self.now)
        reminders.remove([row['id'] for row in reminders.rows(self.owner, db_path=self.db)], db_path=self.db)
        self.assertEqual(backup.run_due(self.db, clock=lambda: self.now + 2 * 86400), {'notes': 1, 'tasks': 0, 'reminders': 0, 'routines': 0})

    def test_the_old_format_still_opens_and_is_kept_when_it_is_enough(self):
        self.note('Exam')
        tasks.add(self.owner, 'Synthetic task', db_path=self.db)
        self.enable()
        header, body = self.files()[0].read_bytes()[len(backup.MAGIC):].split(b'\n', 1)
        key = backup._wrapping(PHRASE, bytes.fromhex(json.loads(header)['salt'])).decrypt(json.loads(header)['key'].encode())
        data = json.loads(Fernet(key).decrypt(body))
        self.assertEqual((data['format'], set(data)), ('lya-backup/v1', {'format', 'created_at', 'notes', 'tasks'}))
        db, owner, options = self.another_computer()
        reminders.save(owner, 'Set on the new laptop', when.When(self.now + 60), db_path=db, now=self.now)  # Not in the way: the file has none.
        found = recovery.preview_file(self.files()[0], PHRASE.encode(), **options)
        self.assertEqual((found['empty'], found['tasks'], 'reminders' in found), (True, 1, False))
        recovery.restore_file(self.files()[0], PHRASE.encode(), found['digest'], **options)
        self.assertEqual([row['text'] for row in reminders.rows(owner, db_path=db)], ['Set on the new laptop'])

    def test_the_restore_screen_says_what_comes_back_and_what_is_in_the_way(self):
        self.fill()  # No notes at all.
        self.enable()
        for ready in (True, False):
            with self.subTest(ready=ready):
                db, owner, options = self.another_computer()
                if not ready:
                    reminders.save(owner, 'Newer', when.When(self.now + 60), db_path=db, now=self.now)
                dialog = RecoveryDialog(**{name: value for name, value in options.items() if name != 'cancelled'})
                self.addCleanup(dialog.deleteLater)
                dialog.show()
                dialog.tabs.setCurrentIndex(1)

                def settle():
                    for _ in range(500):
                        APP.processEvents()
                        if not dialog.busy:
                            return
                        time.sleep(.01)
                    self.fail('The screen did not finish.')
                dialog.archive.setText(str(self.files()[0]))
                dialog.restore_key.setText(PHRASE)
                dialog.inspect_archive()
                settle()
                self.assertIn('0 unexpired notes; 9 reminders and 2 routines; 0 expired', dialog.preview_text.text())
                dialog.restore_consent.setChecked(True)
                self.assertEqual(dialog.restore.isEnabled(), ready)
                if ready:
                    with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
                        dialog.restore_backup()
                    settle()
                    self.assertIn('Restored 0 notes, 9 reminders and 2 routines', dialog.status.text())
                    self.assertEqual(self.saved(owner, db), self.saved_before)
                else:
                    self.assertIn('this owner profile already has reminders.', dialog.preview_text.text())
                dialog.reject()

    def test_what_is_there_is_never_merged_or_replaced(self):
        self.note('Exam')
        self.fill()
        self.enable()
        for name in ('reminders', 'routines'):
            with self.subTest(name=name):
                db, owner, options = self.another_computer()
                if name == 'reminders':
                    reminders.save(owner, 'Newer', when.When(self.now + 60), db_path=db, now=self.now)
                else:
                    routines.replace(owner, None, {'names': ['newer'], 'steps': [['open chrome', ['open', 'chrome']]], 'older': [], 'taught': self.now}, db_path=db, now=self.now)
                before = self.saved(owner, db)
                found = recovery.preview_file(self.files()[0], PHRASE.encode(), **options)
                self.assertEqual((found['empty'], found['blocked']), (False, [name]))
                with self.assertRaisesRegex(PermissionError, name):
                    recovery.restore_file(self.files()[0], PHRASE.encode(), found['digest'], **options)
                self.assertEqual((self.saved(owner, db), self.labels(db, owner)), (before, set()))

    def test_a_failure_in_the_middle_restores_nothing(self):
        self.note('Exam')
        self.fill()
        self.enable()
        db, owner, options = self.another_computer()
        found = recovery.preview_file(self.files()[0], PHRASE.encode(), **options)
        with patch.object(routines, 'unpack', side_effect=OSError('disk')), self.assertRaises(OSError):
            recovery.restore_file(self.files()[0], PHRASE.encode(), found['digest'], **options)
        self.assertEqual((self.saved(owner, db), self.labels(db, owner)), (([], []), set()))

    def test_only_the_owners_own_things_are_in_the_file(self):
        self.note('Exam')
        other = store.create_person('Second fake owner', 'admin', db_path=self.db)
        reminders.save(other, 'Not yours', when.When(self.now + 60), db_path=self.db, now=self.now)
        routines.replace(other, None, {'names': ['not yours'], 'steps': [['open chrome', ['open', 'chrome']]], 'older': [], 'taught': self.now}, db_path=self.db, now=self.now)
        self.assertEqual(backup.counted(self.enable()), '1 note')

    def test_a_file_with_wrong_contents_does_not_open(self):
        self.note('Exam')
        self.fill()
        self.enable()
        with store.store_connection(self.db, read_only=True) as db:
            settings = backup._settings(db, self.owner)
            good, _ = backup._build(db, self.owner, settings['key'], settings['header'], self.now)
        data = json.loads(Fernet(settings['key']).decrypt(good.split(b'\n', 2)[2]))

        def opened(**changes):
            body = {name: value for name, value in {**data, **changes}.items() if value != 'gone'}
            return backup.decode(good[:-len(good.split(b'\n', 2)[2])] + Fernet(settings['key']).encrypt(json.dumps(body).encode()), PHRASE)
        self.assertEqual((len(opened()['reminders']), len(opened()['routines'])), (9, 2))
        for changes in (dict(reminders=[{**data['reminders'][0], 'repeat': 'hourly'}]), dict(routines=[{**data['routines'][0], 'steps': []}]), dict(reminders='gone'),
                        dict(routines='gone'), dict(extra=1), dict(format='lya-backup/v1'), dict(format='lya-backup/v3'), dict(format=None), dict(format=[])):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, 'passphrase is wrong or the backup is damaged'):
                opened(**changes)

    def test_wrong_contents_are_refused(self):
        self.fill()
        with store.store_connection(self.db, read_only=True) as db:
            rows = {'reminders': reminders.pack(db, self.owner), 'routines': routines.pack(db, self.owner)}
        for kind, module in (('reminders', reminders), ('routines', routines)):
            module.check_packed(rows[kind])
        step = ['open chrome', ['open', 'chrome']]
        wrong = [(reminders, {**rows['reminders'][0], name: value}) for name, value in (
            ('text', ''), ('text', 5), ('text', 'x' * 5000), ('due', 'soon'), ('due', float('nan')), ('due', float('inf')), ('due', True), ('due', -1), ('repeat', 'hourly'),
            ('repeat', None), ('repeat', 'days:9@08:00'), ('repeat', 'daily@25:00'), ('repeat', 'daily@08:00 x'), ('private', 1), ('extra', 1), ('created_at', None))]
        wrong += [(routines, {**rows['routines'][0], name: value}) for name, value in (
            ('names', []), ('names', 'mode'), ('names', ['']), ('names', ['the']), ('names', ['x' * 61]), ('names', [str(n) for n in range(routines.NAMES + 1)]),
            ('steps', []), ('steps', [step] * (routines.JOBS + 1)), ('steps', ['open chrome']), ('steps', [['open chrome', 'open']]),
            ('steps', [['', ['open', 'chrome']]]), ('steps', [['open chrome', ['open', 5]]]), ('older', [[step]] * (routines.OLDER + 1)), ('older', [[]]), ('older', None),
            ('taught', 'today'), ('taught', float('nan')), ('extra', 1))]
        for module, row in wrong:
            with self.subTest(row=row), self.assertRaises(ValueError):
                module.check_packed([row])
        for module, value in ((reminders, None), (reminders, {}), (routines, 'x'), (routines, [None]), (routines, [rows['routines'][0]] * 2)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                module.check_packed(value)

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
        self.fill()
        dialog.daily_folder.setText(str(self.usb))
        dialog.phrase.setText(PHRASE)
        dialog.confirm_phrase.setText(PHRASE)
        dialog.phrase_kept.setChecked(True)
        dialog.enable_daily()
        settle()
        self.assertIn('The first file has 1 note, 9 reminders and 2 routines.', dialog.status.text())
        dialog.reject()


if __name__ == '__main__':
    unittest.main()
