"""Explicit synthetic recovery with a separately retained publication fingerprint.

Capture after a verified publication and keep the latest pin outside both stores.
A pin reconstructed from the surviving files cannot establish freshness.
"""
from dataclasses import dataclass
import hmac
from pathlib import Path
import tempfile

from brain.memory_authority_transfer import restore_authority
from brain.memory_catalogue_backup import CatalogueBackup
from brain.memory_custody import _approval
from brain.memory_prototype import Conflict, _id, _unlinked


@dataclass(frozen=True, repr=False)
class CataloguePin:
    lineage: str
    envelope_sha256: str

    def __post_init__(self):
        _id(self.lineage)
        _id(self.envelope_sha256, 64)


def capture_pin(backup, latest, *, synthetic_only=False, approved=False):
    """Read the current confirmed receipt and verify its selected encrypted slot."""
    _approval(synthetic_only, approved, lambda: False)
    if type(backup) is not CatalogueBackup:
        raise TypeError("Expected an exact catalogue backup.")
    _, digest = backup.read(latest)
    return CataloguePin(backup.lineage, digest)


def restore_pinned(backup, destination, *, latest, pin, retrieve_unlock, clock,
                   synthetic_only=False, approved=False):
    """Require independent evidence before retrieving a synthetic key. Quarantine only."""
    _approval(synthetic_only, approved, lambda: False)
    if type(backup) is not CatalogueBackup or type(pin) is not CataloguePin:
        raise TypeError("Expected an exact catalogue and independent pin.")
    if not callable(clock) or not callable(retrieve_unlock):
        raise TypeError("Trusted clock and unlock provider required.")
    pin.__post_init__()
    target = Path(destination).absolute()
    _unlinked(target)
    if target.exists() or not target.parent.is_dir():
        raise FileExistsError("Use a new destination in an existing private directory.")
    pin_lineage, pin_digest = pin.lineage, pin.envelope_sha256
    backup_lineage = _id(backup.lineage)
    if not hmac.compare_digest(backup_lineage, pin_lineage):
        raise Conflict("backup lineage does not match pin")

    encrypted_bytes, read_digest = backup.read(latest)
    if not hmac.compare_digest(read_digest, pin_digest):
        raise Conflict("backup digest does not match pin")

    # Preserve the checked bytes across the unlock request. restore_authority
    # revalidates their digest, authentication and current head before unpacking.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.pinned-') as staging_dir:
        bundle = Path(staging_dir) / 'catalogue.enc'
        bundle.write_bytes(encrypted_bytes)
        try:
            key = retrieve_unlock()
        except Exception:
            raise PermissionError("Unlock provider unavailable.") from None
        return restore_authority(bundle, target, latest=latest, lineage=pin_lineage,
                                 unlock_key=key, trusted_digest=pin_digest,
                                 synthetic_only=True, approved=True, clock=clock)
