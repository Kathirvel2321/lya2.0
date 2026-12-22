"""Sealed, bounded maintenance receipts inside a caller-owned synthetic backup transaction."""
import json
import sqlite3
from contextlib import closing
from cryptography.fernet import Fernet, InvalidToken

_MAX_BLOB, _PREFIX = 36 * 1024, b"brain.retention_queue.v1:"


def _validate(tickets: list[bytes] | tuple[bytes, ...]) -> list[bytes]:
    if not isinstance(tickets, (list, tuple)) or any(type(t) is not bytes for t in tickets):
        raise TypeError("invalid tickets")
    if (len(tickets) > 3 or any(not (1 <= len(t) <= 8192) or not t.isascii() for t in tickets)
            or len(set(tickets)) != len(tickets)):
        raise ValueError("invalid ticket")
    return list(tickets)


def _read(db: sqlite3.Connection, cipher: Fernet) -> list[bytes] | None:
    if not isinstance(db, sqlite3.Connection) or not isinstance(cipher, Fernet):
        raise TypeError("invalid arguments")
    try:
        if not db.in_transaction:
            raise RuntimeError("active transaction required")
        with closing(db.cursor()) as cur:
            cur.row_factory = None
            if cur.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='maintenance_receipts'").fetchone() is None:
                return None
            # Do not transfer oversized values into Python before validation.
            rows = cur.execute(
                "SELECT id, CASE WHEN typeof(payload)='blob' AND length(payload) BETWEEN 1 AND ? "
                "THEN payload END FROM main.maintenance_receipts LIMIT 2", (_MAX_BLOB,)
            ).fetchall()
    except sqlite3.Error:
        raise RuntimeError("queue read failed") from None
    if len(rows) != 1:
        raise RuntimeError("invalid queue row count")
    rid, blob = rows[0]
    if type(rid) is not int or rid != 1 or type(blob) is not bytes:
        raise ValueError("invalid queue row")
    try:
        raw = cipher.decrypt(blob)
        data = json.loads(raw[len(_PREFIX):].decode("ascii")) if raw.startswith(_PREFIX) else None
    except (InvalidToken, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise ValueError("invalid queue payload") from None
    if type(data) is not list or any(type(x) is not str or not x.isascii() for x in data):
        raise ValueError("invalid queue payload")
    return _validate([x.encode("ascii") for x in data])


def _write(db: sqlite3.Connection, cipher: Fernet, tickets: list[bytes], create: bool) -> list[bytes]:
    encoded = json.dumps([t.decode("ascii") for t in tickets], separators=(",", ":")).encode("ascii")
    token = cipher.encrypt(_PREFIX + encoded)
    if len(token) > _MAX_BLOB:
        raise ValueError("queue exceeds size limit")
    try:
        if create:
            db.execute("CREATE TABLE main.maintenance_receipts(id INTEGER PRIMARY KEY, payload BLOB)")
            db.execute("INSERT INTO main.maintenance_receipts(id, payload) VALUES (1, ?)", (token,))
        elif db.execute("UPDATE main.maintenance_receipts SET payload=? WHERE id=1", (token,)).rowcount != 1:
            raise RuntimeError("queue write failed")
    except sqlite3.Error:
        raise RuntimeError("queue write failed") from None
    if _read(db, cipher) != tickets:
        raise RuntimeError("queue verification failed")
    return tickets


def load_queue(db: sqlite3.Connection, cipher: Fernet, *, initialize: bool = False) -> list[bytes]:
    """Load validated receipt tickets inside an active BEGIN IMMEDIATE transaction."""
    if type(initialize) is not bool:
        raise TypeError("invalid initialize flag")
    tickets = _read(db, cipher)
    if tickets is None and not initialize:
        raise RuntimeError("queue table missing")
    return tickets if tickets is not None else _write(db, cipher, [], True)


def save_queue(db: sqlite3.Connection, cipher: Fernet, tickets: list[bytes] | tuple[bytes, ...]) -> None:
    """Persist validated receipt tickets and verify readback inside an active transaction."""
    if _read(db, cipher) is None:
        raise RuntimeError("queue table missing")
    _write(db, cipher, _validate(tickets), False)
