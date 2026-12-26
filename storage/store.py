"""storage/store.py — Clean, encrypted, person-scoped storage for LYA.

Implements the architecture agreed in LYA_FOUNDATION_DECISIONS.md:
- Store lives outside the repository root in %LOCALAPPDATA%\\LYA (or LYA_DATA_DIR)
- Fernet authenticated encrypted SQLite at rest with atomic replacement and process locking
- Person-scoped schemas: people, face_templates, pending_faces, memories, vault_items, audit_events
- Unknown thumbnails expire automatically after 7 days
- Audit log never stores secrets, biometric data, or private transcript text
"""

from contextlib import contextmanager
import datetime
import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import sqlite3
import threading
import time

from cryptography.fernet import InvalidToken

from security import vault
from storage import safety
from storage.safety import StoreDamaged

_store_lock = threading.RLock()


def normalize_project_id(project_id):
    if type(project_id) is not str or (project_id and not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", project_id)):
        raise ValueError("Use a project ID of up to 64 letters, numbers, underscores or hyphens.")
    return project_id.casefold()


def get_data_dir() -> Path:
    """Return root directory for LYA runtime data outside source code."""
    custom = os.environ.get("LYA_DATA_DIR")
    if custom:
        return Path(custom).resolve()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return (Path(local_app_data) / "LYA").resolve()
    return (Path.home() / ".local" / "share" / "LYA").resolve()


def ensure_layout(base_dir: Path | None = None) -> dict[str, Path]:
    """Ensure standard LYA directory layout exists."""
    base = base_dir or get_data_dir()
    dirs = {
        "root": base,
        "faces": base / "faces",
        "vault": base / "vault",
        "models": base / "models",
        "logs": base / "logs",
        "db": base / "lya.db.enc",
    }
    for key in ("faces", "vault", "models", "logs"):
        dirs[key].mkdir(parents=True, exist_ok=True)
    return dirs


@contextmanager
def locked(target: Path, *, mutex=_store_lock):
    """Hold the store's thread and process lock."""
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_file = str(target) + ".lock"

    with mutex, open(lock_file, "a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0, 2)
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            deadline = time.monotonic() + 10.0
            while True:
                try:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("LYA database lock timeout.")
                    time.sleep(0.04)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_UN)


@contextmanager
def store_connection(db_path: Path | None = None, *, read_only: bool = False, erase: bool = False):
    """Encrypted in-memory SQLite with thread/process locking and atomic write.

    Pass erase for a deliberate removal, so older automatic copies go as well.
    """
    target = Path(db_path) if db_path else get_data_dir() / "lya.db.enc"
    with locked(target):
        db = sqlite3.connect(":memory:")
        try:
            existing = target.exists() and target.stat().st_size > 0
            raw_enc = target.read_bytes() if existing else None
            if existing:
                try:
                    db.deserialize(vault.decrypt(raw_enc))
                except InvalidToken:
                    raise StoreDamaged() from None
            elif safety.copies(target):
                raise StoreDamaged()  # Never start an empty memory over a lost one.
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA temp_store = MEMORY")
            db.create_function("lya_decrypt", 1, vault.decrypt_text)
            has_search = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='note_search' AND type='table'").fetchone())
            # Existing owner stores migrate only after an explicit, backed-up opt-in.
            use_search = (read_only or not existing or has_search
                          or os.environ.get("LYA_ENABLE_SEARCH_MIGRATION") == "1")
            _init_schema(db, use_search=use_search)
            if read_only:
                db.execute("PRAGMA query_only = ON")
            before = db.total_changes
            yield db
            if read_only:
                return
            db.commit()
            serialized = db.serialize()
            encrypted = vault.encrypt(serialized)
            safety.write(target, encrypted)
            safety.keep(target, raw_enc, encrypted, erased=erase and db.total_changes > before)
        finally:
            db.close()


def _init_schema(db: sqlite3.Connection, *, use_search: bool = True):
    """Initialize person-scoped database schemas."""
    db.execute('''CREATE TABLE IF NOT EXISTS recognition_preferences(
        owner_id TEXT PRIMARY KEY REFERENCES people(person_id), credential_digest TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))''')
    db.execute('''CREATE TABLE IF NOT EXISTS visitor_photo_preferences(
        owner_id TEXT PRIMARY KEY REFERENCES people(person_id), credential_digest TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))''')
    db.execute('''CREATE TABLE IF NOT EXISTS person_preferences(
        person_id TEXT PRIMARY KEY REFERENCES people(person_id),
        nickname_enc TEXT,
        greeting_enc TEXT,
        style_enc TEXT,
        updated_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS visitor_grants(
        person_id TEXT PRIMARY KEY REFERENCES people(person_id), owner_id TEXT NOT NULL REFERENCES people(person_id),
        credential_digest TEXT NOT NULL)''')
    db.executescript("""
        CREATE TABLE IF NOT EXISTS people (
            person_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'friend',
            created_at TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS face_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id TEXT NOT NULL REFERENCES people(person_id),
            embedding_enc TEXT NOT NULL,
            model_version TEXT NOT NULL,
            quality REAL NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS voice_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id TEXT NOT NULL REFERENCES people(person_id),
            embedding_enc TEXT NOT NULL,
            model_version TEXT NOT NULL,
            quality REAL NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admin_recovery (
            person_id TEXT PRIMARY KEY REFERENCES people(person_id),
            code_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            used_at TEXT
        );

        CREATE TABLE IF NOT EXISTS owner_passkeys (
            person_id TEXT PRIMARY KEY REFERENCES people(person_id),
            credential TEXT NOT NULL,
            user_handle TEXT NOT NULL,
            counter INTEGER NOT NULL,
            backup_eligible INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS owner_phone_gate (
            person_id TEXT PRIMARY KEY REFERENCES owner_passkeys(person_id),
            origin TEXT NOT NULL,
            phrase_verifier TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS owner_push (
            binding TEXT PRIMARY KEY,
            payload TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pending_faces (
            pending_id TEXT PRIMARY KEY,
            thumbnail_path TEXT,
            embedding_enc TEXT,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            sightings INTEGER NOT NULL DEFAULT 1,
            expires_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id TEXT NOT NULL REFERENCES people(person_id),
            kind TEXT NOT NULL,
            key_enc TEXT NOT NULL,
            value_enc TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'user',
            importance REAL NOT NULL DEFAULT 1.0,
            hits INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vault_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id TEXT NOT NULL REFERENCES people(person_id),
            label_enc TEXT NOT NULL,
            file_path_enc TEXT NOT NULL,
            sync_policy TEXT NOT NULL DEFAULT 'laptop_only',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time TEXT NOT NULL,
            action_type TEXT NOT NULL,
            outcome TEXT NOT NULL,
            person_id TEXT
        );
    """)

    # Additive migration: existing rows retain their previous, non-expiring policy.
    columns = {r[1] for r in db.execute("PRAGMA table_info(memories)")}
    for name, definition in (("retention", "TEXT NOT NULL DEFAULT 'permanent'"),
                             ("expires_at", "REAL"), ("revision", "INTEGER NOT NULL DEFAULT 1"),
                             ("project_id", "TEXT NOT NULL DEFAULT ''")):
        if name not in columns:
            db.execute(f"ALTER TABLE memories ADD COLUMN {name} {definition}")
    db.execute("""CREATE TABLE IF NOT EXISTS memory_links (
        src INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
        dst INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
        relation TEXT NOT NULL,
        PRIMARY KEY(src, dst, relation))""")
    # Facts the owner approved for one chat provider. The digest binds the exact sentence.
    db.execute("""CREATE TABLE IF NOT EXISTS chat_facts (
        note_id INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
        provider TEXT NOT NULL, digest TEXT NOT NULL, approved_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, person_id TEXT NOT NULL REFERENCES people(person_id),
        text_enc TEXT NOT NULL, due_at REAL NOT NULL, repeat TEXT NOT NULL DEFAULT '',
        private INTEGER NOT NULL DEFAULT 0 CHECK(private IN (0,1)), created_at REAL NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS memory_owner_expiry ON memories(person_id, expires_at)")
    db.execute("CREATE INDEX IF NOT EXISTS memory_owner_project ON memories(person_id, project_id, expires_at)")

    if not use_search:
        return

    had_search = db.execute("SELECT 1 FROM sqlite_master WHERE name='note_search' AND type='table'").fetchone()
    db.executescript("""
        CREATE VIRTUAL TABLE IF NOT EXISTS note_search USING fts5(
            label, value, person_id UNINDEXED, tokenize='unicode61');
        CREATE TRIGGER IF NOT EXISTS note_search_insert AFTER INSERT ON memories
        WHEN NEW.kind IN ('fact','preference','lesson','decision','private')
        BEGIN
            INSERT INTO note_search(rowid,label,value,person_id)
            VALUES(NEW.id,lya_decrypt(NEW.key_enc),lya_decrypt(NEW.value_enc),NEW.person_id);
        END;
        CREATE TRIGGER IF NOT EXISTS note_search_delete AFTER DELETE ON memories
        BEGIN
            DELETE FROM note_search WHERE rowid=OLD.id;
        END;
        CREATE TRIGGER IF NOT EXISTS note_search_update
        AFTER UPDATE OF person_id,kind,key_enc,value_enc ON memories
        BEGIN
            DELETE FROM note_search WHERE rowid=OLD.id;
            INSERT INTO note_search(rowid,label,value,person_id)
            SELECT NEW.id,lya_decrypt(NEW.key_enc),lya_decrypt(NEW.value_enc),NEW.person_id
            WHERE NEW.kind IN ('fact','preference','lesson','decision','private');
        END;
    """)
    if not had_search:
        for mid, person_id, key_enc, value_enc in db.execute("""
                SELECT id,person_id,key_enc,value_enc FROM memories
                WHERE kind IN ('fact','preference','lesson','decision','private')"""):
            try:
                label, value = vault.decrypt_text(key_enc), vault.decrypt_text(value_enc)
            except Exception:
                continue  # Legacy unreadable rows were already excluded by recall.
            db.execute("INSERT INTO note_search(rowid,label,value,person_id) VALUES (?,?,?,?)",
                       (mid, label, value, person_id))


# ---------------------------------------------------------- People / Profiles

def create_person(display_name: str, role: str = "friend", db_path: Path | None = None) -> str:
    """Create a new person profile and return person_id."""
    person_id = "p_" + secrets.token_urlsafe(12)
    now = datetime.datetime.now().isoformat()
    with store_connection(db_path) as db:
        db.execute(
            "INSERT INTO people (person_id, display_name, role, created_at, active) VALUES (?, ?, ?, ?, 1)",
            (person_id, display_name.strip(), role.strip().lower(), now),
        )
    record_audit("create_person", f"role={role}", person_id=person_id, db_path=db_path)
    return person_id


def get_person(person_id: str, db_path: Path | None = None) -> dict | None:
    """Fetch person record by ID."""
    with store_connection(db_path, read_only=True) as db:
        row = db.execute(
            "SELECT person_id, display_name, role, created_at, active FROM people WHERE person_id = ?",
            (person_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "person_id": row[0],
            "display_name": row[1],
            "role": row[2],
            "created_at": row[3],
            "active": bool(row[4]),
        }


def list_people(active_only: bool = True, db_path: Path | None = None) -> list[dict]:
    """List registered people."""
    with store_connection(db_path) as db:
        q = "SELECT person_id, display_name, role, created_at, active FROM people"
        if active_only:
            q += " WHERE active = 1"
        q += " ORDER BY created_at ASC"
        return [
            {
                "person_id": r[0],
                "display_name": r[1],
                "role": r[2],
                "created_at": r[3],
                "active": bool(r[4]),
            }
            for r in db.execute(q).fetchall()
        ]


def has_active_admin(db_path: Path | None = None) -> bool:
    """Return whether the store already has an active primary administrator."""
    with store_connection(db_path) as db:
        return db.execute(
            "SELECT 1 FROM people WHERE role = 'admin' AND active = 1 LIMIT 1"
        ).fetchone() is not None


def _device_only(db, person_id: str) -> bool:
    return bool(db.execute("""SELECT 1 FROM audit_events
        WHERE person_id=? AND action_type='primary_admin_registered'
          AND outcome='windows_device_only' LIMIT 1""", (person_id,)).fetchone())


def get_primary_admin(db_path: Path | None = None) -> dict | None:
    """Return the one active admin from the encrypted store, if present."""
    with store_connection(db_path, read_only=True) as db:
        rows = db.execute("SELECT person_id, display_name, role, created_at, active FROM people WHERE role='admin' AND active=1 LIMIT 2").fetchall()
        if len(rows) > 1:
            raise RuntimeError("Multiple active admin profiles require owner review.")
        row = rows[0] if rows else None
        device_only = bool(row and _device_only(db, row[0]))
    if row is None:
        return None
    return {"person_id": row[0], "display_name": row[1], "role": row[2],
            "created_at": row[3], "active": bool(row[4]), "device_only": device_only}


def find_unique_admin(display_name: str, db_path: Path | None = None) -> dict | None:
    """Return the unique active admin with this display name, if present."""
    wanted = display_name.strip().casefold()
    if not wanted:
        return None
    with store_connection(db_path, read_only=True) as db:
        rows = db.execute(
            "SELECT person_id, display_name, role, created_at, active FROM people "
            "WHERE role='admin' AND active=1"
        ).fetchall()
        matches = [row for row in rows if row[1].casefold() == wanted]
        if len(matches) > 1:
            raise RuntimeError("Multiple active admin profiles require owner review.")
        if not matches:
            return None
        row = matches[0]
        return {"person_id": row[0], "display_name": row[1], "role": row[2],
                "created_at": row[3], "active": bool(row[4]),
                "device_only": _device_only(db, row[0])}


def register_device_admin(display_name: str, db_path: Path | None = None) -> str:
    """Create the first admin after the caller verifies Windows Hello.

    No face/voice template or recovery credential is invented here. The desktop
    must accept only a fresh window-bound Windows verification before calling.
    """
    name = display_name.strip()
    if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
        raise ValueError("A display name of 1 to 80 printable characters is required.")
    person_id = "p_" + secrets.token_urlsafe(12)
    now = datetime.datetime.now().isoformat()
    with store_connection(db_path) as db:
        if db.execute("SELECT 1 FROM people WHERE role='admin' AND active=1").fetchone():
            raise PermissionError("An active primary administrator already exists.")
        db.execute("INSERT INTO people(person_id,display_name,role,created_at,active) VALUES(?,?,'admin',?,1)",
                   (person_id, name, now))
        db.execute("INSERT INTO audit_events(time,action_type,outcome,person_id) VALUES(?,?,?,?)",
                   (now, "primary_admin_registered", "windows_device_only", person_id))
    return person_id


# ---------------------------------------------------------- Face Templates

def get_owner_passkey(db_path: Path | None = None) -> dict | None:
    """Read the unique active owner and public credential; legacy owners stay locked."""
    with store_connection(db_path, read_only=True) as db:
        return owner_passkey_in(db)


def owner_passkey_in(db) -> dict | None:
    """Read the owner credential within an already open store transaction."""
    owners = db.execute("SELECT person_id,display_name FROM people WHERE role='admin' AND active=1 LIMIT 2").fetchall()
    if len(owners) > 1:
        raise PermissionError("Multiple owner profiles need a separate trusted migration.")
    if not owners:
        return None
    row = db.execute("SELECT credential,user_handle,counter,backup_eligible FROM owner_passkeys WHERE person_id=?",
                     (owners[0][0],)).fetchone()
    if row is None:
        raise PermissionError("Existing owner has no passkey. Trusted migration is required; nothing was replaced.")
    result = dict(person_id=owners[0][0], display_name=owners[0][1], credential=row[0],
                  user_handle=row[1], counter=row[2], backup_eligible=bool(row[3]))
    phone = db.execute("SELECT origin,phrase_verifier FROM owner_phone_gate WHERE person_id=?",
                       (owners[0][0],)).fetchone()
    if phone is not None:
        result.update(origin=phone[0], phrase_verifier=phone[1])
    return result


def register_passkey_owner(display_name, credential, user_handle, counter, backup_eligible, db_path=None,
                           *, phone_gate=None, phone_profiles=None, still_current=None):
    """Trusted WebAuthn adapter only: commit after a fresh UV signed assertion."""
    name = display_name.strip()
    if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
        raise ValueError("Use a printable owner name of 1 to 80 characters.")
    _validate_public_passkey(credential, user_handle, counter, backup_eligible)
    if phone_profiles is not None and phone_gate is None:
        raise PermissionError('Phone profiles require signed phone enrollment.')
    profiles = checked_owner_profiles(phone_profiles) if phone_profiles is not None else None
    person_id = 'p_' + secrets.token_urlsafe(12)
    now = datetime.datetime.now().isoformat()
    with store_connection(db_path) as db:
        if db.execute("SELECT 1 FROM people WHERE role='admin' AND active=1").fetchone():
            raise PermissionError("An owner already exists; registration cannot overwrite it.")
        db.execute("INSERT INTO people VALUES(?,?,'admin',?,1)", (person_id, name, now))
        db.execute("INSERT INTO owner_passkeys VALUES(?,?,?,?,?,?)",
                   (person_id, credential, user_handle, counter, int(backup_eligible), now))
        if phone_gate is not None:
            db.execute("INSERT INTO owner_phone_gate VALUES(?,?,?)", (person_id, *phone_gate))
        if profiles is not None:
            _write_owner_profiles(db, person_id, profiles, now, db_path)
        db.execute("INSERT INTO audit_events(time,action_type,outcome,person_id) VALUES(?,?,?,?)",
                   (now, 'primary_admin_registered', 'phone_passkey_uv', person_id))
        if still_current is not None:
            still_current()
    return person_id


def _validate_public_passkey(credential, user_handle, counter, backup_eligible):
    if (type(credential) is not str or not 1 <= len(credential) <= 12000
            or type(user_handle) is not str or not 1 <= len(user_handle) <= 128
            or type(counter) is not int or not 0 <= counter <= 0xffffffff
            or type(backup_eligible) is not bool):
        raise ValueError("Invalid public passkey record.")


def accept_passkey_assertion(expected, counter, backup_eligible, db_path=None):
    """CAS the verified credential/counter and recheck owner revocation atomically."""
    _validate_public_passkey(expected['credential'], expected['user_handle'], counter, backup_eligible)
    with store_connection(db_path) as db:
        owners = db.execute("SELECT person_id FROM people WHERE role='admin' AND active=1 LIMIT 2").fetchall()
        row = db.execute("SELECT credential,user_handle,counter,backup_eligible FROM owner_passkeys WHERE person_id=?",
                         (expected['person_id'],)).fetchone()
        phone = db.execute("SELECT origin,phrase_verifier FROM owner_phone_gate WHERE person_id=?",
                           (expected['person_id'],)).fetchone()
        expected_phone = (expected['origin'], expected['phrase_verifier']) if 'origin' in expected else None
        if (owners != [(expected['person_id'],)] or row is None
                or row != (expected['credential'], expected['user_handle'], expected['counter'], int(expected['backup_eligible']))
                or phone != expected_phone
                or backup_eligible != expected['backup_eligible']):
            raise PermissionError("Owner or credential changed during verification.")
        # Synced passkeys commonly use zero counters; fresh challenges still prevent replay.
        if (row[2] or counter) and counter <= row[2]:
            raise PermissionError("Passkey counter did not advance. Verify with a fresh credential.")
        db.execute("UPDATE owner_passkeys SET counter=? WHERE person_id=?", (counter, expected['person_id']))


def owner_profiles(session, db_path=None, *, expected_credential=None):
    """Read only the signed-in owner's supported secondary recognition profiles."""
    with store_connection(db_path, read_only=True) as db:
        _profile_owner(db, session, expected_credential)
        result = {}
        from security.owner_profiles import FACE_MODEL, VOICE_MODEL, checked_vector
        for kind, model in (('face', FACE_MODEL), ('voice', VOICE_MODEL)):
            rows = db.execute(f'SELECT embedding_enc,model_version FROM {kind}_templates WHERE person_id=?',
                              (session.person_id,)).fetchall()
            if rows and (len(rows) != 3 or any(row[1] != model for row in rows)):
                raise PermissionError('Existing recognition profiles need trusted review; nothing is replaced.')
            result[kind] = [checked_vector(json.loads(vault.decrypt_text(row[0])), model) for row in rows]
        if bool(result['face']) != bool(result['voice']):
            raise PermissionError('Incomplete recognition profiles need trusted review.')
        return result


def owner_profile_summary(session, db_path=None):
    """Owner-only metadata; never export credentials or recognition vectors."""
    from security.owner_profiles import FACE_MODEL, VOICE_MODEL
    with store_connection(db_path, read_only=True) as db:
        _profile_owner(db, session)
        result = {}
        for kind, model in (('face', FACE_MODEL), ('voice', VOICE_MODEL)):
            result[kind] = db.execute(f'SELECT COUNT(*) FROM {kind}_templates WHERE person_id=? AND model_version=?',
                                     (session.person_id, model)).fetchone()[0]
        result['consent'] = db.execute("SELECT MAX(time) FROM audit_events WHERE person_id=? AND action_type='owner_profile_consent' AND outcome='local_face_voice_v1'",
                                      (session.person_id,)).fetchone()[0]
        result['memories'] = db.execute('SELECT COUNT(*) FROM memories WHERE person_id=?', (session.person_id,)).fetchone()[0]
        return result


def _profile_owner(db, session, expected=None):
    from security.policy import Session
    import math
    if (type(session) is not Session or session.role != 'admin' or not session.id or not session.person_id
            or not math.isfinite(session.verified_until) or session.verified_until <= time.time()):
        raise PermissionError('Fresh phone verification required for owner profiles.')
    owners = db.execute("SELECT person_id FROM people WHERE role='admin' AND active=1 LIMIT 2").fetchall()
    row = db.execute('SELECT credential FROM owner_passkeys WHERE person_id=?', (session.person_id,)).fetchone()
    if owners != [(session.person_id,)] or row is None or (expected is not None and row[0] != expected):
        raise PermissionError('The verified owner changed. Nothing was saved.')
    return row[0]


def checked_owner_profiles(profiles):
    from security.owner_profiles import FACE_MODEL, VOICE_MODEL, checked_vector, matches
    if type(profiles) is not dict or set(profiles) != {'face', 'voice'}:
        raise ValueError('Both owner recognition profiles are required.')
    checked = {}
    for kind, model in (('face', FACE_MODEL), ('voice', VOICE_MODEL)):
        samples = profiles[kind]
        if type(samples) is not list or len(samples) != 3:
            raise ValueError('Three usable samples of each profile are required.')
        checked[kind] = [checked_vector(v, model) for v in samples]
        if not all(matches(v, [checked[kind][0]], model) for v in checked[kind][1:]):
            raise ValueError('Recognition samples are inconsistent. Nothing was saved.')
    return checked


def _write_owner_profiles(db, person_id, checked, now, db_path):
    from security.owner_profiles import FACE_MODEL, VOICE_MODEL
    target = Path(db_path) if db_path is not None else get_data_dir()/'lya.db.enc'
    if target.parent.is_symlink() or target.parent.is_junction():
        raise PermissionError('Owner profile directory cannot be a link.')
    from tools.retire_legacy_owner import protect_directory
    protect_directory(target.parent)
    for kind, model in (('face', FACE_MODEL), ('voice', VOICE_MODEL)):
        db.executemany(f'INSERT INTO {kind}_templates(person_id,embedding_enc,model_version,quality,created_at) VALUES(?,?,?,?,?)',
            [(person_id, vault.encrypt_text(json.dumps(v)), model, 1.0, now) for v in checked[kind]])
    db.execute('INSERT INTO audit_events(time,action_type,outcome,person_id) VALUES(?,?,?,?)',
               (now, 'owner_profile_consent', 'local_face_voice_v1', person_id))


def save_owner_profiles(session, expected_credential, profiles, *, consent=False, db_path=None, startup_recognition=False):
    """Trusted native enrollment only: atomic face+voice save after explicit review."""
    if consent is not True or type(expected_credential) is not str or type(profiles) is not dict or set(profiles) != {'face', 'voice'}:
        raise PermissionError('Explicit profile consent and signed owner binding required.')
    if type(startup_recognition) is not bool:
        raise ValueError('Explicit startup recognition consent required.')
    checked = checked_owner_profiles(profiles)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with store_connection(db_path) as db:
        _profile_owner(db, session, expected_credential)

        if startup_recognition:
            from storage.visitors import enable_in_transaction
            enable_in_transaction(db,session.person_id,expected_credential)
        for kind in checked:
            if db.execute(f'SELECT 1 FROM {kind}_templates WHERE person_id=?', (session.person_id,)).fetchone():
                raise PermissionError('Owner recognition profiles cannot be overwritten by registration.')
        _write_owner_profiles(db, session.person_id, checked, now, db_path)
        _profile_owner(db, session, expected_credential)


def add_face_template(
    person_id: str,
    embedding: list[float] | object,
    model_version: str = "arcface-512d",
    quality: float = 1.0,
    db_path: Path | None = None,
) -> int:
    """Save an encrypted biometric face template for a registered person."""
    if not person_id:
        raise ValueError("Cannot save face template without person_id.")
    if hasattr(embedding, "tolist"):
        emb_list = embedding.tolist()
    else:
        emb_list = list(embedding)
    now = datetime.datetime.now().isoformat()
    emb_enc = vault.encrypt_text(json.dumps(emb_list))

    with store_connection(db_path) as db:
        person = db.execute("SELECT active FROM people WHERE person_id = ?", (person_id,)).fetchone()
        if not person or not person[0]:
            raise PermissionError(f"Active person profile not found for ID: {person_id}")
        cur = db.execute(
            """INSERT INTO face_templates (person_id, embedding_enc, model_version, quality, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (person_id, emb_enc, model_version, float(quality), now),
        )
        template_id = cur.lastrowid
    record_audit("face_template_add", f"model={model_version}", person_id=person_id, db_path=db_path)
    return template_id


def list_face_templates(
    person_id: str | None = None,
    db_path: Path | None = None,
) -> list[dict]:
    """Retrieve decrypted face templates, optionally filtered by person_id."""
    with store_connection(db_path) as db:
        q = """SELECT t.id, t.person_id, t.embedding_enc, t.model_version, t.quality, t.created_at, p.display_name, p.role
               FROM face_templates t
               JOIN people p ON t.person_id = p.person_id
               WHERE p.active = 1"""
        args = []
        if person_id:
            q += " AND t.person_id = ?"
            args.append(person_id)
        q += " ORDER BY t.id ASC"

        results = []
        for tid, pid, emb_enc, model_ver, qual, created, dname, role in db.execute(q, args).fetchall():
            try:
                emb = json.loads(vault.decrypt_text(emb_enc))
            except Exception:
                continue
            results.append({
                "template_id": tid,
                "person_id": pid,
                "display_name": dname,
                "role": role,
                "embedding": emb,
                "model_version": model_ver,
                "quality": qual,
                "created_at": created,
            })
        return results


def remove_face_templates(person_id: str, db_path: Path | None = None) -> int:
    """Remove all face templates for the specified person_id."""
    if not person_id:
        return 0
    with store_connection(db_path, erase=True) as db:
        cur = db.execute("DELETE FROM face_templates WHERE person_id = ?", (person_id,))
        count = cur.rowcount
    if count:
        record_audit("face_templates_removed", f"count={count}", person_id=person_id, db_path=db_path)
    return count


def register_primary_admin(
    display_name: str,
    face_embeddings: list,
    voice_embeddings: list,
    recovery_code: str,
    face_model_version: str = "arcface-512d",
    voice_model_version: str = "resemblyzer-256d",
    db_path: Path | None = None,
) -> str:
    """Atomically create the first admin and encrypted biometric templates.

    The caller must perform consent, trusted-device proof, liveness, quality,
    and sample-consistency checks before calling this storage boundary. Raw
    camera frames and audio are intentionally not accepted here.
    """
    name = display_name.strip()
    if not name:
        raise ValueError("Admin display name is required.")
    if len(name) > 80:
        raise ValueError("Admin display name is too long.")
    if len(face_embeddings) < 3 or len(voice_embeddings) < 3:
        raise ValueError("Three face and three voice templates are required.")
    if not recovery_code:
        raise ValueError("A recovery code is required.")

    def encrypted_vectors(vectors):
        result = []
        for vector in vectors:
            values = vector.tolist() if hasattr(vector, "tolist") else list(vector)
            result.append(vault.encrypt_text(json.dumps(values)))
        return result

    face_tokens = encrypted_vectors(face_embeddings)
    voice_tokens = encrypted_vectors(voice_embeddings)
    recovery_hash = hashlib.sha256(recovery_code.encode("utf-8")).hexdigest()
    person_id = "p_" + secrets.token_urlsafe(12)
    now = datetime.datetime.now().isoformat()

    with store_connection(db_path) as db:
        existing = db.execute(
            "SELECT 1 FROM people WHERE role = 'admin' AND active = 1 LIMIT 1"
        ).fetchone()
        if existing:
            raise PermissionError("An active primary administrator already exists.")
        db.execute(
            "INSERT INTO people (person_id, display_name, role, created_at, active) VALUES (?, ?, 'admin', ?, 1)",
            (person_id, name, now),
        )
        db.executemany(
            """INSERT INTO face_templates
               (person_id, embedding_enc, model_version, quality, created_at)
               VALUES (?, ?, ?, 1.0, ?)""",
            [(person_id, token, face_model_version, now) for token in face_tokens],
        )
        db.executemany(
            """INSERT INTO voice_templates
               (person_id, embedding_enc, model_version, quality, created_at)
               VALUES (?, ?, ?, 1.0, ?)""",
            [(person_id, token, voice_model_version, now) for token in voice_tokens],
        )
        db.execute(
            "INSERT INTO admin_recovery (person_id, code_hash, created_at, used_at) VALUES (?, ?, ?, NULL)",
            (person_id, recovery_hash, now),
        )
        db.execute(
            "INSERT INTO audit_events (time, action_type, outcome, person_id) VALUES (?, ?, ?, ?)",
            (now, "primary_admin_registered", "local_templates_saved", person_id),
        )
    return person_id


def list_voice_templates(
    person_id: str | None = None,
    db_path: Path | None = None,
) -> list[dict]:
    """Retrieve decrypted voice templates for active people."""
    with store_connection(db_path) as db:
        q = """SELECT t.id, t.person_id, t.embedding_enc, t.model_version,
                      t.quality, t.created_at, p.display_name, p.role
               FROM voice_templates t
               JOIN people p ON t.person_id = p.person_id
               WHERE p.active = 1"""
        args = []
        if person_id:
            q += " AND t.person_id = ?"
            args.append(person_id)
        q += " ORDER BY t.id ASC"
        results = []
        for tid, pid, token, model, quality, created, name, role in db.execute(q, args):
            try:
                embedding = json.loads(vault.decrypt_text(token))
            except Exception:
                continue
            results.append({
                "template_id": tid,
                "person_id": pid,
                "display_name": name,
                "role": role,
                "embedding": embedding,
                "model_version": model,
                "quality": quality,
                "created_at": created,
            })
        return results


# ---------------------------------------------------------- Person-Scoped Memory

def remember(
    person_id: str,
    key: str,
    value: str,
    kind: str = "fact",
    importance: float = 1.0,
    source: str = "user",
    db_path: Path | None = None,
) -> int:
    """Save an encrypted memory scoped strictly to person_id."""
    if not person_id:
        raise ValueError("Cannot save memory without a valid person_id.")
    now = datetime.datetime.now().isoformat()
    key_enc = vault.encrypt_text(key.strip())
    val_enc = vault.encrypt_text(value.strip())

    with store_connection(db_path) as db:
        # Verify person exists
        person = db.execute("SELECT active FROM people WHERE person_id = ?", (person_id,)).fetchone()
        if not person or not person[0]:
            raise PermissionError(f"Active person profile not found for ID: {person_id}")

        cur = db.execute(
            """INSERT INTO memories
               (person_id, kind, key_enc, value_enc, source, importance, hits, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
            (person_id, kind, key_enc, val_enc, source, importance, now, now),
        )
        mem_id = cur.lastrowid
    record_audit("memory_write", f"kind={kind}", person_id=person_id, db_path=db_path)
    return mem_id


def recall(
    person_id: str,
    query: str | None = None,
    kind: str | None = None,
    limit: int = 20,
    db_path: Path | None = None,
    context_only: bool = False,
    now: float | None = None,
    project_id: str = "",
) -> list[dict]:
    """Recall memories scoped to a person and project; empty project is legacy memory."""
    project_id = normalize_project_id(project_id)
    if not person_id:
        return []
    with store_connection(db_path, read_only=True) as db:
        now = time.time() if now is None else now
        q = "SELECT id, kind, key_enc, value_enc, source, importance, hits, created_at, retention, expires_at, revision FROM memories WHERE person_id = ? AND project_id = ? AND (expires_at IS NULL OR expires_at > ?) AND EXISTS (SELECT 1 FROM people WHERE person_id = memories.person_id AND active = 1)"
        args: list = [person_id, project_id, now]
        if context_only:
            q += " AND kind IN ('fact', 'preference', 'lesson', 'decision', 'private')"
        if kind:
            q += " AND kind = ?"
            args.append(kind)
        q += " ORDER BY importance DESC, hits DESC, id DESC"

        results = []
        for mid, mkind, k_enc, v_enc, src, imp, hits, created, retention, expiry, revision in db.execute(q, args):
            try:
                k = vault.decrypt_text(k_enc)
                v = vault.decrypt_text(v_enc)
            except Exception:
                continue

            if query:
                q_low = query.lower()
                if q_low not in k.lower() and q_low not in v.lower():
                    continue

            results.append({
                "id": mid,
                "person_id": person_id,
                "kind": mkind,
                "key": k,
                "value": v,
                "source": src,
                "importance": imp,
                "hits": hits,
                "created_at": created,
                "retention": retention,
                "expires_at": expiry,
                "revision": revision,
            })
            if len(results) >= limit:
                break
        return results


def forget(person_id: str, exact_key: str, db_path: Path | None = None, *, project_id: str = "") -> int:
    """Delete matching labels only within the specified person and project."""
    project_id = normalize_project_id(project_id)
    if not person_id:
        return 0
    deleted_count = 0
    with store_connection(db_path, erase=True) as db:
        rows = db.execute("SELECT id, key_enc FROM memories WHERE person_id = ? AND project_id = ?", (person_id, project_id)).fetchall()
        for mid, k_enc in rows:
            try:
                k = vault.decrypt_text(k_enc)
                if k.strip().lower() == exact_key.strip().lower():
                    db.execute("DELETE FROM memories WHERE id = ?", (mid,))
                    deleted_count += 1
            except Exception:
                continue
    if deleted_count:
        record_audit("memory_forget", f"deleted={deleted_count}", person_id=person_id, db_path=db_path)
    return deleted_count


# ---------------------------------------------------------- Pending Faces (7-day Expiry)

def _pending_photo_dir(db_path: Path | None = None) -> Path:
    target = Path(db_path) if db_path is not None else get_data_dir() / "lya.db.enc"
    directory = target.parent / "faces"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _pending_photo_path(path: str | None, db_path: Path | None = None) -> Path | None:
    """Return a photo path only when it stays inside this store's faces folder."""
    if not path:
        return None
    candidate = Path(path)
    directory = _pending_photo_dir(db_path).resolve()
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    return resolved if resolved.parent == directory else None


def _write_pending_photo(pending_id: str, photo: bytes, db_path: Path | None = None) -> str:
    if (type(photo) is not bytes or not 32 <= len(photo) <= 400_000
            or not photo.startswith(b'\xff\xd8') or not photo.endswith(b'\xff\xd9')):
        raise ValueError('Unknown visitor photo must be a bounded JPEG.')
    target = _pending_photo_dir(db_path) / f'{pending_id}.jpg.lya'
    temporary = target.with_name(target.name + f'.tmp.{secrets.token_hex(4)}')
    try:
        with open(temporary, 'xb') as output:
            output.write(vault.encrypt(photo))
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target)


def _delete_pending_photo(path: str | None, db_path: Path | None = None):
    target = _pending_photo_path(path, db_path)
    if target is not None:
        try:
            vault.secure_delete(str(target))
        except OSError:
            pass

def record_pending_face(
    thumbnail_path: str | None = None,
    embedding: object = None,
    expires_days: int = 7,
    db_path: Path | None = None,
    embedding_bytes: object = None,
    photo_bytes: bytes | None = None,
) -> str:
    """Record an unknown face observation; any photo is encrypted before disk write."""
    if type(expires_days) is not int or expires_days > 30:
        raise ValueError('Pending face retention must be at most 30 days.')
    now_dt = datetime.datetime.now()
    now_iso = now_dt.isoformat()
    expiry_iso = (now_dt + datetime.timedelta(days=expires_days)).isoformat()
    pending_id = "face_" + secrets.token_urlsafe(8)
    raw_emb = embedding if embedding is not None else embedding_bytes
    emb_enc = None
    if raw_emb is not None:
        if isinstance(raw_emb, bytes):
            if len(raw_emb) % 4 == 0 and len(raw_emb) >= 128:
                import numpy as np
                emb_list = np.frombuffer(raw_emb, dtype=np.float32).tolist()
            else:
                emb_list = list(raw_emb)
        elif hasattr(raw_emb, "tolist"):
            emb_list = raw_emb.tolist()
        else:
            emb_list = list(raw_emb)
        emb_enc = vault.encrypt_text(json.dumps(emb_list))

    stored_photo = None
    expired_photos = []
    try:
        if photo_bytes is not None:
            stored_photo = _write_pending_photo(pending_id, photo_bytes, db_path)
        with store_connection(db_path) as db:
            # Cleanup expired rows and their encrypted photo files on every write.
            expired_photos = [row[0] for row in db.execute(
                "SELECT thumbnail_path FROM pending_faces WHERE expires_at <= ?", (now_iso,)
            ).fetchall()]
            db.execute("DELETE FROM pending_faces WHERE expires_at <= ?", (now_iso,))
            db.execute(
                """INSERT INTO pending_faces
                   (pending_id, thumbnail_path, embedding_enc, first_seen, last_seen, sightings, expires_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)""",
                (pending_id, stored_photo or thumbnail_path, emb_enc, now_iso, now_iso, expiry_iso),
            )
    except Exception:
        _delete_pending_photo(stored_photo, db_path)
        raise
    for path in expired_photos:
        _delete_pending_photo(path, db_path)
    record_audit("pending_face_captured", "unknown_visitor", db_path=db_path)
    return pending_id


def list_pending_faces(db_path: Path | None = None) -> list[dict]:
    """List pending visitor faces that have not yet expired."""
    now_iso = datetime.datetime.now().isoformat()
    expired_photos = []
    with store_connection(db_path) as db:
        expired_photos = [row[0] for row in db.execute(
            "SELECT thumbnail_path FROM pending_faces WHERE expires_at <= ?", (now_iso,)
        ).fetchall()]
        db.execute("DELETE FROM pending_faces WHERE expires_at <= ?", (now_iso,))
        rows = db.execute(
            "SELECT pending_id, thumbnail_path, first_seen, last_seen, sightings, expires_at FROM pending_faces ORDER BY last_seen DESC"
        ).fetchall()
        result = [
            {
                "pending_id": r[0],
                "photo_available": _pending_photo_path(r[1], db_path) is not None,
                "first_seen": r[2],
                "last_seen": r[3],
                "sightings": r[4],
                "expires_at": r[5],
            }
            for r in rows
        ]
    for path in expired_photos:
        _delete_pending_photo(path, db_path)
    return result


def pending_face_photo(pending_id: str, db_path: Path | None = None) -> bytes | None:
    """Decrypt one pending thumbnail into RAM; callers must enforce owner review."""
    if type(pending_id) is not str or not pending_id:
        return None
    with store_connection(db_path, read_only=True) as db:
        row = db.execute(
            "SELECT thumbnail_path, expires_at FROM pending_faces WHERE pending_id = ?",
            (pending_id,),
        ).fetchone()
    if not row or row[1] <= datetime.datetime.now().isoformat():
        return None
    target = _pending_photo_path(row[0], db_path)
    if target is None or not target.is_file():
        return None
    try:
        data = vault.decrypt(target.read_bytes())
    except Exception:
        return None
    return data if (32 <= len(data) <= 400_000 and data.startswith(b'\xff\xd8')
                    and data.endswith(b'\xff\xd9')) else None


def delete_pending_face(pending_id: str, db_path: Path | None = None) -> bool:
    """Delete one pending face and its encrypted photo."""
    if type(pending_id) is not str or not pending_id:
        return False
    path = None
    with store_connection(db_path, erase=True) as db:
        row = db.execute("SELECT thumbnail_path FROM pending_faces WHERE pending_id = ?", (pending_id,)).fetchone()
        if not row:
            return False
        path = row[0]
        db.execute("DELETE FROM pending_faces WHERE pending_id = ?", (pending_id,))
    _delete_pending_photo(path, db_path)
    record_audit('pending_face_deleted', 'owner_review', db_path=db_path)
    return True


def promote_pending_face(
    pending_id: str,
    display_name: str,
    role: str = "friend",
    db_path: Path | None = None,
) -> str:
    """Admin tags a pending face, creating a verified person and template."""
    with store_connection(db_path) as db:
        face = db.execute(
            "SELECT embedding_enc FROM pending_faces WHERE pending_id = ? AND expires_at > ?",
            (pending_id, datetime.datetime.now().isoformat()),
        ).fetchone()
        if not face:
            raise KeyError(f"Pending face {pending_id} not found or expired.")
        emb_enc = face[0]

        person_id = "p_" + secrets.token_urlsafe(12)
        now = datetime.datetime.now().isoformat()
        db.execute(
            "INSERT INTO people (person_id, display_name, role, created_at, active) VALUES (?, ?, ?, ?, 1)",
            (person_id, display_name.strip(), role.strip().lower(), now),
        )
        if emb_enc:
            db.execute(
                """INSERT INTO face_templates
                   (person_id, embedding_enc, model_version, quality, created_at)
                   VALUES (?, ?, 'insightface-buffalo_l', 1.0, ?)""",
                (person_id, emb_enc, now),
            )
        db.execute("DELETE FROM pending_faces WHERE pending_id = ?", (pending_id,))

    record_audit("promote_face", f"name={display_name}, role={role}", person_id=person_id, db_path=db_path)
    return person_id


# ---------------------------------------------------------- Audit Log (Safe, Privacy Preserving)

def record_audit(action_type: str, outcome: str, person_id: str | None = None, db_path: Path | None = None):
    """Record an audit event. NEVER accepts passwords, secrets, transcripts, or images."""
    now = datetime.datetime.now().isoformat()
    try:
        with store_connection(db_path) as db:
            db.execute(
                "INSERT INTO audit_events (time, action_type, outcome, person_id) VALUES (?, ?, ?, ?)",
                (now, str(action_type)[:64], str(outcome)[:128], person_id),
            )
    except Exception:
        # Audit failures must not crash caller
        pass


def list_audit_events(limit: int = 50, db_path: Path | None = None) -> list[dict]:
    """Retrieve audit records."""
    with store_connection(db_path) as db:
        rows = db.execute(
            "SELECT id, time, action_type, outcome, person_id FROM audit_events ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "id": r[0],
                "time": r[1],
                "action_type": r[2],
                "outcome": r[3],
                "person_id": r[4],
            }
            for r in rows
        ]
