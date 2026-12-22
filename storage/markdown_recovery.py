"""Synthetic Windows exercise. Only use in a disposable, single-writer local folder.

No configured database or vault lookup, UI entry point, cloud or automatic restore.
The controller creates the temporary workspace, provides generated data, keeps
each key and the current digest separately, and supplies trusted approval.
"""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from typing import Callable

from security.approval import ApprovalGate
from storage import markdown_archive as archive, recovery, store


def _identity(path, directory=False):
    info = path.lstat()
    if (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or not info.st_ino
            or not (stat.S_ISDIR(info.st_mode) if directory
                    else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("Expected a regular, unlinked local fixture.")
    return info.st_dev, info.st_ino


def _snapshot(root, path, limit):
    """Check every directory below the trusted root and bound the actual read."""
    for parent in reversed(path.relative_to(root).parents):
        _identity(root / parent, directory=True)
    identity = _identity(path)
    if path.resolve(strict=True) != path:
        raise ValueError("Unexpected file location.")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if (before.st_dev, before.st_ino) != identity or before.st_size > limit:
            raise ValueError("Invalid source.")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    if (len(data) > limit or len(data) != before.st_size or len(data) != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns or identity != _identity(path)):
        raise ValueError("Source changed during read.")
    return data


def _write(root, path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    if _snapshot(root, path, len(data)) != data:
        raise OSError("Readback failed.")


@dataclass(frozen=True)
class Drill:
    workspace: tempfile.TemporaryDirectory
    get_session: Callable
    approve: ApprovalGate
    clock: Callable = time.time
    cancelled: Callable = lambda: False
    synthetic_only: bool = False

    def _root(self):
        if (self.synthetic_only is not True or type(self.workspace) is not tempfile.TemporaryDirectory
                or type(self.approve) is not ApprovalGate or os.name != "nt"):
            raise PermissionError("Requires an isolated Windows synthetic drill.")
        root = Path(self.workspace.name)
        if (not root.is_absolute() or root.drive.startswith("\\\\") or root.resolve(strict=True) != root
                or not root.name.startswith("lya-drill-")):
            raise ValueError("Invalid temporary workspace.")
        _identity(root, directory=True)
        return root

    def _check(self, root, session, publish=None):
        if self.cancelled():
            raise PermissionError("Drill cancelled.")
        db_path = root / "profile.enc"
        _identity(db_path)
        with store.store_connection(db_path, read_only=True) as db:
            recovery._owner(db, session)
            recovery._session(self.get_session, self.clock, session)
            if publish:
                # Windows rename refuses an existing file or directory.
                os.rename(*publish)

    def _authorize(self, root, action, target, **params):
        if self.cancelled() or os.path.lexists(target):
            raise PermissionError("Requires a new destination and an active drill.")
        db_path = root / "profile.enc"
        _identity(db_path)
        params.update(destination=str(target), database=str(db_path))
        session = recovery._authorize(action, params, self.get_session, self.approve, db_path, self.clock)
        self._check(root, session)
        return session

    def export(self, paths, key):
        """Select relative paths in source/. Return the witness for this specific export."""
        root = self._root()
        names = archive.canonical_names(paths)
        if type(key) is not bytes:
            raise ValueError("Expected a generated key.")
        target = root / "selected.lya-vault"
        source = root / "source"
        session = self._authorize(root, "memory_backup", target, operation="synthetic-markdown",
                                  source=str(source), names=names, key_sha256=sha256(key).hexdigest())
        files = {name: _snapshot(root, source / name, archive.MAX_FILE_BYTES) for name in names}
        blob = archive.seal(files, key, synthetic_only=True)
        with tempfile.TemporaryDirectory(dir=root) as stage:
            item = Path(stage) / "encrypted"
            _write(root, item, blob)
            self._check(root, session, (item, target))
        return sha256(blob).hexdigest()

    def restore(self, expected_digest, retrieve_key):
        """Recover into recovered/ only. Never merge or configure the recovered folder."""
        root = self._root()
        if type(expected_digest) is not str or not re.fullmatch("[a-f0-9]{64}", expected_digest):
            raise ValueError("Expected a separately retained fingerprint.")
        src = root / "selected.lya-vault"
        target = root / "recovered"
        session = self._authorize(root, "memory_restore", target, operation="synthetic-plaintext-folder",
                                  source=str(src), archive_sha256=expected_digest)
        blob = _snapshot(root, src, archive.MAX_ARCHIVE_BYTES)
        if sha256(blob).hexdigest() != expected_digest:
            raise ValueError("Archive differs from the expected version.")
        self._check(root, session)
        try:
            key = retrieve_key()
        except Exception:
            raise PermissionError("Key unavailable.") from None
        self._check(root, session)
        files = archive.unseal(blob, key, synthetic_only=True)
        with tempfile.TemporaryDirectory(dir=root) as stage:
            folder = Path(stage) / "vault"
            for name, content in files.items():
                _write(root, folder / name, content)
            if _snapshot(root, src, archive.MAX_ARCHIVE_BYTES) != blob:
                raise ValueError("Archive changed during restore.")
            self._check(root, session, (folder, target))
        return len(files)
