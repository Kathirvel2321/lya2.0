"""Crash only an isolated Python writer operating on a disposable synthetic service."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'review/2026-10-12-memory-hardening/.drivers')]

from brain.conversation import Context, PublicTurn
from brain.memory_prototype import Conflict
from cloud.shared_memory import configured_service
from tools.prepare_shared_memory import prepare

NOW = 2_000_000_000.0
OWNER = '1' * 64


def turn():
    context = Context(OWNER, 'phone', '2' * 64, OWNER, NOW + 300, True)
    return PublicTurn('3' * 32, 'shared memory demo: remember permanent label = SYNTHETIC_ONLY',
                      context, time.monotonic() + 30, lambda: context, lambda: NOW, threading.Event())


def child():
    # No caller-supplied service path or runtime configuration. Only the parent
    # fixture's freshly prepared synthetic state is visible in this working directory.
    state = Path.cwd() / 'source' / 'shared-memory.local.json'
    config = {'shared_memory': {'mode': 'synthetic', 'state_file': str(state)}}
    service = configured_service(config, clock=lambda: NOW)
    latest = service.authority._latest
    original = latest._db

    @contextmanager
    def interrupt():
        with original() as db:
            before = db.execute('SELECT digest FROM catalogue_receipts').fetchone()
            yield db
            changed = db.execute('SELECT digest FROM catalogue_receipts').fetchone() != before
            if changed and sys.argv[1] == 'before':
                os._exit(71)
        if changed:
            os._exit(72)

    with patch.object(latest, '_db', interrupt):
        service.respond(turn())
    raise AssertionError('Expected controlled writer exit')


class CatalogueRestartChecks(unittest.TestCase):
    def check_restart(self, boundary):
        with tempfile.TemporaryDirectory(dir=ROOT, prefix='.catalogue-exit-') as folder:
            home = Path(folder)
            config = prepare(home / 'source', OWNER, approved=True, synthetic_only=True,
                             clock=lambda: NOW, catalogue_backup=home / 'backup.sqlite',
                             latest_store=home / 'latest.sqlite')
            service = configured_service(config, clock=lambda: NOW)
            original = service.authority._catalogue.read(service.authority._latest)[1]
            result = subprocess.run([sys.executable, '-I', '-B', str(Path(__file__).resolve()), boundary],
                                    cwd=home, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self.assertEqual(result.returncode, 71 if boundary == 'before' else 72,
                             'Expected controlled exit, child details withheld')
            opened = configured_service(config, clock=lambda: NOW)
            authority = opened.authority
            lineage = opened.grant.lineage
            latest, backup = authority._latest, authority._catalogue
            with self.assertRaises(Conflict):
                authority.head(lineage)
            if boundary == 'before':
                with self.assertRaises(Conflict):
                    backup.read(latest)
                with latest._db() as db:
                    self.assertEqual(backup._receipt(db)[2], original)
            else:
                self.assertNotEqual(backup.read(latest)[1], original)
            authority.reconcile_publication(lineage, approved=True)
            committed = backup.read(latest)[1]
            self.assertNotEqual(committed, original)
            self.assertTrue(opened.respond(turn())['publication_confirmed'])
            self.assertEqual(backup.read(latest)[1], committed)
            with authority._repository._db() as db:
                _, _, memory, *_ = authority._entry(db, lineage)
                with memory._db() as source:
                    self.assertEqual(source.execute('SELECT COUNT(*) FROM requests').fetchone()[0], 1)
                    self.assertEqual(source.execute('SELECT revision FROM memories').fetchall()[0][0], 1)
            print(json.dumps(dict(boundary=boundary, synthetic_only=True, reconciled=True,
                                  replay_duplicate=False, exit_code=result.returncode)))

    def test_before_receipt_commit(self):
        self.check_restart('before')

    def test_after_receipt_commit(self):
        self.check_restart('after')


if __name__ == '__main__':
    if sys.argv[1:] in (['before'], ['after']):
        if not (Path.cwd().parent == ROOT and Path.cwd().name.startswith('.catalogue-exit-')):
            raise SystemExit('Expected a disposable synthetic writer fixture.')
        child()
    else:
        unittest.main()
