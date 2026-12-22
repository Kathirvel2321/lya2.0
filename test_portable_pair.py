"""Windows synthetic recovery tests. No real profiles, credentials or providers."""
import base64
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from brain import notes
from security.approval import ApprovalGate
from storage import latest_pair, markdown_recovery as md, paired_restore, portable_pair
import test_paired_restore as fixtures

WORKER = Path(__file__).resolve().parent / "review/2026-12-16-offline-pair/fresh.py"


@unittest.skipUnless(os.name == "nt", "Windows synthetic recovery")
class PortableRecoveryTests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.RecoverySetTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.first = f.export("Blue")
        self.old, self.old_digest = self.snapshot()
        self.second = f.export("Green", self.first)
        self.bundle, self.digest = self.snapshot()
        self.record = f.root / "pair.record"

    def snapshot(self):
        f = self.f
        record, digest = portable_pair.capture(f.drill, f.db, f.lineage)
        bundle = {"pair.record": record}
        for path in (f.archive, f.markdown):
            if path.exists():
                bundle[path.name] = path.read_bytes()
        return bundle, digest

    def lose_origin(self):
        f = self.f
        f.lose_source()
        f.db.close()
        f.retained.unlink()
        f.archive.unlink(missing_ok=True)
        f.markdown.unlink(missing_ok=True)
        self.assertFalse(any(path.exists() for path in (f.source, f.profile, f.retained, f.archive, f.markdown)))

    def fresh(self, bundle, digest, expected, allowed=()):
        # No keys on disk, in argv, or in the initial message. The controller
        # answers one request at a time from an immutable test snapshot.
        f = self.f
        request = {"lineage": f.lineage, "current": digest,
                   "bundle": {name: base64.b64encode(blob).decode("ascii") for name, blob in bundle.items()}}
        with tempfile.TemporaryDirectory() as home:
            env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
            env.update(TMP=home, TEMP=home, LOCALAPPDATA=home, USERPROFILE=home, LYA_DATA_DIR=home)
            with subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(WORKER)],
                                  cwd=home, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  creationflags=subprocess.CREATE_NO_WINDOW) as child:
                deadline = threading.Timer(45, child.kill)
                deadline.start()
                try:
                    child.stdin.write(json.dumps(request).encode("ascii") + b"\n")
                    child.stdin.flush()
                    for role in allowed:
                        self.assertEqual(child.stdout.readline(100).strip(), role.encode("ascii"))
                        child.stdin.write(f.keys[role] + b"\n")
                        child.stdin.flush()
                    self.assertEqual(child.stdout.readline(100).strip(), expected.encode("ascii"))
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=10), 0)
                    self.assertEqual(child.stdout.read(100), b"")
                finally:
                    deadline.cancel()
                    if child.poll() is None:
                        child.kill()
                    child.wait()

    def test_fresh_process_restores_latest_after_origin_loss(self):
        self.lose_origin()
        self.f.doCleanups()
        self.assertFalse(self.f.root.exists())
        self.assertFalse(self.f.retained.parent.exists())
        self.fresh(self.bundle, self.digest, "corrected", ("desktop", "markdown"))

    def test_fresh_process_refuses_whole_rollback_and_mixed_pair_before_keys(self):
        self.lose_origin()
        self.fresh(self.old, self.digest, "refused")
        mixed = self.bundle | {"desktop.lya-notes": self.old["desktop.lya-notes"]}
        self.fresh(mixed, self.digest, "refused")

    def test_fresh_process_empty_selection_blocks_resurrection(self):
        f = self.f
        f.archive.unlink()
        f.markdown.unlink()
        paired_restore.record_pair(f.drill, f.db, self.second, latest_pair.Stamp(f.lineage, 3, None, None))
        empty, digest = self.snapshot()
        self.lose_origin()
        self.fresh(self.bundle, digest, "refused")
        self.fresh(empty, digest, "empty")

    def recover(self, latest, drill=None):
        f = self.f
        return portable_pair.recover(drill or f.drill, f.lineage, latest=latest,
                                     initialize=f.initialize, unlock=f.unlock)

    def test_capture_checks_approval_and_both_files(self):
        f = self.f
        with self.assertRaises(PermissionError):
            portable_pair.capture(replace(f.drill, approve=ApprovalGate()), f.db, f.lineage)
        f.markdown.write_bytes(self.old["selected.lya-vault"])
        with self.assertRaises(ValueError):
            self.snapshot()
        self.assertFalse(f.db.in_transaction)

    def test_capture_rechecks_generation_after_approval(self):
        f = self.f
        def approve(challenge):
            latest_pair.publish(f.db, self.second, latest_pair.Stamp(f.lineage, 3, None, None))
            return challenge

        gate = ApprovalGate(approve, wall_clock=lambda: f.now)
        with self.assertRaisesRegex(ValueError, "changed"):
            portable_pair.capture(replace(f.drill, approve=gate), f.db, f.lineage)
        self.assertFalse(f.db.in_transaction)

    def test_missing_state_and_unapproved_restore_never_unlock(self):
        f = self.f
        self.record.write_bytes(self.bundle["pair.record"])
        with self.assertRaises(ValueError):
            self.recover(lambda _: None)
        for params in ({"synthetic_only": False}, {"approve": ApprovalGate()}, {"cancelled": lambda: True}):
            with self.assertRaises(PermissionError):
                self.recover(lambda _: self.digest, replace(f.drill, **params))
        f.unlock.assert_not_called()
        self.assertFalse(f.output.exists())

    def test_oversized_or_linked_record_rejected_before_lookup(self):
        self.record.write_bytes(b"x" * 201)
        latest = Mock()
        with self.assertRaises(ValueError):
            self.recover(latest)
        self.record.write_bytes(self.bundle["pair.record"])
        os.link(self.record, self.f.root / "linked")
        with self.assertRaises(ValueError):
            self.recover(latest)
        latest.assert_not_called()
        self.f.unlock.assert_not_called()

    def test_lost_markdown_key_publishes_neither_output_and_retry_succeeds(self):
        f = self.f
        self.record.write_bytes(self.bundle["pair.record"])
        before = set(f.root.iterdir())

        def incomplete(role, stamp):
            if role == "markdown":
                raise LookupError("synthetic unavailable")
            return f.keys[role]

        f.unlock.side_effect = incomplete
        with self.assertRaisesRegex(PermissionError, "Backup key unavailable"):
            self.recover(lambda _: self.digest)
        self.assertEqual(set(f.root.iterdir()), before)
        self.assertFalse(f.output.exists())
        f.unlock.side_effect = lambda role, stamp: f.keys[role]
        self.assertEqual(self.recover(lambda _: self.digest)["generation"], 2)

    def test_coherent_rollback_including_trusted_fingerprint_demonstrates_limit(self):
        # A stale trust source cannot distinguish a valid older set. Document
        # the exact exposure so that a portable record alone never counts as custody.
        f = self.f
        self.lose_origin()
        for name, data in self.old.items():
            md._write(f.root, f.root / name, data)
        result = self.recover(lambda _: self.old_digest)
        self.assertEqual(result["generation"], 1)
        rows = notes.retrieve(f.current.person_id, project_id="harbor",
                              db_path=f.output / "profile.enc", now=f.now)
        self.assertEqual([row["value"] for row in rows], ["Blue"])
        self.assertIn("Next step: Blue", (f.output / "vault/Projects/harbor.md").read_text("utf-8"))

    def test_capture_failure_preserves_caller_transaction(self):
        f = self.f
        f.db.execute("BEGIN")
        try:
            with self.assertRaises(PermissionError):
                self.snapshot()
            self.assertTrue(f.db.in_transaction)
        finally:
            f.db.execute("ROLLBACK")

    def test_record_swapped_during_key_retrieval(self):
        f = self.f
        self.record.write_bytes(self.bundle["pair.record"])
        def swap(role, stamp):
            self.record.write_bytes(self.old["pair.record"])
            return f.keys[role]

        f.unlock.side_effect = swap
        with self.assertRaises(ValueError):
            self.recover(lambda _: self.digest)
        self.assertEqual(f.unlock.call_count, 1)
        self.assertFalse(f.output.exists())

    def test_independent_fingerprint_changed_after_staging(self):
        f = self.f
        self.record.write_bytes(self.bundle["pair.record"])
        digest = self.digest
        write = md._write
        def change(*args):
            nonlocal digest
            write(*args)
            digest = self.old_digest

        with patch.object(md, "_write", change), self.assertRaises(ValueError):
            self.recover(lambda _: digest)
        self.assertEqual(f.unlock.call_count, 2)
        self.assertFalse(f.output.exists())
