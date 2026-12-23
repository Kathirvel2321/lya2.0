"""Explicit permissions. Model output and device tokens are never authority."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    role: str = "stranger"
    person: str = "guest"
    id: str = ""
    person_id: str | None = None
    verified_until: float = 0.0
    owner_binding: str = ""


# Notification sessions live in one desktop process and are dropped on close/lock.
PROCESS_SESSION_END = 253402300799.0


PUBLIC = frozenset({"chat", "help", "time", "ui", "theme_preview", "stop"})
TRUSTED = frozenset({"open_app", "volume", "device_status"})
OWNER = frozenset({"files", "theme_apply", "memory_read", "memory_write",
                   "memory_forget", "memory_share", "learn", "reminders", "screenshot",
                   "vault", "save_nvidia_api_key", "save_named_secret", "skill_draft", "council", "memory_backup", "memory_restore", "tasks", "mobile_connect"})


def owner_passphrase_required(action, parameters):
    return (action in {'memory_forget', 'memory_backup', 'memory_restore', 'vault',
                       'screenshot', 'mobile_connect'}
            or action == 'memory_write' and parameters.lstrip().casefold().startswith(
                ('public archive ', 'shared memory')))


def allowed(session, action, phone_approved=False):
    if action == 'camera_view':
        return session.role == 'admin'  # Brain authorization also verifies expiry and the protected identity record.
    if action in PUBLIC:
        return True
    if action in TRUSTED:
        return session.role in {"admin", "friend", "secondary"}
    if action in OWNER:
        return session.role == "admin" and phone_approved
    return False  # new capabilities must deliberately join the policy


def require(session, action, phone_approved=False):
    if not allowed(session, action, phone_approved):
        raise PermissionError("This action requires an authorized session and, for private work, phone approval.")
