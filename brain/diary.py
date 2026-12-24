"""LYA's action diary: what she did for the owner, and how to take it back.

Entries stay 30 days in the encrypted store on the laptop. They hold the owner's
request and each step's result. What a saved note says is never copied here, so
"forget that" still means it is gone.
"""
import json

from security import vault
from storage import store

KEEP = 30 * 86400
MOST = 2000  # Oldest entries leave first, however busy the month was.


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='action_diary'").fetchone()


def write(person_id, place, asked, steps, *, db_path=None, now):
    """Keep one request and its finished steps. Return the entry's number."""
    with store.store_connection(db_path) as db:
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1", (person_id,)).fetchone():
            raise PermissionError('The person is inactive or missing.')
        db.execute("""CREATE TABLE IF NOT EXISTS action_diary (
            id INTEGER PRIMARY KEY AUTOINCREMENT, person_id TEXT NOT NULL REFERENCES people(person_id),
            at REAL NOT NULL, place TEXT NOT NULL, entry_enc TEXT NOT NULL,
            undone INTEGER NOT NULL DEFAULT 0 CHECK(undone IN (0,1)))""")
        db.execute('DELETE FROM action_diary WHERE at<=?', (now - KEEP,))
        db.execute('DELETE FROM action_diary WHERE id<=(SELECT MAX(id) FROM action_diary)-?', (MOST,))
        return db.execute('INSERT INTO action_diary(person_id,at,place,entry_enc) VALUES(?,?,?,?)',
                          (person_id, now, place, vault.encrypt_text(json.dumps({'asked': asked, 'steps': steps})))).lastrowid


def entries(person_id, *, db_path=None, now, since=0, until=None, place=None, limit=50):
    """The person's entries, newest first."""
    with store.store_connection(db_path, read_only=True) as db:
        if not _exists(db):
            return []
        found = db.execute("""SELECT d.id,d.at,d.place,d.entry_enc,d.undone FROM action_diary d JOIN people p USING(person_id)
            WHERE d.person_id=? AND p.active=1 AND d.at>? AND d.at>=? AND (? IS NULL OR d.at<?) AND (? IS NULL OR d.place=?)
            ORDER BY d.id DESC LIMIT ?""", (person_id, now - KEEP, since, until, until, place, place, limit)).fetchall()
        return [dict(id=number, at=at, place=where, undone=bool(undone), **json.loads(vault.decrypt_text(entry)))
                for number, at, where, entry, undone in found]


def mark_undone(number, *, db_path=None):
    with store.store_connection(db_path) as db:
        db.execute('UPDATE action_diary SET undone=1 WHERE id=?', (number,))


def expire(*, db_path=None, now):
    """Remove entries older than 30 days. Write only when there is something to remove."""
    with store.store_connection(db_path, read_only=True) as db:
        if not _exists(db) or not db.execute('SELECT 1 FROM action_diary WHERE at<=? LIMIT 1', (now - KEEP,)).fetchone():
            return 0
    with store.store_connection(db_path) as db:
        return db.execute('DELETE FROM action_diary WHERE at<=?', (now - KEEP,)).rowcount


def clear(person_id, *, db_path=None):
    with store.store_connection(db_path, erase=True) as db:
        return db.execute('DELETE FROM action_diary WHERE person_id=?', (person_id,)).rowcount if _exists(db) else 0
