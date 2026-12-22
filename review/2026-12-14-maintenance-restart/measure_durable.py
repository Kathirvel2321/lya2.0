"""Same 23 synthetic turns as the baseline, plus durable per-write maintenance."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'review/2026-12-13-catalogue-resources'))
from measure import NOW, OWNER, configured_service, footprint, peak_rss_bytes, prepare, request, summary
from brain.catalogue_pin import capture_pin, restore_pinned
from brain.generation_retention import record_generation, retire_recorded

FLAGS = dict(approved=True, synthetic_only=True)


def run(root):
    config = prepare(root / 'source', OWNER, **FLAGS, clock=lambda: NOW,
                     catalogue_backup=root / 'backup.sqlite', latest_store=root / 'latest.sqlite')
    service = configured_service(config, clock=lambda: NOW)
    backup, latest = service.authority._catalogue, service.authority._latest
    pin = capture_pin(backup, latest, **FLAGS)
    if record_generation(service, pin, initialize=True, **FLAGS) != 1:
        raise ValueError('Expected one initial receipt.')
    initial = footprint(root)
    commands = ['remember permanent fixture = SYNTHETIC_01']
    commands.extend(f'correct fixture = SYNTHETIC_{i:02d}' for i in range(2, 21))
    commands.extend(['recall fixture', 'forget fixture', 'recall fixture'])
    rows = []
    for i, cmd in enumerate(commands, 1):
        if i == 11:
            service = configured_service(config, clock=lambda: NOW)
        start = time.perf_counter_ns()
        answer = request(service, i, cmd)
        replied = time.perf_counter_ns()
        if (i == 21 and 'SYNTHETIC_20' not in answer) or (i == 23 and 'No matching active' not in answer):
            raise ValueError('Synthetic read mismatch.')
        removed = 0
        if not cmd.startswith('recall'):
            pin = capture_pin(backup, latest, **FLAGS)
            count = record_generation(service, pin, **FLAGS)
            if count != (2 if i == 1 else 3):
                raise ValueError('Unexpected receipt count.')
            if count == 3:
                report = retire_recorded(service, pin, **FLAGS)
                if report['files_removed'] != 7 or report['retained'] != 2:
                    raise ValueError('Unexpected retirement count.')
                removed = report['bytes_removed']
        done = time.perf_counter_ns()
        with backup._open_backup() as db:
            receipt_bytes, = db.execute('SELECT length(payload) FROM maintenance_receipts').fetchone()
        if not 0 < receipt_bytes <= 36 * 1024:
            raise ValueError('Unexpected sealed queue size.')
        storage = footprint(root)
        if storage['version_dirs'] != 4:
            raise ValueError('Unexpected version count.')
        rows.append(dict(turn=i, action=cmd.split()[0], elapsed_ms=round((replied-start)/1e6, 3),
                         maintenance_ms=round((done-replied)/1e6, 3), retired_bytes=removed,
                         receipt_bytes=receipt_bytes, storage=storage))
    out = restore_pinned(backup, root / 'restored', latest=latest, pin=pin,
                         retrieve_unlock=lambda: service.authority._unlock, clock=lambda: NOW, **FLAGS)
    if not out['quarantined'] or out['active_bindings'] or out['resumed_jobs']:
        raise ValueError('Quarantine required.')
    writes = [r for r in rows if r['action'] != 'recall']
    return dict(synthetic_only=True, network=False, maintained=True, durable_receipts=True, simulated_identity=True,
                setup=initial, write_ms=summary([r['elapsed_ms'] for r in writes]),
                maintenance_ms=summary([r['maintenance_ms'] for r in writes]),
                peak_rss_bytes=peak_rss_bytes(), confirmed=len(rows), rows=rows,
                quarantined_after_run=True, bytes_removed=sum(r['retired_bytes'] for r in rows))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='.receipt-cost-', dir=ROOT) as folder:
        report = run(Path(folder))
    report['script_sha256'] = hashlib.sha256(Path(__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
    print(json.dumps(report))
