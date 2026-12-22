"""Synthetic catalogue restore from a verified isolated zipapp, via two private pipes."""
from contextlib import closing
import json
import os
from pathlib import Path
import stat
import sys
import zipimport


def _read_record(unique):
    line = sys.stdin.buffer.readline(1025)
    if len(line) > 1024 or not line.endswith(b"\n"):
        raise ValueError
    doc = json.loads(line.decode("utf-8"), object_pairs_hook=unique)
    if type(doc) is not dict:
        raise ValueError
    return doc


def _check_brain(archive):
    for name, module in list(sys.modules.items()):
        if name == "brain" or name.startswith("brain."):
            loader = getattr(module, "__loader__", None)
            if (not isinstance(loader, zipimport.zipimporter) or loader.archive != archive
                    or module.__spec__.loader is not loader):
                raise RuntimeError


def _check_path(path, directory):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError


def _inputs():
    cwd = Path.cwd()
    if str(cwd).startswith(("//", "\\\\")):
        raise ValueError
    if os.name == 'nt':
        import ctypes
        if len(cwd.drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(cwd.anchor) not in (2, 3, 6):
            raise ValueError
    catalogue = cwd / "encrypted" / "catalogue.sqlite"
    latest = cwd / "witness" / "latest.sqlite"
    target = cwd / "quarantine"
    for directory in (*cwd.parents, cwd, catalogue.parent, latest.parent):
        _check_path(directory, True)
    for path in (catalogue, latest):
        _check_path(path, False)
        # Accept offline snapshots only. Never replay a copied journal or WAL.
        if any(os.path.lexists(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal')):
            raise ValueError
    if os.path.lexists(target):
        raise ValueError
    return catalogue, latest, target


def _main():
    if (not sys.flags.isolated or len(sys.argv) != 1 or sys.stdin.isatty()
            or not isinstance(__loader__, zipimport.zipimporter) or __loader__.prefix
            or any(k == "brain" or k.startswith("brain.") for k in sys.modules)):
        raise RuntimeError
    from brain.catalogue_pin import CataloguePin, restore_pinned
    from brain.memory_catalogue_backup import CatalogueBackup
    from brain.memory_custody import _approval, _cipher
    from brain.memory_prototype import _time
    from brain.memory_recovery import _unique
    from brain.memory_recovery_latest import SyntheticRecoveryLatest
    from sqlcipher3 import dbapi2
    _check_brain(__loader__.archive)

    req = _read_record(_unique)
    if (set(req) != {"version", "synthetic_only", "approved", "lineage", "envelope_sha256", "now"}
            or type(req["version"]) is not int or req["version"] != 1):
        raise ValueError
    _approval(req["synthetic_only"], req["approved"], lambda: False)
    now = _time(req["now"])
    pin = CataloguePin(req["lineage"], req["envelope_sha256"])
    catalogue, witness, target = _inputs()
    with closing(dbapi2.connect(":memory:")) as conn:
        row = conn.execute("PRAGMA cipher_version").fetchone()
        if not row or type(row[0]) is not str or not row[0].strip():
            raise RuntimeError

    unlocked = False

    def callback():
        nonlocal unlocked
        if unlocked:
            raise RuntimeError
        unlocked = True
        print('{"state":"unlock_required"}', flush=True)
        record = _read_record(_unique)
        if set(record) != {"unlock"} or type(record["unlock"]) is not str or sys.stdin.buffer.read(1):
            raise ValueError
        key = record["unlock"].encode("ascii")
        _cipher(key)
        return key

    result = restore_pinned(
        CatalogueBackup(catalogue, pin.lineage, synthetic_only=True), target,
        latest=SyntheticRecoveryLatest(witness, synthetic_only=True), pin=pin,
        retrieve_unlock=callback, clock=lambda: now, synthetic_only=True, approved=True,
    )
    _check_brain(__loader__.archive)
    if (not unlocked or result.get("quarantined") is not True or result.get("publication_confirmed") is not True
            or any(type(result.get(k)) is not int or result[k] != 0 for k in ("active_bindings", "resumed_jobs"))):
        raise RuntimeError
    print('{"state":"quarantined","active_bindings":0,"resumed_jobs":0}', flush=True)


if __name__ == "__main__":
    try:
        _main()
    except Exception:
        print('{"state":"blocked"}', flush=True)
        raise SystemExit(1)
