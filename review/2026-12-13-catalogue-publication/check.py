"""Run only the reviewed synthetic client and catalogue tests. Print content-free results."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [
    'brain/memory_catalogue_backup.py', 'brain/memory_authority_transfer.py',
    'brain/memory_publication_authority.py', 'brain/memory_recovery_latest.py',
    'brain/memory_authority.py', 'brain/shared_memory.py', 'cloud/mobile.py',
    'cloud/shared_memory.py', 'tools/prepare_shared_memory.py',
    'test_memory_catalogue_backup.py', 'test_shared_memory_http.py', 'test_shared_memory.py',
    'review/2026-12-13-catalogue-publication/check.py',
]
SELECTION = [
    'test_memory_catalogue_backup.CatalogueSetupChecks',
    'test_memory_catalogue_backup.CatalogueIntegrationChecks',
    'test_shared_memory_http.SharedMemoryHTTPChecks',
    'test_shared_memory.SharedMemoryChecks',
]


def hashes():
    return {name: hashlib.sha256((ROOT / name).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
            for name in SOURCES}


def main():
    sys.path[:0] = [str(ROOT), str(ROOT / 'review/2026-10-12-memory-hardening/.drivers')]
    before = hashes()
    start = time.perf_counter()
    groups = []
    previous = tempfile.tempdir
    with tempfile.TemporaryDirectory(prefix='.catalogue-', dir=ROOT) as directory:
        tempfile.tempdir = directory
        try:
            for name in SELECTION:
                suite = unittest.defaultTestLoader.loadTestsFromName(name)
                result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
                failures = [case.id() for case, _ in result.errors + result.failures]
                groups.append(dict(selection=name, tests=result.testsRun, failed=failures,
                                   skipped=len(result.skipped), passed=bool(result.testsRun)
                                   and result.wasSuccessful() and not result.skipped))
                print(name, result.testsRun, 'passed' if groups[-1]['passed'] else 'failed',
                      file=sys.stderr, flush=True)
        finally:
            tempfile.tempdir = previous
    unchanged = before == hashes()
    passed = unchanged and all(group['passed'] for group in groups)
    print(json.dumps(dict(passed=passed, synthetic_only=True, loopback=True, independent_host=False,
                          duration_seconds=round(time.perf_counter() - start, 3), groups=groups,
                          hashes_unchanged=unchanged, sha256_lf=before), indent=2))
    return int(not passed)


if __name__ == '__main__':
    sys.exit(main())
