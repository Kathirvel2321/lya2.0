"""Disposable, generated-only child. It never opens a caller-supplied path."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from brain import notes, obsidian
from security import vault
from security.approval import ApprovalGate
from security.policy import Session
from storage import markdown_recovery as md, portable_pair, store


def worker():
    if os.name != "nt" or sys.stdin.isatty():
        raise RuntimeError("Requires a Windows test controller.")
    now = 2_000_000_000.
    request = json.loads(sys.stdin.buffer.readline(131072))
    lineage, current = request["lineage"], request["current"]
    session = None

    def initialize(path):
        nonlocal session
        owner = store.create_person("New synthetic owner", "admin", db_path=path)
        session = Session("admin", "Example", "new-session", owner, now + 600)

    def unlock(role, stamp):
        if stamp.lineage != lineage or role not in ("desktop", "markdown"):
            raise PermissionError()
        print(role, flush=True)
        return sys.stdin.buffer.readline(100).rstrip(b"\r\n")

    def clock():
        return now

    parent = Path(tempfile.gettempdir()).resolve(strict=True)
    workspace = tempfile.TemporaryDirectory(prefix="lya-drill-", dir=parent)
    with workspace as folder, patch.object(vault, "_F", Fernet(Fernet.generate_key())):
        root = Path(folder)
        for name in ("pair.record", "desktop.lya-notes", "selected.lya-vault"):
            if name in request["bundle"]:
                md._write(root, root / name, base64.b64decode(request["bundle"][name], validate=True))
        gate = ApprovalGate(lambda challenge: challenge, wall_clock=clock)
        drill = md.Drill(workspace, lambda: session, gate, clock=clock, synthetic_only=True)
        output = root / "restored-pair"
        try:
            report = portable_pair.recover(drill, lineage, latest=lambda value: current if value == lineage else None,
                                           initialize=initialize, unlock=unlock)
        except ValueError:
            if os.path.lexists(output):
                raise RuntimeError("Refused restore left an output.")
            return "refused"

        rows = notes.retrieve(session.person_id, project_id="harbor", db_path=output / "profile.enc", now=now)
        with patch.dict(os.environ, LYA_OBSIDIAN_VAULT=str(output / "vault")):
            matches = obsidian.recall("harbor", lambda: None)
        if report == {"generation": 2, "restored": 1, "expired_skipped": 0, "markdown": 1}:
            if [row["value"] for row in rows] == ["Green"] and [m.next_step for m in matches] == ["Green"]:
                return "corrected"
        if report == {"generation": 3, "restored": 0, "expired_skipped": 0, "markdown": 0}:
            if not rows and not matches and not list((output / "vault").iterdir()):
                return "empty"
        raise RuntimeError("Unexpected restored contents.")


if __name__ == "__main__":
    print(worker(), flush=True)
