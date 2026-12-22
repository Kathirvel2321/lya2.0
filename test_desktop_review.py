"""Trusted gate and real subprocess protocol with generated stores and intercepted requests."""
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from cloud.portable_notes import desktop_review as bridge
from security import vault
from security.approval import ApprovalGate
from security.policy import Session
from storage import markdown_recovery as md, store

HERE = Path(__file__).resolve().parent / "review/2026-12-16-desktop-review"
NODE = shutil.which("node")
SPAWN = subprocess.Popen


@unittest.skipUnless(os.name == "nt", "Isolated Windows drill")
class DesktopReview(unittest.TestCase):
    def setUp(self):
        self.assertTrue(NODE)
        self.now = 2_000_000_000.
        self.elapsed = 0.
        self.cancel = False
        self.challenges = []
        self.verify = lambda c: c
        self.mode = "green"
        self.enterContext(patch.object(vault, "_F", Fernet(Fernet.generate_key())))
        workspace = tempfile.TemporaryDirectory(prefix="lya-drill-", dir=Path(tempfile.gettempdir()).resolve())
        self.root = Path(self.enterContext(workspace))
        self.note = self.root / "vault/Projects/harbor.md"
        self.queue = self.root / "queue/status.sqlite"
        owner = store.create_person("Generated", "admin", db_path=self.root / "profile.enc")
        self.session = Session("admin", "Generated", "synthetic-session", owner, self.now + 600)

        def verify(challenge):
            self.challenges.append(challenge)
            return self.verify(challenge)

        gate = ApprovalGate(verify, clock=lambda: self.elapsed, wall_clock=lambda: self.now)
        self.drill = md.Drill(workspace, lambda: self.session, gate, clock=lambda: self.now,
                              cancelled=lambda: self.cancel, synthetic_only=True)

    def seed(self, base=1):
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ}
        subprocess.run([NODE, "--no-warnings", str(HERE / "seed.mjs"), str(base)], check=True,
                       cwd=self.root, env=env, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        self.original = self.note.read_bytes()
        self.before = self.queue.read_bytes()
        self.base = base

    def run_review(self, **patches):
        def spawn(argv, **options):
            self.assertEqual(argv, [NODE, str(bridge._WORKER)])
            self.assertFalse(set(options["env"]) - {"SystemRoot", "WINDIR"})
            self.assertNotIn("SAMPLE", repr(argv))
            options["env"]["REVIEW_FIXTURE"] = self.mode
            return SPAWN([NODE, "--import", (HERE / "bot.mjs").as_uri(), argv[1]], **options)

        config = dict(node=NODE, page_id="11111111-1111-4111-8111-111111111111",
                      block_id="22222222-2222-4222-8222-222222222222", app_id="app123",
                      owner_id="41", token="app123:SAMPLE", base=self.base, approved=True,
                      no_charge_confirmed=True, monotonic=lambda: self.elapsed)
        with patch.object(bridge.subprocess, "Popen", new=spawn):
            result = bridge.review_suggestion(self.drill, **(config | patches))
        self.assertEqual(self.queue.read_bytes(), self.before)
        return result

    def test_approved_correction_is_local_only(self):
        self.seed()
        self.assertEqual(self.run_review(), "local_change")
        challenge, = self.challenges
        self.assertEqual(challenge.action, "memory_write")
        params = json.loads(challenge.parameters)
        self.assertEqual(params["current"].encode(), self.original)
        self.assertEqual(params["replacement"].encode(), self.note.read_bytes())
        self.assertIn("green planters", params["replacement"])
        self.assertEqual((params["base"], params["target"], params["attempt"]), (1, 2, 1))
        for private in ("app123", "SAMPLE", str(self.root), self.session.id, self.session.person_id):
            self.assertNotIn(private, challenge.parameters)
        self.assertEqual(self.run_review(), "blocked")
        self.assertEqual(len(self.challenges), 1)

    def test_removal_uses_forget_gate(self):
        self.seed(2)
        self.mode = "remove"
        self.assertEqual(self.run_review(), "local_change")
        challenge, = self.challenges
        self.assertEqual(challenge.action, "memory_forget")
        self.assertIsNone(json.loads(challenge.parameters)["replacement"])
        self.assertFalse(self.note.exists())

    def test_boolean_stale_challenge_and_invalidated_challenge_are_not_proof(self):
        self.seed()
        self.verify = lambda c: True
        self.assertEqual(self.run_review(), "declined")
        stale = self.challenges[0]
        self.verify = lambda c: stale
        self.assertEqual(self.run_review(), "declined")
        self.verify = lambda c: self.drill.approve.invalidate() or c
        self.assertEqual(self.run_review(), "declined")
        self.assertEqual(self.note.read_bytes(), self.original)

    def test_denies_before_launch(self):
        self.seed()
        self.cancel = True
        with patch.object(bridge.subprocess, "Popen") as spawn:
            self.assertEqual(bridge.review_suggestion(self.drill, node=NODE, page_id="p", block_id="b",
                app_id="app123", owner_id="41", token="app123:SAMPLE", base=1,
                approved=True, no_charge_confirmed=True), "blocked")
            spawn.assert_not_called()
        self.cancel = False
        for bad in ({"base": True}, {"approved": 1}, {"no_charge_confirmed": False}, {"node": "node"}):
            self.assertEqual(self.run_review(**bad), "blocked")
        with patch.object(self.drill.approve, "verifier", None):
            self.assertEqual(self.run_review(), "blocked")
        self.assertEqual(self.challenges, [])

    def test_changed_remote_state_or_failed_second_read_stops_edit(self):
        self.seed()
        for mode, expected in (("changed", "blocked"), ("revoked", "blocked"), ("lost", "retry")):
            self.mode = mode
            self.assertEqual(self.run_review(), expected)
            self.assertEqual(self.note.read_bytes(), self.original)
        self.assertEqual(len(self.challenges), 3)

    def test_session_expiry_cancellation_or_replacement_at_commit(self):
        self.seed()
        original = self.session
        read = bridge._read
        for event in ("expired", "cancelled", "different", "timeout", "late_cancel"):
            self.session, self.cancel, self.elapsed = original, False, 0.
            self.now = original.verified_until - 600
            phases = []

            def current_session():
                if event == "late_cancel" and phases[-1:] == ["commit"]:
                    self.cancel = True
                return self.session

            self.drill = replace(self.drill, get_session=current_session)

            def intercept(child):
                msg = read(child)
                phases.append(msg.get("phase"))
                if msg.get("phase") == "commit":
                    if event == "expired":
                        self.now = original.verified_until
                    elif event == "different":
                        self.session = replace(original, id="different")
                    elif event == "timeout":
                        self.elapsed = 120.
                    else:
                        self.cancel = True
                return msg

            with patch.object(bridge, "_read", intercept):
                self.assertEqual(self.run_review(), "blocked")
            self.assertEqual(phases, ["approve", "commit"])
            self.assertEqual(self.note.read_bytes(), self.original)

    def test_lost_acknowledgement_never_reports_success_or_retries(self):
        self.seed()
        read = bridge._read

        def drop(child):
            msg = read(child)
            if msg.get("state") == "local_change":
                raise EOFError("Simulated acknowledgement loss")
            return msg

        with patch.object(bridge, "_read", drop):
            self.assertEqual(self.run_review(), "uncertain")
        self.assertIn(b"green planters", self.note.read_bytes())
        self.assertEqual(len(self.challenges), 1)
