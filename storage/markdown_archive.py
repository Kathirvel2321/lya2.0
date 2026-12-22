"""Offline synthetic archive for a small, explicit selection of Markdown notes."""
from __future__ import annotations

import base64
import binascii
import json
import re
import unicodedata
from cryptography.fernet import Fernet, InvalidToken

MAGIC = b"MDARCHv1"
SCHEMA_VERSION = "1"
SCHEMA_PURPOSE = "synthetic-markdown-archive"
_MAX_FILES = 24
MAX_FILE_BYTES = 65536
MAX_ARCHIVE_BYTES = 3 * 1024 * 1024
_MAX_PATH_CHARS = 200
_ROOTS = frozenset({"Projects", "Decisions", "Known Fixes"})
_WIN_BAD = frozenset('<>:"/\\|?*')
_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"})
_DEV_NUM_RE = re.compile(r"^(?:COM|LPT)[1-9\u00b9\u00b2\u00b3]$")
_SHORT_RE = re.compile(r"~[0-9]+")


def _validate_key(key: bytes) -> Fernet:
    if type(key) is not bytes or len(key) != 44:
        raise ValueError("Invalid key")
    try:
        raw = base64.urlsafe_b64decode(key)
        if len(raw) != 32 or base64.urlsafe_b64encode(raw) != key:
            raise ValueError("Invalid key")
        return Fernet(key)
    except (binascii.Error, ValueError, TypeError):
        raise ValueError("Invalid key") from None


def _validate_content(data: bytes) -> None:
    if type(data) is not bytes or len(data) > MAX_FILE_BYTES or b"\x00" in data:
        raise ValueError("Invalid content")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("Invalid content") from None


def _bad_char(ch: str) -> bool:
    cat = unicodedata.category(ch)
    return ch in _WIN_BAD or cat[0] == "C" or cat in ("Zl", "Zp")


def _validate_path(raw: str) -> str:
    if type(raw) is not str or len(raw) > _MAX_PATH_CHARS:
        raise ValueError("Invalid path")
    p = unicodedata.normalize("NFC", raw)
    if p != raw:
        raise ValueError("Invalid path")
    parts = p.split("/")
    if not (2 <= len(parts) <= 6) or parts[0] not in _ROOTS or not parts[-1].endswith(".md"):
        raise ValueError("Invalid path")
    for comp in parts:
        if not comp or comp != comp.strip() or comp.startswith(".") or comp.endswith("."):
            raise ValueError("Invalid path")
        if any(_bad_char(ch) for ch in comp) or _SHORT_RE.search(comp):
            raise ValueError("Invalid path")
        stem = comp.split(".", 1)[0].rstrip(" .").upper()
        if stem in _DEVICES or _DEV_NUM_RE.match(stem):
            raise ValueError("Invalid path")
    return p


def canonical_names(paths: tuple[str, ...]) -> tuple[str, ...]:
    if type(paths) is not tuple or not 1 <= len(paths) <= _MAX_FILES:
        raise ValueError("Invalid paths")
    seen_dirs: dict[tuple[str, ...], tuple[str, ...]] = {}
    seen_files: set[tuple[str, ...]] = set()
    validated: list[str] = []
    for raw in paths:
        p = _validate_path(raw)
        parts = tuple(p.split("/"))
        cf = tuple(part.casefold() for part in parts)
        for i in range(1, len(parts)):
            anc_cf, anc_exact = cf[:i], parts[:i]
            if anc_cf in seen_files:
                raise ValueError("Invalid path")
            prev = seen_dirs.get(anc_cf)
            if prev is not None and prev != anc_exact:
                raise ValueError("Invalid path")
            seen_dirs[anc_cf] = anc_exact
        if cf in seen_files or cf in seen_dirs:
            raise ValueError("Invalid path")
        seen_files.add(cf)
        validated.append(p)
    return tuple(sorted(validated))


def _no_dups(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("Invalid archive")
        out[k] = v
    return out


def _payload(files: dict[str, bytes]) -> bytes:
    encoded = {}
    for name in canonical_names(tuple(files)):
        raw = files[name]
        _validate_content(raw)
        encoded[name] = base64.b64encode(raw).decode("ascii")
    return json.dumps(
        {"files": encoded, "purpose": SCHEMA_PURPOSE, "version": SCHEMA_VERSION},
        ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True,
    ).encode("utf-8")


def seal(files: dict[str, bytes], key: bytes, *, synthetic_only: bool = False) -> bytes:
    if synthetic_only is not True:
        raise PermissionError("Synthetic-only mode required")
    fernet = _validate_key(key)
    if type(files) is not dict:
        raise ValueError("Invalid files")
    payload = _payload(files)
    blob = MAGIC + fernet.encrypt(payload)
    if len(blob) > MAX_ARCHIVE_BYTES:
        raise ValueError("Archive too large")
    return blob


def unseal(blob: bytes, key: bytes, *, synthetic_only: bool = False) -> dict[str, bytes]:
    if synthetic_only is not True:
        raise PermissionError("Synthetic-only mode required")
    fernet = _validate_key(key)
    if type(blob) is not bytes or len(blob) > MAX_ARCHIVE_BYTES or not blob.startswith(MAGIC):
        raise ValueError("Invalid archive")
    token = blob[len(MAGIC):]
    if not token:
        raise ValueError("Invalid archive")
    try:
        raw_tok = base64.urlsafe_b64decode(token)
        if base64.urlsafe_b64encode(raw_tok) != token:
            raise ValueError("Invalid archive")
        plaintext = fernet.decrypt(token)
        obj = json.loads(plaintext.decode("utf-8"), object_pairs_hook=_no_dups)
    except (InvalidToken, ValueError, RecursionError):
        raise ValueError("Invalid archive") from None
    if type(obj) is not dict or type(obj.get("files")) is not dict:
        raise ValueError("Invalid archive")
    out = {}
    for name in canonical_names(tuple(obj["files"])):
        value = obj["files"][name]
        if type(value) is not str or len(value) > 4 * ((MAX_FILE_BYTES + 2) // 3):
            raise ValueError("Invalid archive")
        try:
            out[name] = base64.b64decode(value, validate=True)
        except ValueError:
            raise ValueError("Invalid archive") from None
    # Re-encoding binds the exact field set, purpose, version and base64 spelling.
    if plaintext != _payload(out):
        raise ValueError("Invalid archive")
    return out
