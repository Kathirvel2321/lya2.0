from __future__ import annotations

from itertools import islice
import hashlib
import os
from pathlib import Path
import stat

MAX_FILE_SIZE = 16 * 1024 * 1024
_CHUNK_SIZE = 65536

_OBJECT_FILES = ("live.sqlite", "backup.enc", "checkpoint.enc")
_PUBLICATION_FILES = ("trust.enc",)
_PACK_FILES = ("backup.enc", "checkpoint.enc", "keys.enc")

_DIR_KEYS = frozenset({"object", "publication", "publication/pack"})
_FILE_KEYS = frozenset({
    *(f"object/{name}" for name in _OBJECT_FILES),
    *(f"publication/{name}" for name in _PUBLICATION_FILES),
    *(f"publication/pack/{name}" for name in _PACK_FILES),
})
_ALL_KEYS = _DIR_KEYS | _FILE_KEYS
_HEX_CHARS = frozenset("0123456789abcdef")


def _is_reparse_or_symlink(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if reparse_attr and (getattr(st, "st_file_attributes", 0) & reparse_attr):
        return True
    if getattr(st, "st_reparse_tag", 0):
        return True
    return False


def _is_plain_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _file_identity(st: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        st.st_dev,
        st.st_ino,
        st.st_size,
        st.st_mtime_ns,
        getattr(st, "st_ctime_ns", 0),
    )


def _normalize_root_dir(path: Path, label: str) -> Path:
    if not isinstance(path, Path):
        raise TypeError(f"{label} must be a pathlib.Path")
    if not path.parts or ".." in path.parts or (path.drive and not path.root):
        raise ValueError(f"invalid {label} path")
    return path if path.is_absolute() else Path.cwd() / path


def _check_ancestors(abs_path: Path, label: str) -> None:
    parts = abs_path.parts
    current = Path(parts[0])
    for index in range(len(parts) - 1):
        if index > 0:
            current = current / parts[index]
        try:
            st = os.lstat(current)
        except OSError as exc:
            raise ValueError(f"inaccessible ancestor for {label}") from exc
        if _is_reparse_or_symlink(st) or not stat.S_ISDIR(st.st_mode):
            raise ValueError(f"unsafe ancestor for {label}")


def _validate_expected(expected: object) -> dict[str, list[int | str]]:
    if type(expected) is not dict:
        raise ValueError("expected manifest must be a mapping")
    keys = set(expected.keys())
    extra = keys - _ALL_KEYS
    if extra:
        raise ValueError("Unexpected manifest key.")
    if keys != _ALL_KEYS:
        missing = sorted(_ALL_KEYS - keys)
        raise ValueError(f"incomplete expected manifest: {missing[0]}")
    validated: dict[str, list[int | str]] = {}
    for key in _ALL_KEYS:
        val = expected[key]
        if not isinstance(val, list):
            raise ValueError(f"invalid manifest entry type: {key}")
        if key in _DIR_KEYS:
            if len(val) != 2 or not all(_is_plain_int(x) for x in val):
                raise ValueError(f"invalid directory manifest entry: {key}")
            validated[key] = [val[0], val[1]]
        else:
            if (
                len(val) != 4
                or not all(_is_plain_int(x) for x in val[:3])
                or not (0 < val[2] <= MAX_FILE_SIZE)
                or not isinstance(val[3], str)
                or len(val[3]) != 64
                or any(ch not in _HEX_CHARS for ch in val[3])
            ):
                raise ValueError(f"invalid file manifest entry: {key}")
            validated[key] = [val[0], val[1], val[2], val[3]]
    return validated


def _inspect_directory(
    dir_path: Path,
    logical_name: str,
    allowed_entries: tuple[str, ...],
    expected_entry: list[int | str] | None,
) -> tuple[list[int], int] | None:
    try:
        st_before = os.lstat(dir_path)
    except FileNotFoundError:
        if expected_entry is None:
            raise ValueError(f"missing directory: {logical_name}") from None
        return None
    except OSError as exc:
        raise ValueError(f"unreadable directory: {logical_name}") from exc

    if not st_before.st_ino or _is_reparse_or_symlink(st_before) or not stat.S_ISDIR(st_before.st_mode):
        raise ValueError(f"invalid directory type: {logical_name}")

    meta = [st_before.st_dev, st_before.st_ino]
    if expected_entry is not None and meta != expected_entry:
        raise ValueError(f"directory changed: {logical_name}")

    allowed_set = set(allowed_entries)
    try:
        with os.scandir(dir_path) as it:
            present = {entry.name for entry in islice(it, len(allowed_set) + 1)}
    except OSError as exc:
        raise ValueError(f"cannot scan directory: {logical_name}") from exc

    extra = present - allowed_set
    if extra:
        raise ValueError(f"unexpected entry in {logical_name}")
    if expected_entry is None:
        missing = allowed_set - present
        if missing:
            raise ValueError(f"missing entry in {logical_name}: {sorted(missing)[0]}")

    return meta, st_before.st_mtime_ns


def _verify_directory_unchanged(
    dir_path: Path,
    logical_name: str,
    meta: list[int],
    mtime_ns: int,
) -> None:
    try:
        st_after = os.lstat(dir_path)
    except OSError as exc:
        raise ValueError(f"directory changed during inspection: {logical_name}") from exc
    if (
        _is_reparse_or_symlink(st_after)
        or not stat.S_ISDIR(st_after.st_mode)
        or [st_after.st_dev, st_after.st_ino] != meta
        or st_after.st_mtime_ns != mtime_ns
    ):
        raise ValueError(f"directory changed during inspection: {logical_name}")


def _inspect_file(
    file_path: Path,
    logical_name: str,
    expected_entry: list[int | str] | None,
) -> list[int | str] | None:
    try:
        st_before = os.lstat(file_path)
    except FileNotFoundError:
        if expected_entry is None:
            raise ValueError(f"missing file: {logical_name}") from None
        return None
    except OSError as exc:
        raise ValueError(f"unreadable file: {logical_name}") from exc

    if _is_reparse_or_symlink(st_before) or not stat.S_ISREG(st_before.st_mode):
        raise ValueError(f"invalid file type: {logical_name}")
    if not st_before.st_ino or st_before.st_nlink != 1:
        raise ValueError(f"hard-linked file rejected: {logical_name}")
    if st_before.st_size <= 0:
        raise ValueError(f"zero-length file rejected: {logical_name}")
    if st_before.st_size > MAX_FILE_SIZE:
        raise ValueError(f"oversized file rejected: {logical_name}")

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(file_path, flags)
    except OSError as exc:
        raise ValueError(f"cannot open file: {logical_name}") from exc

    try:
        st_fd_before = os.fstat(fd)
        if not stat.S_ISREG(st_fd_before.st_mode):
            raise ValueError(f"invalid opened file type: {logical_name}")
        if st_fd_before.st_nlink != 1:
            raise ValueError(f"hard-linked file rejected: {logical_name}")
        # Windows can report different ctime values by path and by handle.
        # Compare device, file ID, length and modification time across APIs.
        # Keep the full before/after checks within each API.
        if _file_identity(st_fd_before)[:4] != _file_identity(st_before)[:4]:
            raise ValueError(f"file changed before read: {logical_name}")

        hasher = hashlib.sha256()
        expected_size = st_before.st_size
        total_read = 0
        limit = expected_size + 1
        while total_read < limit:
            chunk = os.read(fd, min(_CHUNK_SIZE, limit - total_read))
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > expected_size:
                raise ValueError(f"file changed during read: {logical_name}")
            hasher.update(chunk)

        if total_read != expected_size:
            raise ValueError(f"file changed during read: {logical_name}")

        st_fd_after = os.fstat(fd)
        if _file_identity(st_fd_after) != _file_identity(st_fd_before):
            raise ValueError(f"file changed during read: {logical_name}")
    finally:
        os.close(fd)

    try:
        st_after = os.lstat(file_path)
    except OSError as exc:
        raise ValueError(f"file changed after read: {logical_name}") from exc

    if (
        _is_reparse_or_symlink(st_after)
        or not stat.S_ISREG(st_after.st_mode)
        or st_after.st_nlink != 1
        or _file_identity(st_after) != _file_identity(st_before)
    ):
        raise ValueError(f"file changed after read: {logical_name}")

    result: list[int | str] = [
        st_before.st_dev,
        st_before.st_ino,
        st_before.st_size,
        hasher.hexdigest(),
    ]
    if expected_entry is not None and result != expected_entry:
        raise ValueError(f"file manifest mismatch: {logical_name}")
    return result


def generation_layout(object_dir, publication_dir):
    """All paths come from this fixed layout, never from a saved record."""
    return (
        ("object", object_dir, _OBJECT_FILES),
        ("publication", publication_dir, _PUBLICATION_FILES),
        ("publication/pack", publication_dir / "pack", _PACK_FILES),
    )


def inspect_generation(object_dir: Path, publication_dir: Path, *, expected=None):
    """Verify a complete generation, or the remainder after an interrupted retirement."""
    obj = _normalize_root_dir(object_dir, "object_dir")
    pub = _normalize_root_dir(publication_dir, "publication_dir")
    _check_ancestors(obj, "object_dir")
    _check_ancestors(pub, "publication_dir")
    prior = _validate_expected(expected) if expected is not None else {}
    manifest = {}
    directories = []
    for name, path, files in generation_layout(obj, pub):
        if name == "publication/pack" and "publication" not in manifest:
            continue
        allowed = (*files, "pack") if name == "publication" else files
        info = _inspect_directory(path, name, allowed, prior.get(name))
        if info is None:
            continue
        manifest[name] = info[0]
        directories.append((path, name, *info))
        for filename in files:
            logical = f"{name}/{filename}"
            entry = _inspect_file(path / filename, logical, prior.get(logical))
            if entry is not None:
                manifest[logical] = entry
    for directory in reversed(directories):
        _verify_directory_unchanged(*directory)
    return manifest
