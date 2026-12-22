"""Separate local latest-version record for the synthetic recovery exercise."""
from __future__ import annotations

from dataclasses import dataclass
import re
import sqlite3

__all__ = ["Stamp", "install", "current", "publish"]

_MAX_GEN = (1 << 53) - 1
_HEX32 = re.compile(r"[0-9a-f]{32}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_SELECT = "SELECT lineage, generation, desktop, markdown FROM latest_pair WHERE lineage = ?"
_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS latest_pair ("
    # Preserve types for validation on read. INTEGER affinity would coerce "1" to 1.
    "lineage TEXT PRIMARY KEY, generation ANY NOT NULL, desktop ANY, markdown ANY) STRICT"
)


def _hex(value: object, pattern: re.Pattern[str], name: str) -> str:
    if type(value) is not str or pattern.fullmatch(value) is None:
        raise ValueError(f"invalid {name}")
    return value


def _gen(value: object) -> int:
    if type(value) is not int or value < 1 or value > _MAX_GEN:
        raise ValueError("invalid generation")
    return value


def _fp(value: object, name: str) -> str | None:
    return None if value is None else _hex(value, _HEX64, name)


def _db(db: object, *, allow_in_tx: bool = False) -> sqlite3.Connection:
    if not isinstance(db, sqlite3.Connection) or db.isolation_level is not None or getattr(db, "autocommit", -1) is False:
        raise ValueError("autocommit sqlite3.Connection required")
    if not allow_in_tx and db.in_transaction:
        raise ValueError("caller transaction active")
    return db


@dataclass(frozen=True, slots=True)
class Stamp:
    lineage: str
    generation: int
    desktop: str | None
    markdown: str | None

    def __post_init__(self) -> None:
        _hex(self.lineage, _HEX32, "lineage")
        _gen(self.generation)
        _fp(self.desktop, "desktop")
        _fp(self.markdown, "markdown")


def _row_to_stamp(row: tuple[object, ...] | sqlite3.Row | None, lineage: str) -> Stamp | None:
    if row is None:
        return None
    if len(row) != 4 or row[0] != lineage:
        raise ValueError("malformed row")
    return Stamp(_hex(row[0], _HEX32, "lineage"), _gen(row[1]), _fp(row[2], "desktop"), _fp(row[3], "markdown"))


def install(db: sqlite3.Connection) -> None:
    _db(db).execute(_SCHEMA)


def current(db: sqlite3.Connection, lineage: str) -> Stamp | None:
    _db(db, allow_in_tx=True)
    _hex(lineage, _HEX32, "lineage")
    return _row_to_stamp(db.execute(_SELECT, (lineage,)).fetchone(), lineage)


def publish(db: sqlite3.Connection, previous: Stamp | None, proposed: Stamp, *, guard=None) -> Stamp:
    """A trusted guard may raise to abort after waiting for the writer lock."""
    _db(db)
    if type(proposed) is not Stamp:
        raise ValueError("invalid stamp")
    proposed.__post_init__()
    if previous is None:
        if proposed.generation != 1:
            raise ValueError("initial generation must be 1")
    else:
        if type(previous) is not Stamp:
            raise ValueError("invalid stamp")
        previous.__post_init__()
        if proposed.lineage != previous.lineage or proposed.generation != previous.generation + 1:
            raise ValueError("invalid stamp transition")
    db.execute("BEGIN IMMEDIATE")
    try:
        existing = current(db, proposed.lineage)
        if existing == proposed:
            if guard is not None:
                guard()
            db.execute("COMMIT")
            return existing
        if existing != previous:
            raise ValueError("stale or mismatched stamp")
        if previous is None:
            db.execute(
                "INSERT INTO latest_pair (lineage, generation, desktop, markdown) VALUES (?, ?, ?, ?)",
                (proposed.lineage, proposed.generation, proposed.desktop, proposed.markdown),
            )
        else:
            cur = db.execute(
                "UPDATE latest_pair SET generation = ?, desktop = ?, markdown = ? "
                "WHERE lineage = ? AND generation = ? AND desktop IS ? AND markdown IS ?",
                (proposed.generation, proposed.desktop, proposed.markdown, previous.lineage,
                 previous.generation, previous.desktop, previous.markdown),
            )
            if cur.rowcount != 1:
                raise ValueError("stale or mismatched stamp")
        if current(db, proposed.lineage) != proposed:
            raise ValueError("checkpoint readback failed")
        if guard is not None:
            guard()
        db.execute("COMMIT")
        return proposed
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
