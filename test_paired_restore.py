"""Windows-only offline recovery with temporary archives, keys and synthetic owners."""
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet

from brain import notes, obsidian
from security import vault
from security.approval import ApprovalGate
from security.policy import Session
from storage import latest_pair as latest, markdown_recovery as md, paired_restore, recovery, store


@unittest.skipUnless(os.name == "nt", "Windows no-clobber rename")
class RecoverySetTests(unittest.TestCase):
    def setUp(self):
        parent = Path(tempfile.gettempdir()).resolve(strict=True)
        self.temp = tempfile.TemporaryDirectory(prefix="lya-drill-", dir=parent)
        self.root = Path(self.enterContext(self.temp))
        self.retained = Path(self.enterContext(tempfile.TemporaryDirectory(dir=parent))) / "latest.sqlite"
        self.db = self.connect()
        latest.install(self.db)
        self.lineage = "e" * 32
        self.now = 2_000_000_000.
        self.enterContext(patch.object(vault, "_F", Fernet(Fernet.generate_key())))
        self.keys = {role: Fernet.generate_key() for role in ("desktop", "markdown")}
        self.profile = self.root / "profile.enc"
        self.initialize(self.profile)
        self.initial = self.current.person_id
        self.gate = ApprovalGate(lambda challenge: challenge, wall_clock=lambda: self.now)
        self.drill = md.Drill(self.temp, lambda: self.current, self.gate,
                              clock=lambda: self.now, synthetic_only=True)
        self.archive = self.root / "desktop.lya-notes"
        self.markdown = self.root / "selected.lya-vault"
        self.source = self.root / "source" / "Projects" / "harbor.md"
        self.source.parent.mkdir(parents=True)
        self.output = self.root / "restored-pair"
        self.unlock = Mock(side_effect=lambda role, stamp: self.keys[role])

    def connect(self):
        db = sqlite3.connect(self.retained, isolation_level=None, timeout=0.1)
        self.addCleanup(db.close)
        return db

    def initialize(self, path):
        owner = store.create_person("Generated test owner", "admin", db_path=path)
        self.current = Session("admin", "Example", "generated", owner, self.now + 600)

    def export(self, value, previous=None):
        for path in (self.archive, self.markdown):
            path.unlink(missing_ok=True)
        note = notes.save(self.initial, "Planters", value, "permanent", project_id="harbor",
                          correct=previous is not None, db_path=self.profile, now=self.now)
        recovery.export_file([note["id"]], self.keys["desktop"], self.archive,
                             db_path=self.profile, get_session=lambda: self.current, approve=self.gate,
                             clock=lambda: self.now)
        self.source.write_text("# Harbor\nNext step: " + value, encoding="utf-8")
        markdown = self.drill.export(("Projects/harbor.md",), self.keys["markdown"])
        stamp = latest.Stamp(self.lineage, previous.generation + 1 if previous else 1,
                             sha256(self.archive.read_bytes()).hexdigest(), markdown)
        return paired_restore.record_pair(self.drill, self.db, previous, stamp)

    def lose_source(self):
        self.source.unlink()
        self.profile.unlink()
        vault._F = Fernet(Fernet.generate_key())
        self.db.close()
        self.db = self.connect()

    def restore(self, drill=None):
        return paired_restore.restore_pair(drill or self.drill, self.db, self.lineage,
                                           initialize=self.initialize, unlock=self.unlock)

    def test_reopen_separate_witness_restore_both_corrected_values_under_new_owner(self):
        old = self.export("Blue")
        self.export("Green", old)
        self.lose_source()
        self.assertEqual(self.restore(), {"restored": 1, "expired_skipped": 0, "markdown": 1, "generation": 2})
        self.assertNotEqual(self.current.person_id, self.initial)
        profile = self.output / "profile.enc"
        rows = notes.retrieve(self.current.person_id, project_id="harbor", db_path=profile, now=self.now)
        self.assertEqual([row["value"] for row in rows], ["Green"])
        self.assertIsNone(store.get_person(self.initial, profile))
        with patch.dict(os.environ, LYA_OBSIDIAN_VAULT=str(self.output / "vault")):
            self.assertEqual(obsidian.recall("harbor", lambda: None)[0].next_step, "Green")
        with self.assertRaises(PermissionError):
            self.restore()

    def test_old_or_mixed_archives_stop_before_unlock(self):
        old = self.export("Blue")
        earlier = (self.archive.read_bytes(), self.markdown.read_bytes())
        self.export("Green", old)
        recent = (self.archive.read_bytes(), self.markdown.read_bytes())
        self.lose_source()
        for left, right in [(earlier, recent), (recent, earlier), (earlier, earlier)]:
            self.archive.write_bytes(left[0])
            self.markdown.write_bytes(right[1])
            with self.assertRaises(ValueError):
                self.restore()
            self.assertFalse(self.output.exists())
        self.unlock.assert_not_called()

    def test_explicit_empty_selection_does_not_fall_back_to_an_old_backup(self):
        old = self.export("Blue")
        saved = self.markdown.read_bytes()
        empty = latest.Stamp(self.lineage, 2, None, None)
        with self.assertRaises(ValueError):
            paired_restore.record_pair(self.drill, self.db, old, empty)
        self.archive.unlink()
        self.markdown.unlink()
        paired_restore.record_pair(self.drill, self.db, old, empty)
        self.lose_source()
        self.markdown.write_bytes(saved)
        with self.assertRaises(ValueError):
            self.restore()
        self.markdown.unlink()
        self.assertEqual(self.restore(), {"restored": 0, "expired_skipped": 0, "markdown": 0, "generation": 2})
        self.unlock.assert_not_called()
        self.assertEqual(list((self.output / "vault").iterdir()), [])

    def test_witness_advances_during_staging(self):
        old = self.export("Blue")
        self.lose_source()
        other = self.connect()
        write = md._write
        def advance(*args):
            write(*args)
            latest.publish(other, old, latest.Stamp(self.lineage, 2, None, None))
        with patch.object(md, "_write", advance), self.assertRaises(ValueError):
            self.restore()
        self.assertFalse(self.output.exists())
        self.assertFalse(self.db.in_transaction)

    def test_no_output_on_wrong_keys_denial_or_cancellation(self):
        self.export("Blue")
        self.lose_source()
        for changes in ({"synthetic_only": False}, {"approve": ApprovalGate()}, {"cancelled": lambda: True}):
            with self.assertRaises(PermissionError):
                self.restore(replace(self.drill, **changes))
        self.unlock.assert_not_called()
        self.unlock.side_effect = lambda *_: Fernet.generate_key()
        with self.assertRaises(ValueError):
            self.restore()
        self.assertFalse(self.output.exists())

    def test_write_failure_after_desktop_import_publishes_neither_half(self):
        self.export("Blue")
        self.lose_source()
        before = set(self.root.iterdir())
        with patch.object(md, "_write", side_effect=OSError("full")), self.assertRaises(OSError):
            self.restore()
        self.assertEqual(set(self.root.iterdir()), before)

    def test_missing_latest_record_stops_before_unlock(self):
        with self.assertRaises(ValueError):
            self.restore()
        self.unlock.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_cancel_while_waiting_for_final_witness_lock(self):
        self.export("Blue")
        self.lose_source()
        cancelled = False

        def on_sql(sql):
            nonlocal cancelled
            if sql == "BEGIN IMMEDIATE":
                cancelled = True

        self.db.set_trace_callback(on_sql)
        with self.assertRaises(PermissionError):
            self.restore(replace(self.drill, cancelled=lambda: cancelled))
        self.assertFalse(self.db.in_transaction)
        self.assertFalse(self.output.exists())

    def test_expiry_during_final_checkpoint_lock(self):
        self.export("Blue")
        self.lose_source()

        def expire(sql):
            if sql == "BEGIN IMMEDIATE":
                self.now += 1000

        self.db.set_trace_callback(expire)
        with self.assertRaises(PermissionError):
            self.restore()
        self.assertFalse(self.output.exists())
        self.assertFalse(self.db.in_transaction)

    def test_cancelled_checkpoint_cannot_replace_last_confirmed_pair(self):
        first = self.export("Blue")
        cancelled = False

        def cancel(sql):
            nonlocal cancelled
            if sql == "BEGIN IMMEDIATE":
                cancelled = True

        self.db.set_trace_callback(cancel)
        self.drill = replace(self.drill, cancelled=lambda: cancelled)
        with self.assertRaises(PermissionError):
            self.export("Green", first)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(latest.current(self.db, self.lineage), first)

    def test_desktop_only_selection_requests_one_key_and_restores_an_empty_vault(self):
        old = self.export("Blue")
        self.markdown.unlink()
        desktop_only = latest.Stamp(self.lineage, 2, old.desktop, None)
        paired_restore.record_pair(self.drill, self.db, old, desktop_only)
        self.lose_source()
        self.assertEqual(self.restore()["markdown"], 0)
        self.unlock.assert_called_once_with("desktop", desktop_only)
        self.assertEqual(list((self.output / "vault").iterdir()), [])

    def test_markdown_only_selection_never_reopens_an_older_desktop_archive(self):
        old = self.export("Blue")
        self.archive.unlink()
        markdown_only = latest.Stamp(self.lineage, 2, None, old.markdown)
        paired_restore.record_pair(self.drill, self.db, old, markdown_only)
        self.lose_source()
        self.assertEqual(self.restore()["restored"], 0)
        self.unlock.assert_called_once_with("markdown", markdown_only)
        self.assertTrue((self.output / "vault/Projects/harbor.md").is_file())

    def test_failure_to_lock_or_destination_race_never_replaces_existing_data(self):
        self.export("Blue")
        self.lose_source()
        second = self.connect()
        second.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(sqlite3.OperationalError):
                self.restore()
        finally:
            second.execute("ROLLBACK")
        self.assertFalse(self.output.exists())
        rename = os.rename

        def race(before, after):
            self.output.mkdir()
            (self.output / "sentinel").write_bytes(b"untouched")
            rename(before, after)

        with patch.object(os, "rename", race), self.assertRaises(FileExistsError):
            self.restore()
        self.assertEqual((self.output / "sentinel").read_bytes(), b"untouched")
        self.assertFalse(self.db.in_transaction)

    def test_same_generated_key_for_both_sources_refused(self):
        self.keys["markdown"] = self.keys["desktop"]
        self.export("Blue")
        self.lose_source()
        with self.assertRaisesRegex(ValueError, "separate keys"):
            self.restore()
        self.assertFalse(self.output.exists())
