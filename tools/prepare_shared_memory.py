"""Prepare a new empty, explicitly fake-only shared-memory service. No networking."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import secrets
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))


def prepare(directory, principal, *, synthetic_only=False, approved=False, clock=time.time,
            catalogue_backup=None, latest_store=None):
    from brain.memory_custody import _approval, RecoveryKeys, WitnessState, seal_keys
    from brain.memory_prototype import _id, _unlinked, SyntheticMemory
    from brain.memory_recovery import SyntheticRecovery
    from brain.memory_authority import SyntheticAuthority
    from brain.memory_publication_authority import SyntheticPublicationAuthority
    from brain.memory_recovery_pack import RecoveryPins, stage_pack
    from brain.memory_recovery_trust import seal_trust
    from brain.memory_recovery_latest import RecoveryHead, SyntheticRecoveryLatest
    from cloud.shared_memory import configured_service
    _approval(synthetic_only, approved, lambda: False); _id(principal, 64)
    home = Path(directory).absolute(); _unlinked(home)
    if (catalogue_backup is None) != (latest_store is None):
        raise ValueError('Supply both separate synthetic recovery paths.')
    if catalogue_backup is not None:
        from brain.memory_catalogue_backup import CatalogueBackup
        catalogue_backup, latest_store = Path(catalogue_backup).absolute(), Path(latest_store).absolute()
        for path in (catalogue_backup, latest_store):
            _unlinked(path)
            if (not path.parent.is_dir() or path.exists() or path.resolve().is_relative_to(home.resolve())
                    or catalogue_backup.resolve() == latest_store.resolve()):
                raise ValueError('Use two distinct new files outside the service directory.')
    home.mkdir(mode=0o700)
    # Generated fake custody is never a production key ceremony or a Git artifact.
    (home / '.gitignore').write_text('*\n', encoding='ascii')
    storage = secrets.token_bytes(32); recovery_key = SyntheticRecovery.new_key(); unlock = SyntheticRecovery.new_key()
    source = SyntheticMemory(home / 'initial.sqlite', encryption_key=storage, synthetic_only=True, clock=clock)
    source.create_owner(principal)
    recovery = SyntheticRecovery(recovery_key, synthetic_only=True, clock=clock)
    authority = SyntheticAuthority(home / 'authority', recovery=recovery, storage_key=storage, synthetic_only=True, clock=clock)
    anchor = authority.register(source, approved=True)
    grant = authority.acquire(anchor.lineage, secrets.token_hex(16), expected_epoch=0, approved=True)
    capsule = home / 'keys.enc'
    capsule_digest = seal_keys(capsule, unlock, RecoveryKeys(anchor.lineage, storage, recovery_key), synthetic_only=True, approved=True)
    with authority._repository._db() as db:
        _, _, _, backup, checkpoint, row = authority._entry(db, anchor.lineage)
        pins = RecoveryPins(WitnessState(anchor, grant.epoch), capsule_digest, row['backup_sha256'])
        stage_pack(home / 'initial-pack', backup=backup, checkpoint=checkpoint, capsule=capsule,
                   pins=pins, unlock_key=unlock, synthetic_only=True, approved=True)
    trust = home / 'initial-trust.enc'
    digest = seal_trust(trust, pins, unlock, synthetic_only=True, approved=True)
    latest = SyntheticRecoveryLatest.create(latest_store or home / 'latest.sqlite', synthetic_only=True, approved=True)
    head = RecoveryHead(pins, digest)
    latest.begin(None, head, approved=True)
    latest.finish(head, home / 'initial-pack', trust, unlock, approved=True)
    (home / 'publications').mkdir(mode=0o700)
    authority = SyntheticPublicationAuthority(home / 'authority', latest=latest, publications=home / 'publications',
        capsule=capsule, unlock_key=unlock, recovery=recovery, storage_key=storage, synthetic_only=True, clock=clock)
    authority.bind_publication(anchor.lineage, trust, approved=True)
    settings = dict(version=1, synthetic_only=True, lineage=anchor.lineage, capsule_sha256=capsule_digest,
                    unlock=unlock.decode('ascii'), grant={**asdict(grant), 'token': grant.token.hex()})
    if catalogue_backup is not None:
        from brain.shared_memory import SharedMemoryService
        # Include the empty request journal in the first recoverable snapshot.
        SharedMemoryService(authority, grant, synthetic_only=True)
        CatalogueBackup.create(catalogue_backup, anchor.lineage, authority, synthetic_only=True, approved=True)
        settings.update(version=2, catalogue_backup=str(catalogue_backup), latest_store=str(latest_store))
    path = home / 'shared-memory.local.json'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(json.dumps(settings)); stream.flush(); os.fsync(stream.fileno())
    config = {'shared_memory': {'mode': 'synthetic', 'state_file': str(path)}}
    configured_service(config, clock=clock)
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--principal', required=True, help='Binding of a generated fake identity only.')
    parser.add_argument('--catalogue-backup', help='New two-slot synthetic backup file outside the service directory.')
    parser.add_argument('--latest-store', help='New latest-state file, required with --catalogue-backup.')
    parser.add_argument('--synthetic-only', action='store_true', required=True)
    parser.add_argument('--approved', action='store_true', required=True)
    args = parser.parse_args()
    prepare(args.directory, args.principal, synthetic_only=args.synthetic_only, approved=args.approved,
            catalogue_backup=args.catalogue_backup, latest_store=args.latest_store)
    print(json.dumps(dict(prepared=True, synthetic_only=True, empty_memory=True, production_enabled=False)))


if __name__ == '__main__':
    try: main()
    except Exception: raise SystemExit('Shared demo preparation failed; preserve any incomplete destination. Details withheld.')
