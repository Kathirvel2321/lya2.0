"""Portable checkpoint for a stopped, single-writer synthetic recovery exercise.

The independent controller keeps the latest fingerprint separate from both
the backup and the unlock keys. It must exclude new publications throughout
recovery. The transient SQLite copy never replaces the publication database.
"""
from contextlib import closing
from dataclasses import astuple, replace
import sqlite3

from storage import latest_pair, markdown_recovery as md, pair_record, paired_restore


def _active(drill):
    if type(drill) is not md.Drill or drill.cancelled():
        raise PermissionError("An active drill is required.")
    return drill._root()


def capture(drill, witness, lineage):
    """Return canonical metadata and a separate fingerprint for an approved pair."""
    root = _active(drill)
    if witness.in_transaction:
        raise PermissionError("Requires a fresh checkpoint.")
    stamp = latest_pair.current(witness, lineage)
    if stamp is None:
        raise ValueError("Missing checkpoint.")
    record = pair_record.encode(stamp)
    digest = pair_record.fingerprint(stamp)
    session = drill._authorize(root, "memory_backup", root / "pair.record",
                               operation="synthetic-export-checkpoint", fingerprint=digest)
    paired_restore._read_set(root, stamp)
    witness.execute("BEGIN IMMEDIATE")
    try:
        drill._check(root, session)
        if latest_pair.current(witness, lineage) != stamp:
            raise ValueError("Checkpoint changed.")
        return record, digest
    finally:
        witness.execute("ROLLBACK")


def recover(drill, lineage, *, latest, initialize, unlock):
    """Verify a bounded record against a trusted current fingerprint before unlocking."""
    root = _active(drill)
    path = root / "pair.record"
    latest_pair.Stamp(lineage, 1, None, None)  # Validate before requesting independent state.
    record = md._snapshot(root, path, pair_record.MAX_RECORD_BYTES)
    stamp = pair_record.verify(record, latest(lineage), lineage)

    def cancelled():
        if drill.cancelled():
            return True
        # Re-check even after key callbacks and staging. The controller also
        # needs exclusive custody through publication to rule out a final race.
        current = md._snapshot(root, path, pair_record.MAX_RECORD_BYTES)
        if pair_record.verify(current, latest(lineage), lineage) != stamp:
            raise ValueError("Recovery checkpoint changed.")
        return drill.cancelled()

    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        latest_pair.install(db)
        db.execute("INSERT INTO latest_pair(lineage,generation,desktop,markdown) VALUES(?,?,?,?)",
                   astuple(stamp))
        return paired_restore.restore_pair(replace(drill, cancelled=cancelled), db, lineage,
                                           initialize=initialize, unlock=unlock)
