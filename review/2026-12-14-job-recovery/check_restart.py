"""Exercise lost acknowledgements across process death with generated local state."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2]))
from cloud.job_policy import Job, Limits, due_slot
from cloud.job_review import Review, pending_review, reconcile
from cloud.job_runner import LinkRequest, Result, Runner
from cloud.job_store import JobStore

START = datetime.fromisoformat('2026-12-14T18:00:00+05:30').timestamp()
DUE = START + 3600
JOB = Job('fixture_job', 1, 'inbox_review', 'desktop', 'private', '18:00', '19:00',
          account='sample_account', owner='sample_owner', notification_filter='always',
          catalog=(('sample_resource', 'https://example.invalid/synthetic'),),
          send_mode='approved_catalog', limits=Limits(sends=1))
RUN = due_slot(JOB, START)['id']
REQUEST = LinkRequest('a' * 64, JOB.account, 'b' * 64, 'sample_resource')


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def proof(operation, job=JOB):
    # Only a synthetic proof binding check. No actual device credential.
    return hmac.digest(b'temporary-fixture', (operation + ':' + job.digest()).encode(), 'sha256')


def control(root):
    return JobStore(root / 'jobs.sqlite', lambda op, job, value: hmac.compare_digest(proof(op, job), value))


class Adapter:
    zero_spend = True

    def __init__(self, root, kind):
        self.root = root
        self.kind = kind
        self.attempts = 0

    def preflight(self, job):
        return job.account == JOB.account

    def supports(self, job):
        return job.owner == JOB.owner

    def write(self, job, run, body, expires):
        return digest('synthetic report:' + run)

    def collect(self, job, context):
        context.request()
        context.item()
        return Result(b'BODY_TEST_CANARY', replies=(REQUEST,) if self.kind != 'notification' else ())

    def validate_inbound(self, job, item):
        return item == REQUEST

    def acknowledge(self, target, payload):
        self.attempts += 1
        if self.root is None:
            raise AssertionError('Second provider call')
        subject = Review(self.kind, JOB.digest(), RUN, 1, target, payload, digest('receipt:' + self.kind))
        with (self.root / 'provider.json').open('x', encoding='utf-8') as output:
            json.dump(asdict(subject), output)
            output.flush()
            os.fsync(output.fileno())
        # Provider accepted. The runner has not yet handled a response.
        if self.kind == 'recorded_action':
            return subject.receipt
        os._exit(71 if self.kind == 'action' else 72)

    def send_approved_link(self, job, request, url, context):
        return self.acknowledge(digest(request.account + '\n' + request.item), digest(request.target + '\n' + url))

    def notify_owner(self, owner, report, run, timeout):
        if owner != JOB.owner or run != RUN or timeout != 10:
            raise AssertionError('Notification mismatch')
        self.acknowledge(report, digest(DUE.hex()))


def runner(store, adapter, now):
    return Runner(store, placement='desktop', adapters={JOB.kind: adapter}, reports=adapter, clock=lambda: now)


def worker(kind):
    root = Path.cwd()
    if kind not in ('action', 'notification', 'recorded_action') or not root.name.startswith('lya-task-crash-') or any(root.iterdir()):
        raise ValueError('Requires a new disposable test folder')
    store = control(root)
    store.enable(JOB, proof('enable'), START, START + 86400)
    adapter = Adapter(root, kind)
    if kind == 'recorded_action':
        # Terminate after the receipt transaction but before persisting a report.
        adapter.write = lambda *_: os._exit(73)
    runner(store, adapter, START).execute(JOB)
    if kind == 'notification':
        runner(store, adapter, DUE).notify(JOB, RUN, adapter)
    raise AssertionError('Did not reach expected exit')


class Recovery(unittest.TestCase):
    def crash(self, kind):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lya-task-crash-'))).resolve()
        child = subprocess.run([sys.executable, '-I', '-B', str(HERE), '--worker', kind],
                               cwd=root, timeout=20, capture_output=True)
        self.assertEqual(child.returncode, {'action': 71, 'notification': 72, 'recorded_action': 73}[kind], child.stderr)
        expected = Review(**json.loads((root / 'provider.json').read_text(encoding='utf-8')))
        store = control(root)
        self.assertNotIn(b'BODY_TEST_CANARY', store.path.read_bytes())
        self.assertEqual(expected.kind, kind)
        return store, expected

    def test_action_recovered_and_new_contract_skips_the_sent_item(self):
        store, expected = self.crash('action')
        adapter = Adapter(None, 'action')
        fresh = runner(store, adapter, START)
        self.assertEqual(fresh.execute(JOB)['state'], 'running')
        with self.assertRaises(ValueError):
            pending_review(store, JOB, RUN, kind='action', receipt=expected.receipt)
        store.recover(JOB, RUN, proof('recover'))
        review = pending_review(store, JOB, RUN, kind='action', receipt=expected.receipt)
        self.assertEqual(review, expected)
        verifier = Mock(side_effect=lambda item: item == expected)
        with self.assertRaises(PermissionError):
            reconcile(store, JOB, review, proof('recover'), verify_receipt=verifier)
        verifier.assert_not_called()
        with self.assertRaises(ValueError):
            reconcile(store, JOB, review, proof(review.operation()), verify_receipt=lambda item: False)
        self.assertEqual(store.view(RUN)['actions'], {'pending': 1})
        reconcile(store, JOB, review, proof(review.operation()), verify_receipt=verifier)
        view = store.view(RUN)
        self.assertEqual((view['state'], view['reason'], view['actions']),
                         ('failed', 'reconciled_no_replay', {'sent': 1}))
        self.assertIsNone(view['report'])
        self.assertIsNone(view['delivery'])
        with self.assertRaises(PermissionError):
            fresh.execute(JOB)
        newer = replace(JOB, revision=2)
        store.enable(newer, proof('enable', newer), START, START + 86400)
        self.assertEqual(fresh.execute(newer)['state'], 'completed')
        self.assertEqual(adapter.attempts, 0)

    def test_receipt_already_committed_before_report_crash(self):
        store, expected = self.crash('recorded_action')
        self.assertEqual(store.view(RUN)['actions'], {'sent': 1})
        store.recover(JOB, RUN, proof('recover'))
        with self.assertRaises(ValueError):
            pending_review(store, JOB, RUN, kind='recorded_action', receipt=digest('unrelated'))
        review = pending_review(store, JOB, RUN, kind='recorded_action', receipt=expected.receipt)
        self.assertEqual(review, expected)
        with self.assertRaises(PermissionError):
            stale = replace(review, kind='action')
            reconcile(store, JOB, review, proof(stale.operation()), verify_receipt=lambda _: True)
        reconcile(store, JOB, review, proof(review.operation()), verify_receipt=lambda item: item == expected)
        self.assertEqual(store.view(RUN)['state'], 'failed')
        with store.db() as db:
            row = db.execute("SELECT receipt FROM actions WHERE run=?", (RUN,)).fetchone()
            self.assertEqual(row['receipt'], expected.receipt)
        with self.assertRaises(ValueError):
            reconcile(store, JOB, review, proof(review.operation()), verify_receipt=lambda _: True)

    def test_competing_reviewers_and_later_reminder(self):
        store, expected = self.crash('notification')
        adapter = Adapter(None, 'notification')
        fresh = runner(store, adapter, DUE)
        self.assertFalse(fresh.notify(JOB, RUN, adapter))
        review = pending_review(store, JOB, RUN, kind='notification', receipt=expected.receipt)
        self.assertEqual(review, expected)

        def try_review(_):
            try:
                reconcile(store, JOB, review, proof(review.operation()), verify_receipt=lambda item: item == expected)
            except ValueError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(sum(pool.map(try_review, range(3))), 1)
        self.assertFalse(fresh.notify(JOB, RUN, adapter))
        self.assertEqual(store.view(RUN)['delivery'], 'requested')
        self.assertEqual(adapter.attempts, 0)
        # A fresh explicit reminder must never reuse the previous receipt.
        until = DUE + 900.25
        store.inbox_decision(JOB, RUN, 'later', proof('inbox_later'), DUE, until=until)
        self.assertIsNotNone(store.notification_claim(RUN, until, JOB))
        with self.assertRaises(ValueError):
            pending_review(store, JOB, RUN, kind='notification', receipt=expected.receipt)
        next_review = pending_review(store, JOB, RUN, kind='notification', receipt=digest('different'))
        self.assertNotEqual(next_review.payload, expected.payload)
        with self.assertRaises(PermissionError):
            reconcile(store, JOB, next_review, proof(review.operation()), verify_receipt=lambda _: True)
        self.assertEqual(store.view(RUN)['delivery'], 'requesting')

    def test_changed_outbox_during_receipt_lookup(self):
        store, expected = self.crash('notification')

        def concurrent_decision(item):
            store.inbox_decision(JOB, RUN, 'dismiss', proof('inbox_dismiss'), DUE)
            return item == expected

        with self.assertRaises(ValueError):
            reconcile(store, JOB, expected, proof(expected.operation()), verify_receipt=concurrent_decision)
        self.assertEqual(store.view(RUN)['delivery'], 'dismissed')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        worker(sys.argv[2])
    else:
        unittest.main()
