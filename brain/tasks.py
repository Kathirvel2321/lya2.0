"""Explicit, person-scoped tasks in LYA's encrypted local database."""
import time

from security import vault
from storage import store


def _create_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        person_id TEXT NOT NULL REFERENCES people(person_id),
        text_enc TEXT NOT NULL,
        done INTEGER NOT NULL DEFAULT 0 CHECK(done IN (0, 1)),
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS tasks_owner_state ON tasks(person_id, done, id)")


def add(person_id: str, text: str, *, db_path=None, now=None, check=lambda: None) -> int:
    title = " ".join(text.split())
    if not title or len(title) > 300:
        raise ValueError("Use task add followed by 1 to 300 characters.")
    if not person_id:
        raise PermissionError("A verified person is required.")
    stamp = time.time() if now is None else now
    with store.store_connection(db_path) as db:
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1", (person_id,)).fetchone():
            raise PermissionError("The person is inactive or missing.")
        _create_table(db)
        count = db.execute("SELECT count(*) FROM tasks WHERE person_id=? AND done=0", (person_id,)).fetchone()[0]
        if count >= 100:
            raise ValueError("The task list is full (100 open tasks). Complete some first.")
        check()
        cur = db.execute("INSERT INTO tasks(person_id,text_enc,created_at,updated_at) VALUES(?,?,?,?)",
                         (person_id, vault.encrypt_text(title), stamp, stamp))
        return cur.lastrowid


def list_tasks(person_id: str, *, include_done=False, db_path=None) -> list[dict]:
    if not person_id:
        raise PermissionError("A verified person is required.")
    with store.store_connection(db_path, read_only=True) as db:
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1", (person_id,)).fetchone():
            raise PermissionError("The person is inactive or missing.")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone():
            return []
        query = "SELECT id,text_enc,done,created_at FROM tasks WHERE person_id=?"
        if not include_done:
            query += " AND done=0"
        query += " ORDER BY done ASC,id ASC LIMIT 200"
        return [{"id": task_id, "text": vault.decrypt_text(token), "done": bool(done), "created": created}
                for task_id, token, done, created in db.execute(query, (person_id,))]


def complete(person_id: str, task_id: int, *, db_path=None, now=None) -> bool:
    if task_id < 1 or not person_id:
        raise ValueError("Use task done followed by a task number.")
    stamp = time.time() if now is None else now
    with store.store_connection(db_path) as db:
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1", (person_id,)).fetchone():
            raise PermissionError("The person is inactive or missing.")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone():
            return False
        cur = db.execute("UPDATE tasks SET done=1,updated_at=? WHERE id=? AND person_id=? AND done=0",
                         (stamp, task_id, person_id))
        return cur.rowcount == 1


def reopen(person_id: str, task_id: int, *, db_path=None, now=None) -> bool:
    """Take back a completed task."""
    stamp = time.time() if now is None else now
    with store.store_connection(db_path) as db:
        return db.execute("UPDATE tasks SET done=0,updated_at=? WHERE id=? AND person_id=? AND done=1",
                          (stamp, task_id, person_id)).rowcount == 1


def change(person_id: str, *, new=(), renamed=(), removed=(), db_path=None, now=None) -> list[int]:
    """Add, rename and remove open tasks together: all of it, or nothing at all.

    `renamed` holds (number, words now, new words) and `removed` holds (number, words now).
    A task that is done or has other words by now stops everything.
    """
    stamp = time.time() if now is None else now
    titles = [" ".join(text.split()) for text in (*new, *(row[2] for row in renamed))]
    if any(not title or len(title) > 300 for title in titles):
        raise ValueError("A task needs 1 to 300 characters.")
    with store.store_connection(db_path) as db:
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1", (person_id,)).fetchone():
            raise PermissionError("The person is inactive or missing.")
        _create_table(db)
        known = {number: vault.decrypt_text(token) for number, token in
                 db.execute("SELECT id,text_enc FROM tasks WHERE person_id=? AND done=0", (person_id,))}
        if any(known.get(number) != text for number, text, *_ in (*renamed, *removed)):
            raise ValueError("One of these tasks has changed since then, so I changed nothing.")
        if len(known) + len(new) - len(removed) > 100:
            raise ValueError("The task list is full (100 open tasks). Complete some first.")
        for number, _ in removed:
            db.execute("DELETE FROM tasks WHERE id=? AND person_id=?", (number, person_id))
        for (number, _, _), title in zip(renamed, titles[len(new):]):
            db.execute("UPDATE tasks SET text_enc=?,updated_at=? WHERE id=? AND person_id=?",
                       (vault.encrypt_text(title), stamp, number, person_id))
        return [db.execute("INSERT INTO tasks(person_id,text_enc,created_at,updated_at) VALUES(?,?,?,?)",
                           (person_id, vault.encrypt_text(title), stamp, stamp)).lastrowid for title in titles[:len(new)]]


def remove(person_id: str, task_id: int, *, db_path=None) -> bool:
    """Take back an added task that is still open."""
    with store.store_connection(db_path) as db:
        return db.execute("DELETE FROM tasks WHERE id=? AND person_id=? AND done=0", (task_id, person_id)).rowcount == 1
