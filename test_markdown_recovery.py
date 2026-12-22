"""Disposable Windows profile, generated Markdown, independent in-memory witnesses."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from brain import notes, obsidian
from security import vault
from security.approval import ApprovalGate
from security.policy import Session
from storage import markdown_archive, markdown_recovery, recovery, store


@unittest.skipUnless(os.name == "nt", "Windows no-replace directory publication")
class LocalRecoveryTests(unittest.TestCase):
    def setUp(self):
        # Windows may supply a short-name alias for the system temp folder.
        parent = Path(tempfile.gettempdir()).resolve(strict=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="lya-drill-", dir=parent)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.profile = self.root / "profile.enc"
        self.source = self.root / "source"
        self.target = self.root / "recovered"
        self.archive = self.root / "selected.lya-vault"
        self.now = 2_000_000_000.
        self.enterContext(patch.object(vault, "_F", Fernet(Fernet.generate_key())))
        self.fresh_profile()
        self.challenges = []
        def verify(challenge):
            self.challenges.append(challenge)
            return challenge
        self.gate = ApprovalGate(verify, wall_clock=lambda: self.now)
        self.drill = markdown_recovery.Drill(self.tmp, lambda: self.current, self.gate,
                                             clock=lambda: self.now, synthetic_only=True)
        self.key = Fernet.generate_key()
        self.names = ("Projects/harbor.md", "Decisions/திட்டம்.md")
        self.raw = "# Harbor garden\r\nGreen planters.\r\nNext step: தண்ணீர் ஊற்று.\r\n".encode("utf-8-sig")
        for name, data in zip((*self.names, "Projects/ignore.md"), (self.raw, b"Decision", b"Omitted")):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def fresh_profile(self):
        self.owner = store.create_person("Synthetic owner", "admin", db_path=self.profile)
        self.current = Session("admin", "Example", "synthetic", self.owner, self.now + 600)

    def options(self):
        return dict(db_path=self.profile, approve=self.gate, clock=lambda: self.now,
                    get_session=lambda: self.current)

    def export(self):
        return self.drill.export(self.names, self.key)

    def test_both_archives_survive_loss_and_key_change(self):
        note = notes.save(self.owner, "Synthetic project", "Generated desktop note", "permanent",
                          project_id="harbor", db_path=self.profile, now=self.now)
        desktop = self.root / "desktop.lya-notes"
        other_key = recovery.new_recovery_key()
        recovery.export_file([note["id"]], other_key, desktop, **self.options())
        expected = sha256(desktop.read_bytes()).hexdigest()
        digest = self.export()
        self.assertNotIn(b"Generated desktop note", desktop.read_bytes())
        for value in (b"Green planters", b"harbor", self.key, other_key):
            self.assertNotIn(value, self.archive.read_bytes())
        self.assertEqual(json.loads(self.challenges[-1].parameters)["names"], sorted(self.names))
        for path in self.source.rglob("*.md"):
            path.unlink()
        self.profile.unlink()
        vault._F = Fernet(Fernet.generate_key())
        self.fresh_profile()
        preview = recovery.preview_file(desktop, other_key, **self.options())
        self.assertTrue(preview["empty"])
        self.assertEqual(preview["digest"], expected)
        recovery.restore_file(desktop, other_key, expected, **self.options())
        restored = notes.retrieve(self.owner, project_id="harbor", db_path=self.profile, now=self.now)
        self.assertEqual([r["value"] for r in restored], ["Generated desktop note"])
        self.assertEqual(self.drill.restore(digest, lambda: self.key), 2)
        self.assertEqual((self.target / self.names[0]).read_bytes(), self.raw)
        self.assertEqual((self.target / self.names[1]).read_bytes(), b"Decision")
        self.assertFalse((self.target / "Projects/ignore.md").exists())
        with patch.dict(os.environ, LYA_OBSIDIAN_VAULT=str(self.target)):
            matches = obsidian.recall("harbor", lambda: None)
            self.assertEqual(matches[0].next_step, "தண்ணீர் ஊற்று.")
        self.assertEqual(json.loads(self.challenges[-1].parameters)["archive_sha256"], digest)

    def test_old_snapshot_refused_after_correction_and_removal(self):
        previous = self.export()
        old = self.archive.read_bytes()
        self.archive.rename(self.root / "old.lya-vault")
        (self.source / self.names[1]).unlink()
        (self.source / self.names[0]).write_bytes(b"# Harbor\nNext step: Repot.")
        latest = self.drill.export(self.names[:1], self.key)
        self.assertNotEqual(previous, latest)
        saved = self.archive.read_bytes()
        self.archive.write_bytes(old)
        unlock = Mock(return_value=self.key)
        with self.assertRaises(ValueError):
            self.drill.restore(latest, unlock)
        unlock.assert_not_called()
        self.archive.write_bytes(saved)
        self.assertEqual(self.drill.restore(latest, unlock), 1)
        self.assertFalse((self.target / self.names[1]).exists())
        with patch.dict(os.environ, LYA_OBSIDIAN_VAULT=str(self.target)):
            self.assertEqual(obsidian.recall("harbor", lambda: None)[0].next_step, "Repot.")

    def test_unapproved_export_never_opens_selected_files(self):
        with patch.object(markdown_recovery, "_snapshot") as read:
            for changes in ({"synthetic_only": 1}, {"get_session": Session},
                            {"approve": ApprovalGate()}, {"cancelled": lambda: True}):
                with self.assertRaises(PermissionError):
                    replace(self.drill, **changes).export(self.names, self.key)
        read.assert_not_called()
        self.assertFalse(self.archive.exists())

    def test_untrusted_paths_and_oversized_file(self):
        with self.assertRaises(ValueError):
            self.drill.export(("Projects/../profile.enc",), self.key)
        (self.source / self.names[0]).write_bytes(b"x" * 65537)
        with self.assertRaises(ValueError):
            self.export()
        self.assertFalse(self.archive.exists())

    def test_linked_file_is_excluded(self):
        (self.source / "alias").hardlink_to(self.source / self.names[0])
        with self.assertRaises(ValueError):
            self.export()
        self.assertFalse(self.archive.exists())

    def test_missing_witness_or_permission_never_requests_unlock(self):
        digest = self.export()
        unlock = Mock()
        for wrong in ("", None, "A" * 64, "0" * 64):
            with self.assertRaises(ValueError):
                self.drill.restore(wrong, unlock)
        for changes in ({"approve": ApprovalGate()}, {"get_session": Session},
                        {"cancelled": lambda: True}, {"synthetic_only": False}):
            with self.assertRaises(PermissionError):
                replace(self.drill, **changes).restore(digest, unlock)
        unlock.assert_not_called()

    def test_bad_or_unavailable_key(self):
        digest = self.export()
        with self.assertRaises(ValueError):
            self.drill.restore(digest, Fernet.generate_key)
        with self.assertRaisesRegex(PermissionError, "^Key unavailable.$"):
            self.drill.restore(digest, Mock(side_effect=RuntimeError("sensitive fixture")))
        self.assertFalse(self.target.exists())

    def test_revocation_during_unlock(self):
        digest = self.export()
        def revoke():
            with store.store_connection(self.profile) as db:
                db.execute("UPDATE people SET active=0")
            return self.key
        with patch.object(markdown_archive, "unseal") as decrypt, self.assertRaises(PermissionError):
            self.drill.restore(digest, revoke)
        decrypt.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_session_switched_during_approval(self):
        def switch(challenge):
            self.current = replace(self.current, id="new-session")
            return challenge
        gate = ApprovalGate(switch, wall_clock=lambda: self.now)
        with patch.object(markdown_recovery, "_snapshot") as read, self.assertRaises(PermissionError):
            replace(self.drill, approve=gate).export(self.names, self.key)
        read.assert_not_called()

    def test_directory_cannot_replace_selected_file(self):
        selected = self.source / self.names[0]
        selected.unlink()
        selected.mkdir()
        with self.assertRaises(ValueError):
            self.export()
        self.assertFalse(self.archive.exists())

    def test_archive_changed_during_unlock(self):
        digest = self.export()
        def change():
            self.archive.write_bytes(b"changed")
            return self.key
        before = set(self.root.iterdir())
        with self.assertRaises(ValueError):
            self.drill.restore(digest, change)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_expired_session_prevents_publication(self):
        def expire(fd):
            self.current = replace(self.current, verified_until=0)
        with patch.object(os, "fsync", expire), self.assertRaises(PermissionError):
            self.export()
        self.assertFalse(self.archive.exists())

    def test_restore_disk_failure_or_late_cancellation_cleans_staging(self):
        digest = self.export()
        before = set(self.root.iterdir())
        with patch.object(os, "fsync", side_effect=[None, OSError("full")]), self.assertRaises(OSError):
            self.drill.restore(digest, lambda: self.key)
        self.assertEqual(set(self.root.iterdir()), before)
        with patch.object(os, "fsync") as flush, self.assertRaises(PermissionError):
            replace(self.drill, cancelled=lambda: flush.called).restore(digest, lambda: self.key)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_existing_archive_and_racing_destination_survive(self):
        digest = self.export()
        with self.assertRaises(PermissionError):
            self.export()
        self.assertEqual(sha256(self.archive.read_bytes()).hexdigest(), digest)
        rename = os.rename
        def race(source, target):
            Path(target).mkdir()
            rename(source, target)
        with patch.object(os, "rename", race), self.assertRaises(FileExistsError):
            self.drill.restore(digest, lambda: self.key)
        self.assertEqual(list(self.target.iterdir()), [])
        unlock = Mock()
        with self.assertRaises(PermissionError):
            self.drill.restore(digest, unlock)
        unlock.assert_not_called()
