"""Two-slot catalogue publication for explicitly prepared, synthetic shared memory."""
from contextlib import closing, contextmanager
from dataclasses import asdict
import hashlib
from pathlib import Path
import sqlite3
import tempfile

from brain.memory_authority_transfer import MAX_BLOB, _envelope, restore_authority
from brain.memory_custody import _approval
from brain.memory_prototype import Conflict, _id, _json, _unlinked
from brain.memory_recovery import _publish
from brain.memory_recovery_latest import SyntheticRecoveryLatest, _decode


class CatalogueBackup:
    """Write the inactive slot before changing the receipt in the latest-store transaction."""

    APP_ID = 0x43415442

    def __init__(self, path, lineage, *, synthetic_only=False):
        if synthetic_only is not True:
            raise PermissionError("Explicit synthetic-only catalogue required.")
        self.path = Path(path).absolute()
        self.lineage = _id(lineage)
        _unlinked(self.path)

    @classmethod
    def create(cls, path, lineage, authority, *, synthetic_only=False, approved=False):
        _approval(synthetic_only, approved, lambda: False)
        backup = cls(path, lineage, synthetic_only=True)

        def writer(tmp_path):
            with closing(sqlite3.connect(tmp_path)) as conn:
                conn.execute("PRAGMA synchronous = FULL")
                conn.execute(f"PRAGMA application_id = {cls.APP_ID}")
                conn.execute("CREATE TABLE meta(lineage TEXT PRIMARY KEY)")
                conn.execute("INSERT INTO meta VALUES(?)", (lineage,))
                conn.execute("CREATE TABLE slots(slot INTEGER PRIMARY KEY CHECK(slot IN (0,1)), "
                             "blob BLOB NOT NULL)")
                conn.executemany("INSERT INTO slots VALUES(?, ?)", [(0, b""), (1, b"")])
                conn.commit()

        # Bootstrap the table and the first verified receipt together. Ordinary
        # publication never recreates missing trust or accepts an empty receipt.
        with authority._repository._db() as db, authority._latest._db() as trusted:
            row, head, pins, entry, paths = authority._link(db, lineage)
            if (row['operation_id'] is not None or authority._latest._confirmed(trusted, lineage) != head
                    or db.execute("SELECT 1 FROM recoveries").fetchone()
                    or db.execute("SELECT COUNT(*) FROM latest").fetchone()[0] != 1):
                raise Conflict("Initial catalogue requires a confirmed active source.")
            staged, _, record = authority._stage(pins, entry, paths)
            if staged != head:
                raise Conflict("Initial catalogue differs from the latest state.")
            trusted.execute(
                "CREATE TABLE catalogue_receipts(lineage TEXT PRIMARY KEY, head TEXT NOT NULL, "
                "slot INTEGER NOT NULL CHECK(slot IN (0,1)), digest TEXT NOT NULL)"
            )
            _publish(backup.path, writer, lambda: False)
            blob = _envelope(authority, db, head, entry, paths, record)
            digest = backup._write_slot(0, blob, lambda: False)
            trusted.execute("INSERT INTO catalogue_receipts VALUES(?, ?, 0, ?)",
                            (lineage, _json(asdict(head)), digest))
        return backup

    @contextmanager
    def _open_backup(self):
        _unlinked(self.path)
        if not self.path.is_file() or self.path.stat().st_nlink != 1:
            raise Conflict("Missing or linked catalogue backup.")
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)) as conn:
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("BEGIN IMMEDIATE")
            if (conn.execute("PRAGMA application_id").fetchone()[0] != self.APP_ID
                    or conn.execute("SELECT lineage FROM meta LIMIT 2").fetchall() != [(self.lineage,)]
                    or conn.execute("SELECT slot FROM slots ORDER BY slot LIMIT 3").fetchall() != [(0,), (1,)]):
                raise Conflict("Unexpected catalogue backup.")
            yield conn
            conn.commit()

    def _receipt(self, trusted):
        if not trusted.in_transaction:
            raise Conflict("Missing latest-store transaction.")
        row = trusted.execute(
            "SELECT head, slot, digest FROM catalogue_receipts WHERE lineage=?", (self.lineage,)
        ).fetchone()
        if row is None:
            raise Conflict("Missing catalogue receipt.")
        head, slot, digest = row
        current = _decode(head)
        if (current is None or current.pins.state.anchor.lineage != self.lineage
                or type(slot) is not int or slot not in (0, 1)):
            raise Conflict("Invalid catalogue receipt.")
        return current, slot, _id(digest, 64)

    @staticmethod
    def _verify_slot(conn, slot, digest):
        row = conn.execute(
            "SELECT blob FROM slots WHERE slot=? AND typeof(blob)='blob' AND length(blob) BETWEEN 1 AND ?",
            (slot, MAX_BLOB),
        ).fetchone()
        if row is None or hashlib.sha256(row[0]).hexdigest() != digest:
            raise Conflict("Catalogue readback failed.")
        return row[0]

    def _write_slot(self, next_slot, blob, cancelled):
        if type(blob) is not bytes or not 0 < len(blob) <= MAX_BLOB:
            raise ValueError("Invalid catalogue envelope size.")
        digest = hashlib.sha256(blob).hexdigest()
        _approval(True, True, cancelled)
        with self._open_backup() as conn:
            if conn.execute("UPDATE slots SET blob=? WHERE slot=?", (blob, next_slot)).rowcount != 1:
                raise Conflict("Catalogue slot update failed.")
        # The slot is committed. Only the separately committed receipt can select it.
        _approval(True, True, cancelled)
        with self._open_backup() as conn:
            self._verify_slot(conn, next_slot, digest)
        return digest

    def publish_authority(self, trusted, staged, authority, db, entry, paths, record, cancelled):
        _approval(True, True, cancelled)
        if staged.pins.state.anchor.lineage != self.lineage:
            raise Conflict("Catalogue lineage mismatch.")
        previous, slot, digest = self._receipt(trusted)
        confirmed = _decode(trusted.execute(
            "SELECT confirmed FROM heads WHERE lineage=?", (self.lineage,)
        ).fetchone()[0])
        if previous != confirmed:
            # Quarantine advances only the writer epoch. Reactivation publishes
            # a fresh complete envelope before returning the new writer grant.
            if (confirmed is None or previous.pins.state.anchor != confirmed.pins.state.anchor
                    or previous.pins.state.writer_epoch + 1 != confirmed.pins.state.writer_epoch
                    or previous.pins.keys_digest != confirmed.pins.keys_digest
                    or previous.pins.backup_sha256 != confirmed.pins.backup_sha256
                    or staged.pins.state.writer_epoch != confirmed.pins.state.writer_epoch + 1):
                raise Conflict("Catalogue receipt differs from the confirmed version.")
        with self._open_backup() as conn:
            self._verify_slot(conn, slot, digest)
        if previous == staged:
            return
        next_slot = 1 - slot
        blob = _envelope(authority, db, staged, entry, paths, record)
        digest = self._write_slot(next_slot, blob, cancelled)
        _approval(True, True, cancelled)
        result = trusted.execute(
            "UPDATE catalogue_receipts SET head=?, slot=?, digest=? WHERE lineage=?",
            (_json(asdict(staged)), next_slot, digest, self.lineage),
        )
        if result.rowcount != 1:
            raise Conflict("Missing catalogue receipt.")
        _approval(True, True, cancelled)

    def read(self, latest):
        if type(latest) is not SyntheticRecoveryLatest:
            raise ValueError("Existing synthetic latest-state record required.")
        with latest._db() as trusted:
            # An authority reservation is an operation marker, not another head.
            if trusted.execute("SELECT 1 FROM heads WHERE lineage=? AND pending IS NOT NULL",
                               (self.lineage,)).fetchone():
                raise Conflict("Reconcile pending publication before catalogue recovery.")
            confirmed = latest._confirmed(trusted, self.lineage)
            head, slot, digest = self._receipt(trusted)
            if head != confirmed:
                raise Conflict("Catalogue backup is not current.")
            with self._open_backup() as conn:
                return self._verify_slot(conn, slot, digest), digest

    def restore(self, destination, *, latest, unlock_key, approved=False, clock):
        _approval(True, approved, lambda: False)
        _unlinked(Path(destination).absolute())
        blob, digest = self.read(latest)
        with tempfile.TemporaryDirectory(dir=Path(destination).absolute().parent) as folder:
            bundle = Path(folder) / 'catalogue.enc'
            bundle.write_bytes(blob)
            return restore_authority(bundle, destination, latest=latest, lineage=self.lineage,
                                     unlock_key=unlock_key, trusted_digest=digest, synthetic_only=True,
                                     approved=True, clock=clock)
