"""One temporary synthetic demo per run. No client, credentials, sensors or network."""
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'review/2026-10-12-memory-hardening/.drivers'),
                str(Path(__file__).resolve().parent)]
from brain.conversation import Context, PublicTurn
from cloud.shared_memory import configured_service
from tools.prepare_shared_memory import prepare
from metrics import footprint, peak_rss_bytes

NOW = 2_000_000_000.0
OWNER = '1' * 64


def request(service, number, command):
    context = Context(OWNER, 'phone' if number % 2 else 'laptop', '2' * 64, OWNER, NOW + 300, True)
    turn = PublicTurn(f'{number:032x}', 'shared memory demo: ' + command, context,
                      time.monotonic() + 30, lambda: context, lambda: NOW, threading.Event())
    reply = service.respond(turn)
    if reply['publication_confirmed'] is not True:
        raise ValueError('Publication missing.')
    return reply['text']


def summary(values):
    return dict(count=len(values), p50=round(statistics.median(values), 3),
                p95=sorted(values)[math.ceil(.95 * len(values)) - 1])


def run(root):
    config = prepare(root / 'source', OWNER, approved=True, synthetic_only=True, clock=lambda: NOW,
                     catalogue_backup=root / 'backup.sqlite', latest_store=root / 'latest.sqlite')
    service = configured_service(config, clock=lambda: NOW)
    initial = footprint(root)
    rows = []
    commands = ['remember permanent fixture = SYNTHETIC_01']
    commands.extend(f'correct fixture = SYNTHETIC_{i:02d}' for i in range(2, 21))
    commands.extend(['recall fixture', 'forget fixture', 'recall fixture'])
    for i, cmd in enumerate(commands, 1):
        if i == 11:
            service = configured_service(config, clock=lambda: NOW)
        start_cpu = time.process_time_ns()
        start = time.perf_counter_ns()
        answer = request(service, i, cmd)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        cpu = (time.process_time_ns() - start_cpu) / 1e6
        if (i == 21 and 'SYNTHETIC_20' not in answer) or (i == 23 and 'No matching active' not in answer):
            raise ValueError('Synthetic read mismatch.')
        rows.append(dict(turn=i, action=cmd.split()[0], elapsed_ms=round(elapsed, 3),
                         cpu_ms=round(cpu, 3), storage=footprint(root)))
    service.authority._catalogue.read(service.authority._latest)
    writes = [r for r in rows if r['action'] != 'recall']
    return dict(synthetic_only=True, maintained=False, network=False, simulated_identity=True,
                setup=initial, write_ms=summary([r['elapsed_ms'] for r in writes]),
                write_cpu_ms=summary([r['cpu_ms'] for r in writes]), peak_rss_bytes=peak_rss_bytes(),
                confirmed=len(rows), rows=rows)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='.catalogue-metrics-', dir=ROOT) as folder:
        report = run(Path(folder))
    report['script_sha256'] = hashlib.sha256(Path(__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
    print(json.dumps(report))
