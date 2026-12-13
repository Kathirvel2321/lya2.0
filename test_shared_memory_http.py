"""Exercise the phone HTTP boundary and desktop workflow with disposable signed fixtures."""
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import cloud.mobile
import test_shared_memory as fixtures
from brain.memory_authority_transfer import _open_authority, restore_authority, seal_authority
from brain.memory_prototype import Conflict
from brain.memory_recovery_latest import SyntheticRecoveryLatest
from brain.shared_memory import SharedMemoryService
from cloud.shared_memory import configured_service


class SharedMemoryHTTPChecks(unittest.TestCase):
    desktop = fixtures.SharedMemoryChecks.desktop

    def setUp(self):
        fixtures.SharedMemoryChecks.setUp(self)
        app = self.f.phone.app
        self.server = cloud.mobile.PrivateHTTP(('127.0.0.1', 0), app)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def post(self, path, payload):
        origin = self.f.phone.app.origin
        headers = {
            'Host': urlsplit(origin).netloc,
            'Origin': origin,
            'Cookie': cloud.mobile.COOKIE + '=' + self.f.token,
            'Content-Type': 'application/json',
        }
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=40)
        try:
            conn.request('POST', path, body=json.dumps(payload), headers=headers)
            response = conn.getresponse()
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            return response.status, response.read().decode('utf-8')
        finally:
            conn.close()

    def test_http_pending_reconciliation_preserves_retry_id_and_blocks_conflict(self):
        data = {
            'text': 'shared memory demo: remember permanent colour = SYNTHETIC_BLUE',
            'id': 'a' * 32,
        }

        with patch.object(
            self.service.authority,
            '_stage',
            side_effect=OSError('SYNTHETIC_INTERNAL_ERROR'),
        ):
            status1, body1 = self.post('/chat', data)
        self.assertEqual(status1, 503)
        self.assertNotIn('SYNTHETIC_BLUE', body1)
        self.assertNotIn('SYNTHETIC_INTERNAL_ERROR', body1)
        self.assertNotIn('OSError', body1)
        self.assertNotIn('Traceback', body1)

        status2, body2 = self.post('/chat', data)
        self.assertEqual(status2, 503)
        self.assertNotIn('SYNTHETIC_BLUE', body2)
        self.assertNotIn('SYNTHETIC_INTERNAL_ERROR', body2)
        self.assertNotIn('OSError', body2)
        self.assertNotIn('Traceback', body2)

        self.service.authority.reconcile_publication(self.service.grant.lineage, approved=True)

        status3, _ = self.post('/chat', data)
        self.assertEqual(status3, 200)
        self.assertIn('SYNTHETIC_BLUE', self.desktop('recall colour'))

        changed = {
            'text': 'shared memory demo: remember permanent colour = SYNTHETIC_RED',
            'id': data['id'],
        }
        status4, body4 = self.post('/chat', changed)
        self.assertEqual(status4, 403)
        self.assertNotIn('SYNTHETIC_BLUE', body4)
        self.assertNotIn('SYNTHETIC_RED', body4)

        self.assertEqual(self.f.phone.calls, [])
        self.assertEqual(self.f.phone.app.session(self.f.token)['history'], [])
        self.assertEqual(self.f.brain.history, [])
        with self.service.authority._repository._db() as db:
            _, _, memory, *_ = self.service.authority._entry(db, self.service.grant.lineage)
            with memory._db() as source:
                self.assertEqual(source.execute('SELECT COUNT(*) FROM requests').fetchone()[0], 1)
                self.assertEqual(source.execute('SELECT revision FROM memories').fetchone()[0], 1)

    def test_shared_restore_after_phone_correction_and_source_loss(self):
        old = self.service.grant
        lineage = old.lineage
        unlock = self.service.authority._unlock
        survivor = tempfile.TemporaryDirectory(prefix="survivor-", dir=self.home.parent)
        self.addCleanup(survivor.cleanup)
        backup = Path(survivor.name)
        destination = backup / 'restored'

        def snapshot(name):
            return seal_authority(self.service.authority, backup / name, lineage=lineage,
                                  synthetic_only=True, approved=True)

        self.desktop('remember permanent colour = SYNTHETIC_BLUE')
        earlier = snapshot('earlier.enc')
        correction = {'id': 'a' * 32, 'text': 'shared memory demo: correct colour = SYNTHETIC_GREEN'}
        self.assertEqual(self.post('/chat', correction)[0], 200)
        current = snapshot('current.enc')
        self.assertNotEqual(earlier['head'], current['head'])

        # Preserve the pre-loss latest state independently of either envelope.
        # This copy lives on the same host. It is not an off-host witness.
        uri = self.service.authority._latest.path.as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as src, \
                closing(sqlite3.connect(backup / 'latest.sqlite')) as dst:
            src.backup(dst)

        self.f.brain.shared_memory = self.f.phone.app.shared_memory = None
        self.service = None
        self.source.cleanup()
        self.assertFalse(self.home.exists())
        latest = SyntheticRecoveryLatest(backup / 'latest.sqlite', synthetic_only=True)
        self.assertEqual(latest.head(lineage), current['head'])

        def restore(name, receipt):
            return restore_authority(backup / name, destination, latest=latest, lineage=lineage,
                                     unlock_key=unlock, trusted_digest=receipt['sha256'],
                                     synthetic_only=True, approved=True, clock=lambda: self.f.now)

        with self.assertRaises(Conflict):
            restore('earlier.enc', earlier)
        self.assertFalse(destination.exists())
        out = restore('current.enc', current)
        self.assertTrue(out['quarantined'])
        self.assertEqual((out['active_bindings'], out['resumed_jobs']), (0, 0))
        restored = _open_authority(destination, latest, unlock, lineage,
                                   current['head'].pins.keys_digest, lambda: self.f.now)
        with self.assertRaises(PermissionError):
            SharedMemoryService(restored, old, synthetic_only=True)

        def activate():
            return restored.activate_restored(
                lineage, out['quarantine'], self.f.phone_turn(), 'b' * 32,
                expected_anchor=out['anchor'], expected_epoch=out['writer_epoch'], approved=True)

        self.f.phone.app.session(self.f.token)['owner_until'] = 0
        with self.assertRaises(PermissionError):
            activate()
        self.f.fresh_phone_owner()
        reply = activate()
        self.assertTrue(reply['publication_confirmed'])
        self.assertEqual((reply['active_bindings'], reply['resumed_jobs']), (1, 0))
        service = SharedMemoryService(restored, reply['grant'], synthetic_only=True)
        self.f.brain.shared_memory = self.f.phone.app.shared_memory = service
        answer = self.desktop('recall colour')
        self.assertIn('SYNTHETIC_GREEN', answer)
        self.assertNotIn('SYNTHETIC_BLUE', answer)
        forget = {'id': 'c' * 32, 'text': 'shared memory demo: forget colour'}
        self.assertEqual(self.post('/chat', forget)[0], 200)
        self.assertIn('No matching active', self.desktop('recall colour'))
        self.assertEqual(self.f.phone.calls, [])
        self.assertFalse(self.home.exists())
        self.assertEqual(self.f.phone.app.session(self.f.token)['history'], [])
        self.assertEqual(self.f.brain.history, [])

    def test_fresh_proof_required_for_http_correction_and_forget(self):
        self.desktop('remember permanent colour = SYNTHETIC_BLUE')
        self.f.phone.app.session(self.f.token)['owner_until'] = 0
        change = {'id': 'b' * 32, 'text': 'shared memory demo: correct colour = SYNTHETIC_GREEN'}
        status, rejected = self.post('/chat', change)
        self.assertEqual(status, 403)
        self.assertNotIn('SYNTHETIC_GREEN', rejected)
        self.assertIn('SYNTHETIC_BLUE', self.desktop('recall colour'))

        status, body = self.post('/auth/begin', {'mode': 'owner'})
        self.assertEqual(status, 200)
        ticket = json.loads(body)['ticket']
        proof = self.f.phone.response(ticket)
        status, _ = self.post('/auth/complete', {'ticket': ticket, 'response': proof})
        self.assertEqual(status, 200)
        status, session = self.post('/session', {})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(session)['owner_verified'])
        self.assertTrue(json.loads(session)['shared_memory_demo'])

        change['id'] = 'c' * 32
        self.assertEqual(self.post('/chat', change)[0], 200)
        self.assertIn('SYNTHETIC_GREEN', self.desktop('recall colour'))
        self.f.phone.app.shared_memory = configured_service(self.config, clock=lambda: self.f.now)
        status, body = self.post('/chat', {'id': 'd' * 32, 'text': 'shared memory demo: recall colour'})
        self.assertEqual(status, 200)
        self.assertIn('SYNTHETIC_GREEN', json.loads(body)['text'])
        status, _ = self.post('/chat', {'id': 'e' * 32, 'text': 'shared memory demo: forget colour'})
        self.assertEqual(status, 200)
        self.assertIn('No matching active', self.desktop('recall colour'))
        self.assertEqual(self.f.phone.calls, [])
        self.assertEqual(self.f.phone.app.session(self.f.token)['history'], [])

    def test_pending_latest_reservation_preserves_request_without_dispatch(self):
        data = {'id': 'f' * 32, 'text': 'shared memory demo: remember short label = SYNTHETIC'}
        with patch.object(self.service.authority._latest, 'head', side_effect=Conflict('FAKE_DETAIL')), \
                patch.object(self.service.authority, 'handle') as dispatch:
            status, body = self.post('/chat', data)
        self.assertEqual(status, 503)
        self.assertNotIn('FAKE_DETAIL', body)
        dispatch.assert_not_called()
        self.assertEqual(self.post('/chat', data)[0], 200)
        self.assertEqual(self.f.phone.calls, [])
