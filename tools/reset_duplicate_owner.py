"""Offline reset for conflicting active admin registrations after owner authorization."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from security.owner_push import binding
from storage import store
from tools.retire_legacy_owner import backup_identity_store, target_path


def reset(db_path=None):
    target = target_path(db_path)
    if target.is_symlink() or target.parent.is_symlink() or target.parent.is_junction():
        raise PermissionError('The protected store must be at its original location.')
    with store.store_connection(target, erase=True) as db:
        owners = db.execute("""
            SELECT p.person_id, k.credential, k.user_handle, g.origin
            FROM people p
            LEFT JOIN owner_passkeys k USING (person_id)
            LEFT JOIN owner_phone_gate g USING (person_id)
            WHERE p.role='admin' AND p.active=1
        """).fetchall()
        if len(owners) < 2 or not any(credential for _, credential, _, _ in owners):
            raise PermissionError('No conflicting active admins with a passkey. Reset refused.')
        backup = backup_identity_store(target)
        db.execute('PRAGMA secure_delete = ON')
        for person_id, credential, user_handle, origin in owners:
            if credential and origin:
                owner = dict(person_id=person_id, credential=credential, user_handle=user_handle, origin=origin)
                db.execute('DELETE FROM owner_push WHERE binding=?', (binding(owner),))
            for table in ('owner_phone_gate', 'owner_passkeys', 'face_templates', 'voice_templates', 'admin_recovery'):
                db.execute(f'DELETE FROM {table} WHERE person_id=?', (person_id,))
            for table in ('recognition_preferences', 'visitor_photo_preferences'):
                db.execute(f'DELETE FROM {table} WHERE owner_id=?', (person_id,))
            db.execute('UPDATE people SET active=0 WHERE person_id=?', (person_id,))
        db.execute('INSERT INTO audit_events(time,action_type,outcome,person_id) VALUES(?,?,?,NULL)',
                   (datetime.now(timezone.utc).isoformat(), 'duplicate_owner_reset', 'explicit_operator_reset'))
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', required=True, action='store_true',
                        help='Back up the encrypted store and reset the conflicting registrations.')
    parser.parse_args()
    from PySide6.QtCore import QCoreApplication, QLockFile, QStandardPaths

    app = QCoreApplication(sys.argv[:1])
    lock = QLockFile(str(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation))
                         / 'lya-desktop.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        parser.exit(2, 'Quit LYA from the tray before running this reset.\n')
    try:
        reset()
    except Exception as exc:
        parser.exit(1, f'Owner reset did not complete ({type(exc).__name__}).\n')
    finally:
        lock.unlock()
    print('Encrypted backup verified and conflicting owner registrations reset.')


if __name__ == '__main__':
    main()
