"""Bounded note retention and one-hop knowledge graph in the existing encrypted store.

These are internal storage operations. The workflow checks session and permission
before calling them. Model output never calls these functions.
"""
import time
import math
import re
from storage import store
from security import vault

KINDS = {"fact", "preference", "lesson", "decision", "private"}
LIFETIMES = {"short": 7 * 86400, "long": 90 * 86400, "permanent": None}
RELATIONS = {"related_to", "depends_on", "supports", "contradicts"}
MAX_NOTES = 2000  # Keep whole-file encrypted transactions bounded on a laptop.
PROJECT_COMPLETED = 'project-completed'
PROJECT_SUPERSEDED = 'project-superseded'
PROJECT_HISTORICAL = (PROJECT_COMPLETED, PROJECT_SUPERSEDED)
NEXT_STEP_PREFIX = 'Next step · '


normalize_project_id = store.normalize_project_id


def expire(person_id, *, db_path=None, now=None):
    now = time.time() if now is None else now
    with store.store_connection(db_path) as db:
        cur = db.execute("DELETE FROM memories WHERE person_id = ? AND expires_at <= ?", (person_id, now))
        return cur.rowcount


def save(person_id, key, value, retention="short", *, until=None, kind="fact",
         db_path=None, now=None, correct=False, project_id="", idempotent=False, check=lambda: None,
         single_next_step=False, select_project=False, extend_until=None):
    project_id = normalize_project_id(project_id)
    now = time.time() if now is None else now
    key, value = key.strip(), value.strip()
    if not person_id or not key or len(key) > 160 or not value or len(value) > 2000:
        raise ValueError("Use a non-empty label (up to 160 characters) and note (up to 2,000).")
    if kind not in KINDS:
        raise ValueError("Credentials are not conversational memories.")
    if retention == "until":
        if until is None or not math.isfinite(until) or until <= now:
            raise ValueError("The expiry must be a future timestamp with a timezone.")
        expiry = float(until)
    elif retention in LIFETIMES:
        ttl = LIFETIMES[retention]
        expiry = now + ttl if ttl else None
    else:
        raise ValueError("Choose short, long, until, permanent or session.")
    with store.store_connection(db_path) as db:
        check()
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1", (person_id,)).fetchone():
            raise PermissionError("An active identity is required.")
        db.execute("DELETE FROM memories WHERE person_id=? AND expires_at<=?", (person_id, now))
        rows = db.execute("SELECT id,key_enc,kind,retention,expires_at,project_id,source FROM memories WHERE person_id=?", (person_id,)).fetchall()
        scoped = [(row, vault.decrypt_text(row[1])) for row in rows if row[5] == project_id]
        existing = [row for row, label in scoped if label.casefold() == key.casefold()]
        if len(existing) > 1:
            raise ValueError("That label has legacy duplicates. Resolve them before correcting it.")
        if existing:
            mid, _, old_kind, old_retention, old_expiry, _, source = existing[0]
            if old_kind not in KINDS:
                raise PermissionError("That label belongs to a protected record.")
            if idempotent:
                if select_project:
                    write_project_focus(db, person_id, project_id)
                if single_next_step and source in PROJECT_HISTORICAL:
                    check()
                    close_older_steps(db, (row[0] for row, label in scoped if row[0] != mid and label.startswith(NEXT_STEP_PREFIX)), now)
                    db.execute("UPDATE memories SET source='user',revision=revision+1,updated_at=? WHERE id=?",
                               (str(now), mid))
                    return {"id": mid, "retention": old_retention, "expires_at": old_expiry}
                return {"id": mid, "retention": old_retention, "expires_at": old_expiry, "existing": True}
            if not correct:
                raise ValueError("A note already has that label. Use correct label = value.")
            if extend_until and old_retention == "until" and extend_until > old_expiry:
                old_expiry = extend_until  # The event moved later.
            db.execute("UPDATE memories SET value_enc=?,retention=?,expires_at=?,revision=revision+1,updated_at=? WHERE id=?",
                       (vault.encrypt_text(value), old_retention, old_expiry, str(now), mid))
            return {"id": mid, "retention": old_retention, "expires_at": old_expiry}
        if correct:
            raise ValueError("No active note has that label.")
        if len(rows) >= MAX_NOTES:
            raise ValueError("The 2,000-note budget is full. Review notes before saving more.")
        check()
        if select_project:
            write_project_focus(db, person_id, project_id)
        if single_next_step:
            close_older_steps(db, (row[0] for row, label in scoped if label.startswith(NEXT_STEP_PREFIX)), now)
        cur = db.execute("""INSERT INTO memories
            (person_id,kind,key_enc,value_enc,source,importance,hits,created_at,updated_at,retention,expires_at,project_id)
            VALUES (?,?,?,?, 'user',1,0,?,?,?,?,?)""",
            (person_id, kind, vault.encrypt_text(key), vault.encrypt_text(value), str(now), str(now), retention, expiry, project_id))
        return {"id": cur.lastrowid, "retention": retention, "expires_at": expiry}


def expire_all(*, db_path=None, now=None):
    """Delete every finished note. Write only when there is something to delete."""
    now = time.time() if now is None else now
    with store.store_connection(db_path, read_only=True) as db:
        if not db.execute("SELECT 1 FROM memories WHERE expires_at<=? LIMIT 1", (now,)).fetchone():
            return 0
    with store.store_connection(db_path) as db:
        return db.execute("DELETE FROM memories WHERE expires_at<=?", (now,)).rowcount


def timed(person_id, *, db_path=None, now=None):
    """The person's everyday notes that will be deleted, soonest first."""
    return [row for row in everyday(person_id, db_path=db_path, now=now) if row['expires_at'] is not None]


def everyday(person_id, *, db_path=None, now=None, projects=False):
    """The person's notes outside projects, or with projects=True also the current project notes."""
    now = time.time() if now is None else now
    with store.store_connection(db_path, read_only=True) as db:
        rows = db.execute("""SELECT m.id,m.kind,m.key_enc,m.value_enc,m.expires_at,m.project_id FROM memories m JOIN people p USING(person_id)
            WHERE m.person_id=? AND p.active=1 AND (m.project_id='' OR ? AND m.source NOT IN (?,?))
            AND (m.expires_at IS NULL OR m.expires_at>?)
            ORDER BY m.expires_at,m.id""", (person_id, projects, *PROJECT_HISTORICAL, now)).fetchall()
        return [dict(id=mid, kind=kind, key=vault.decrypt_text(key), value=vault.decrypt_text(value), expires_at=expiry,
                     **({'project': project} if projects else {}))
                for mid, kind, key, value, expiry, project in rows if kind in KINDS]


def set_expiry(person_id, note_id, until, *, db_path=None, now=None, check=lambda: None):
    """Give one everyday note a new last moment, or None to keep it until forgotten."""
    now = time.time() if now is None else now
    with store.store_connection(db_path) as db:
        check()
        return db.execute(f"""UPDATE memories SET retention=?,expires_at=?,revision=revision+1,updated_at=?
            WHERE id=? AND person_id=? AND project_id='' AND (expires_at IS NULL OR expires_at>?)
            AND kind IN ({','.join('?' for _ in KINDS)})""",
                          ('permanent' if until is None else 'until', until, str(now), note_id, person_id, now,
                           *KINDS)).rowcount == 1


def write_project_focus(db, person_id, project_id):
    db.execute('''CREATE TABLE IF NOT EXISTS project_focus (
        person_id TEXT PRIMARY KEY REFERENCES people(person_id), project_id TEXT NOT NULL)''')
    db.execute('''INSERT INTO project_focus(person_id, project_id) VALUES (?, ?)
        ON CONFLICT(person_id) DO UPDATE SET project_id=excluded.project_id''', (person_id, project_id))


def close_older_steps(db, ids, now):
    db.executemany('''UPDATE memories SET source=?, revision=revision+1, updated_at=?
        WHERE id=? AND kind='fact' AND source NOT IN (?, ?)''',
        ((PROJECT_SUPERSEDED, str(now), mid, *PROJECT_HISTORICAL) for mid in ids))


def retrieve(person_id, query="", *, db_path=None, now=None, limit=6, project_id="", label_prefix="",
             current_only=False):
    """Rank scoped notes in the encrypted store's FTS index, then add graph evidence."""
    project_id = normalize_project_id(project_id)
    limit = max(0, min(int(limit), 6))
    if not limit or not person_id:
        return []
    now = time.time() if now is None else now
    ignored = {"what", "does", "have", "with", "that", "this", "please", "tell", "about", "should", "would", "could"}
    tokens = sorted({x for x in re.findall(r"\w+", query.casefold()) if len(x) > 2} - ignored)[:64]
    with store.store_connection(db_path, read_only=True) as db:
        if not db.execute("SELECT 1 FROM people WHERE person_id=? AND active=1", (person_id,)).fetchone():
            return []
        if tokens:
            # Quoted tokens are data, never caller-supplied FTS operators.
            expression = ' OR '.join('"' + token + '"' for token in tokens)
            ranked_ids = [mid for (mid,) in db.execute("""
                SELECT note_search.rowid FROM note_search
                JOIN memories m ON m.id=note_search.rowid
                WHERE note_search MATCH ? AND note_search.person_id=?
                  AND m.person_id=? AND m.project_id=? AND m.kind IN ('fact','preference','lesson','decision','private')
                  AND (m.expires_at IS NULL OR m.expires_at>?)
                  AND (NOT ? OR m.source NOT IN (?, ?))
                ORDER BY bm25(note_search,3.0,1.0),note_search.rowid DESC LIMIT ?""",
                (expression, person_id, person_id, project_id, now, current_only, *PROJECT_HISTORICAL, limit))]
        else:
            ranked_ids = [mid for (mid,) in db.execute("""
                SELECT id FROM memories WHERE person_id=? AND project_id=?
                  AND kind IN ('fact','preference','lesson','decision','private')
                  AND (expires_at IS NULL OR expires_at>?)
                  AND (NOT ? OR source NOT IN (?, ?))
                  AND (?='' OR id IN (SELECT rowid FROM note_search WHERE substr(label,1,length(?))=?))
                ORDER BY id DESC LIMIT ?""", (person_id, project_id, now, current_only, *PROJECT_HISTORICAL, label_prefix,
                                               label_prefix, label_prefix, limit))]
        if not ranked_ids:
            return []
        seeds = ranked_ids[:max(1, limit-2)] if tokens else ranked_ids
        candidates = []
        if tokens:
            placeholders = ','.join('?' for _ in seeds)
            edges = db.execute(f"""SELECT e.src,e.dst,e.relation FROM memory_links e
                JOIN memories a ON a.id=e.src JOIN memories b ON b.id=e.dst
                WHERE (e.src IN ({placeholders}) OR e.dst IN ({placeholders}))
                  AND a.person_id=? AND b.person_id=? AND a.project_id=? AND b.project_id=?
                  AND a.kind IN ('fact','preference','lesson','decision','private')
                  AND b.kind IN ('fact','preference','lesson','decision','private')
                  AND (a.expires_at IS NULL OR a.expires_at>?)
                  AND (b.expires_at IS NULL OR b.expires_at>?)""",
                (*seeds, *seeds, person_id, person_id, project_id, project_id, now, now))
            priority = {'contradicts': 0, 'depends_on': 1, 'supports': 2, 'related_to': 3}
            for src, dst, relation in edges:
                other = dst if src in seeds else src
                if other not in seeds:
                    candidates.append((priority.get(relation, 4), other))
        order = list(seeds) + [mid for _, mid in sorted(candidates)] + ranked_ids
        ids = list(dict.fromkeys(order))
        placeholders = ','.join('?' for _ in ids)
        rows = db.execute(f"""SELECT id,kind,key_enc,value_enc,source,importance,hits,
            created_at,retention,expires_at,revision FROM memories
            WHERE id IN ({placeholders}) AND person_id=? AND project_id=?
              AND kind IN ('fact','preference','lesson','decision','private')
              AND (expires_at IS NULL OR expires_at>?)
              AND (NOT ? OR source NOT IN (?, ?))""", (*ids, person_id, project_id, now, current_only, *PROJECT_HISTORICAL))
        by_id = {}
        for mid, kind, key_enc, value_enc, source, importance, hits, created, retention, expiry, revision in rows:
            try:
                key, value = vault.decrypt_text(key_enc), vault.decrypt_text(value_enc)
            except Exception:
                continue
            by_id[mid] = {"id": mid, "person_id": person_id, "kind": kind, "key": key,
                          "value": value, "source": source, "importance": importance,
                          "hits": hits, "created_at": created, "retention": retention,
                          "expires_at": expiry, "revision": revision}
            if project_id:
                by_id[mid]["project_id"] = project_id
        return [by_id[mid] for mid in ids if mid in by_id][:limit]


def link(person_id, src, relation, dst, *, db_path=None, now=None, project_id=""):
    project_id = normalize_project_id(project_id)
    if relation not in RELATIONS or src == dst:
        raise ValueError("Use two different notes and related_to, depends_on, supports or contradicts.")
    now = time.time() if now is None else now
    with store.store_connection(db_path) as db:
        rows = db.execute("SELECT id,kind FROM memories WHERE person_id=? AND project_id=? AND id IN (?,?) AND (expires_at IS NULL OR expires_at>?)",
                          (person_id, project_id, src, dst, now)).fetchall()
        if len(rows) != 2 or any(kind not in KINDS for _, kind in rows):
            raise PermissionError("Both active notes must belong to this person.")
        db.execute("INSERT OR IGNORE INTO memory_links(src,dst,relation) VALUES (?,?,?)", (src, dst, relation))


def graph(person_id, *, db_path=None, now=None, project_id=""):
    project_id = normalize_project_id(project_id)
    now = time.time() if now is None else now
    active = {r["id"]: r for r in store.recall(person_id, limit=MAX_NOTES, db_path=db_path, context_only=True, now=now, project_id=project_id)}
    with store.store_connection(db_path, read_only=True) as db:
        rows = db.execute("""SELECT e.src,e.relation,e.dst FROM memory_links e
            JOIN memories a ON a.id=e.src JOIN memories b ON b.id=e.dst
            WHERE a.person_id=? AND b.person_id=? AND a.project_id=? AND b.project_id=?
              AND a.kind IN ('fact','preference','lesson','decision','private')
              AND b.kind IN ('fact','preference','lesson','decision','private')
              AND (a.expires_at IS NULL OR a.expires_at>?)
              AND (b.expires_at IS NULL OR b.expires_at>?) LIMIT 200""",
            (person_id, person_id, project_id, project_id, now, now)).fetchall()
    return [(active[a]["key"], relation, active[b]["key"]) for a, relation, b in rows if a in active and b in active]
