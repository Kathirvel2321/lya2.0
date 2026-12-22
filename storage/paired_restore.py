"""Offline Windows recovery of two generated selections as one new directory.

The controller supplies a separate trusted SQLite connection, the expected
lineage, disposable profile initializer, trusted approval and key retrieval.
No configured store, live vault or cloud service is selected here.
"""
from dataclasses import asdict
from hashlib import sha256
import os
from pathlib import Path
import tempfile

from storage import latest_pair, markdown_archive, markdown_recovery as md, recovery, store


def _read_set(root, stamp):
    def read(filename, digest, limit):
        path = root / filename
        if digest is None:
            if os.path.lexists(path):
                raise ValueError("Unexpected archive for an empty selection.")
            return None
        blob = md._snapshot(root, path, limit)
        if sha256(blob).hexdigest() != digest:
            raise ValueError("Archive does not match the confirmed selection.")
        return blob

    return (read("desktop.lya-notes", stamp.desktop, recovery.MAX_BYTES),
            read("selected.lya-vault", stamp.markdown, markdown_archive.MAX_ARCHIVE_BYTES))


def record_pair(drill, witness, previous, proposed):
    """The controller must supply both expected export digests or explicit empty selections."""
    if type(drill) is not md.Drill or drill.cancelled():
        raise PermissionError("An active synthetic drill is required.")
    root = drill._root()
    if type(proposed) is not latest_pair.Stamp:
        raise ValueError("Missing backup checkpoint.")
    session = drill._authorize(root, "memory_backup", root / "restored-pair",
                               operation="synthetic-confirm-pair", checkpoint=asdict(proposed))
    _read_set(root, proposed)
    drill._check(root, session)
    return latest_pair.publish(witness, previous, proposed, guard=lambda: drill._check(root, session))


def restore_pair(drill, witness, lineage, *, initialize, unlock):
    """Recover into a new, inactive folder only. Never merge into an existing profile."""
    if type(drill) is not md.Drill or drill.cancelled():
        raise PermissionError("An active synthetic drill is required.")
    root = drill._root()
    target = root / "restored-pair"
    if witness.in_transaction or os.path.lexists(target):
        raise PermissionError("Requires a fresh read and new destination.")
    stamp = latest_pair.current(witness, lineage)
    if stamp is None:
        raise ValueError("Current checkpoint unavailable.")

    def fresh():
        if latest_pair.current(witness, lineage) != stamp:
            raise ValueError("Backup changed during recovery.")

    with tempfile.TemporaryDirectory(dir=root) as scratch:
        stage = Path(scratch) / "pair"
        stage.mkdir()
        profile = stage / "profile.enc"
        # The trusted test controller creates a new fake owner. Never copy identity from a backup.
        initialize(profile)
        md._identity(profile)
        session = recovery._authorize("memory_restore", {
            "operation": "synthetic-recover-pair", "checkpoint": asdict(stamp),
            "destination": str(target), "database": str(profile),
        }, drill.get_session, drill.approve, profile, drill.clock)

        def check(empty=False):
            if drill.cancelled():
                raise PermissionError("Recovery cancelled.")
            md._identity(profile)
            with store.store_connection(profile, read_only=True) as db:
                recovery._owner(db, session)
                if empty and db.execute("SELECT 1 FROM memories LIMIT 1").fetchone():
                    raise PermissionError("A new empty profile is required.")
            recovery._session(drill.get_session, drill.clock, session)
            fresh()

        def get_key(role):
            check(empty=True)
            try:
                key = unlock(role, stamp)
            except Exception:
                raise PermissionError("Backup key unavailable.") from None
            check(empty=True)
            if type(key) is not bytes:
                raise ValueError("Expected a generated key.")
            return key

        check(empty=True)
        desktop, markdown = _read_set(root, stamp)
        desktop_key = get_key("desktop") if desktop is not None else None
        markdown_key = get_key("markdown") if markdown is not None else None
        if desktop_key is not None and desktop_key == markdown_key:
            raise ValueError("Use separate keys for the two archives.")
        files = {} if markdown is None else markdown_archive.unseal(markdown, markdown_key, synthetic_only=True)
        report = {"restored": 0, "expired_skipped": 0}
        if desktop is not None:
            report = recovery.restore_notes(desktop, desktop_key, db_path=profile, approve=drill.approve,
                                            get_session=drill.get_session, clock=drill.clock,
                                            cancelled=drill.cancelled)
        vault = stage / "vault"
        vault.mkdir()
        for name, content in files.items():
            md._write(root, vault / name, content)
        _read_set(root, stamp)
        check()
        # Prevent publication of a stale pair if a new generation was confirmed
        # during key retrieval, approval or staging. Recheck the owner and cancellation
        # after any wait for the lock, immediately before publishing the directory.
        if witness.in_transaction:
            raise PermissionError("Unexpected transaction.")
        witness.execute("BEGIN IMMEDIATE")
        try:
            check()
            os.rename(stage, target)
        finally:
            witness.execute("ROLLBACK")
        return {**report, "markdown": len(files), "generation": stamp.generation}
