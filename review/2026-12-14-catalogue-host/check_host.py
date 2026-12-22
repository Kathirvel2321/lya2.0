"""Clean offline CPython recovery. Only disposable synthetic data and local wheels."""
from contextlib import closing
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'review/2026-12-13-catalogue-resources')]
from measure import NOW, OWNER, configured_service, prepare, request
from brain.catalogue_pin import capture_pin
from brain.memory_custody import open_keys
from brain.memory_prototype import SyntheticMemory
from brain.memory_recovery import SyntheticRecovery
from brain.memory_recovery_latest import SyntheticRecoveryLatest
from tools.catalogue_recovery_bundle import build

FLAGS = dict(synthetic_only=True, approved=True)
BASE = HERE / '.trial-runtime/cpython-3.12.14-windows-x86_64-none/python.exe'
MANIFEST = json.loads((HERE / 'bundle.json').read_text(encoding='utf-8'))
CATALOGUE = Path('encrypted/catalogue.sqlite')
WITNESS = Path('witness/latest.sqlite')
ASK = b'{"state":"unlock_required"}'
BLOCKED = b'{"state":"blocked"}'
DONE = b'{"state":"quarantined","active_bindings":0,"resumed_jobs":0}'


def encode(obj):
    return json.dumps(obj, allow_nan=False).encode('ascii') + b'\n'


def require(condition):
    if not condition:
        raise AssertionError('Synthetic recovery check failed. Details withheld.')


def environment(home):
    return {key: os.environ[key] for key in ('SystemRoot', 'WINDIR') if key in os.environ} | {
        'TMP': str(home), 'TEMP': str(home), 'TMPDIR': str(home),
    }


def verify_package(path):
    require(hashlib.sha256(path.read_bytes()).hexdigest() == MANIFEST['sha256'])
    with zipfile.ZipFile(path) as archive:
        require(archive.namelist() == sorted(MANIFEST['members']))
        for name, digest in MANIFEST['members'].items():
            require(name.endswith('.py') and hashlib.sha256(archive.read(name)).hexdigest() == digest)


def generate(root):
    """Capture two independent snapshots, then discard the entire writer directory."""
    pins = {}
    with tempfile.TemporaryDirectory(dir=root) as folder:
        src = Path(folder)
        catalogue, witness = src / 'catalogue.sqlite', src / 'latest.sqlite'
        config = prepare(src / 'service', OWNER, clock=lambda: NOW, catalogue_backup=catalogue,
                         latest_store=witness, **FLAGS)
        service = configured_service(config, clock=lambda: NOW)
        authority = service.authority
        unlock = authority._unlock.decode('ascii')
        request(service, 1, 'remember permanent colour = GENERATED_BLUE')
        for version, command in [('corrected', 'correct colour = GENERATED_GREEN'), ('deleted', 'forget colour')]:
            request(service, len(pins) + 2, command)
            pin = capture_pin(authority._catalogue, authority._latest, **FLAGS)
            pins[version] = dict(version=1, now=NOW, **FLAGS, **asdict(pin))
            for db, relative in [(catalogue, CATALOGUE), (witness, WITNESS)]:
                target = root / version / relative
                target.parent.mkdir(parents=True)
                with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as original:
                    with closing(sqlite3.connect(target)) as copy:
                        original.backup(copy)
    require(not src.exists() and pins['corrected'] != pins['deleted'])
    return pins, unlock


class CleanHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory(dir=HERE, prefix='.trial-')))
        cls.env = environment(cls.root)
        cls.archive = cls.root / 'restore.pyz'
        verify_package(HERE / 'restore.pyz')
        shutil.copyfile(HERE / 'restore.pyz', cls.archive)
        require(build(cls.root / 'rebuilt.pyz', **FLAGS) == MANIFEST)
        require(BASE.is_file() and not BASE.resolve().is_relative_to(Path(sys.base_prefix)))
        venv = cls.root / 'env'
        subprocess.run([BASE, '-I', '-B', '-m', 'venv', '--without-pip', venv], check=True,
                       env=cls.env, cwd=cls.root, timeout=45)
        cls.python = venv / 'Scripts/python.exe'
        subprocess.run([sys.executable, '-I', '-B', '-m', 'pip', '--isolated', '--python', cls.python,
                        'install', '--no-index', '--find-links', HERE / 'wheels', '--no-cache-dir',
                        '--no-compile', '--only-binary=:all:', '--require-hashes', '-r', HERE / 'windows-recovery.txt'],
                       env=cls.env, cwd=cls.root, check=True, timeout=60, stdout=subprocess.DEVNULL)
        check = ("import sys,importlib.util;from pathlib import Path;from importlib.metadata import distributions;"
                 "assert Path(sys.base_prefix).resolve()==Path(sys.argv[1]).resolve();"
                 "assert importlib.util.find_spec('brain') is None;"
                 "assert {d.name.lower() for d in distributions()}=={'cryptography','cffi','pycparser','sqlcipher3'}")
        subprocess.run([cls.python, '-I', '-B', '-c', check, BASE.parent], env=cls.env,
                       cwd=cls.root, check=True, timeout=20)
        cls.pins, cls.unlock = generate(cls.root)

    def workspace(self, version='deleted'):
        home = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.root)))
        for path in (CATALOGUE, WITNESS):
            (home / path.parent).mkdir()
            shutil.copyfile(self.root / version / path, home / path)
        return home

    def launch(self, home, first, second=None, *, success=False, program=None, isolated=True,
               extra=(), python=None, before_unlock=None):
        verify_package(self.archive)
        args = [python or self.python, '-B', *(['-I'] if isolated else []), program or self.archive, *extra]
        with subprocess.Popen(args, cwd=home, env=self.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            timer = threading.Timer(35, process.kill)
            timer.start()
            try:
                try:
                    process.stdin.write(first)
                    process.stdin.flush()
                except BrokenPipeError:
                    pass
                reply = process.stdout.readline(256).rstrip(b'\r\n')
                if reply == ASK and second is not None:
                    if before_unlock is not None:
                        before_unlock()
                    process.stdin.write(second)
                process.stdin.close()
                rest = process.stdout.read(512).splitlines()
                errors = process.stderr.read(512)
                code = process.wait(timeout=40)
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()
        require(not errors)
        if second is None:
            require(reply == BLOCKED and not rest and code == 1)
        else:
            require(reply == ASK and rest == [DONE if success else BLOCKED] and code == (0 if success else 1))

    def check_restore(self, version):
        home = self.workspace(version)
        packet = self.pins[version]
        # An import from this directory would make the restore fail.
        (home / 'brain.py').write_text('raise RuntimeError("loose import")', encoding='ascii')
        self.launch(home, encode(packet), encode(dict(unlock=self.unlock)), success=True)
        result = home / 'quarantine'
        target = result / 'quarantine.sqlite'
        self.assertFalse((result / 'RECOVERY-INCOMPLETE').exists())
        self.assertFalse((result / 'shared-memory.local.json').exists())
        self.assertTrue(target.is_file())
        raw = target.read_bytes()
        require(not raw.startswith(b'SQLite format 3') and b'GENERATED_' not in raw)
        pin = SyntheticRecoveryLatest(home / WITNESS, synthetic_only=True).head(packet['lineage']).pins
        keys = open_keys(result / 'keys.enc', self.unlock.encode('ascii'), lineage=packet['lineage'],
                         trusted_digest=pin.keys_digest, **FLAGS)
        memory = SyntheticMemory(target, encryption_key=keys.storage_key, clock=lambda: NOW, synthetic_only=True)
        with closing(memory._connect(read_only=True)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM bindings').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM outbox').fetchone()[0], 0)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            rows = db.execute('SELECT revision,deleted,value FROM memories').fetchall()
            require(len(rows) == 1)
            revision, deleted, value = rows[0]
            if version == 'deleted':
                require((revision, deleted, value) == (3, 1, None))
            else:
                require((revision, deleted) == (2, 0) and json.loads(value) == {'text': 'GENERATED_GREEN'})
        self.launch(home, encode(packet))
        require(target.read_bytes() == raw)

    def test_corrected(self):
        self.check_restore('corrected')

    def test_deleted(self):
        self.check_restore('deleted')

    def test_newer_witness_arrives_during_unlock(self):
        home = self.workspace('corrected')

        def publish_deletion():
            shutil.copyfile(self.root / 'deleted' / WITNESS, home / WITNESS)

        self.launch(home, encode(self.pins['corrected']), encode(dict(unlock=self.unlock)),
                    before_unlock=publish_deletion)
        self.assertFalse((home / 'quarantine').exists())
        require((home / WITNESS).read_bytes() == (self.root / 'deleted' / WITNESS).read_bytes())

    def test_fingerprint_and_builder_guards(self):
        program = self.root / 'modified.pyz'
        program.write_bytes(self.archive.read_bytes() + b'altered')
        with self.assertRaises(AssertionError):
            verify_package(program)
        with self.assertRaises(FileExistsError):
            build(program, **FLAGS)
        refused = self.root / 'refused.pyz'
        with self.assertRaises(PermissionError):
            build(refused, approved=True, synthetic_only=1)
        self.assertFalse(refused.exists())

    def test_corrupt_ciphertext_never_requests_key(self):
        home = self.workspace()
        with closing(sqlite3.connect(home / CATALOGUE)) as db:
            with db:
                require(db.execute("UPDATE slots SET blob = zeroblob(length(blob))").rowcount == 2)
        self.launch(home, encode(self.pins['deleted']))
        self.assertFalse((home / 'quarantine').exists())

    def test_paired_rollback_and_crossed_stores_never_ask_for_unlock(self):
        pin = encode(self.pins['deleted'])
        for stale in ((CATALOGUE,), (WITNESS,), (CATALOGUE, WITNESS)):
            home = self.workspace()
            for path in stale:
                shutil.copyfile(self.root / 'corrected' / path, home / path)
            self.launch(home, pin)
            self.assertFalse((home / 'quarantine').exists())

    def test_invalid_envelopes_and_approval(self):
        home = self.workspace()
        packet = self.pins['deleted']
        for bad in [dict(approved=1), dict(synthetic_only=False), dict(version=True),
                    dict(now=False), dict(now=-1), dict(extra='SAMPLE'), dict(envelope_sha256='0'*64)]:
            self.launch(home, encode(packet | bad))
        for bad in (b'\xff\n', b'{' + b'a'*1024 + b'\n', b'{"approved":false,' + encode(packet)[1:]):
            self.launch(home, bad)
        self.assertFalse((home / 'quarantine').exists())

    def test_wrong_key_or_bad_second_record(self):
        home = self.workspace()
        for bad in (encode(dict(unlock=SyntheticRecovery.new_key().decode('ascii'))),
                    encode(dict(unlock='SAMPLE')), encode(dict(unlock=self.unlock)) + b'{}\n',
                    b'{"unlock":"SAMPLE","unlock":"SAMPLE"}\n'):
            self.launch(home, encode(self.pins['deleted']), bad)
            self.assertFalse((home / 'quarantine').exists())

    def test_missing_dependency_and_loose_execution(self):
        home = self.workspace()
        first = encode(self.pins['deleted'])
        self.launch(home, first, python=BASE)
        self.launch(home, first, program=ROOT / 'tools/catalogue_recovery_host.py')
        self.launch(home, first, isolated=False)
        self.launch(home, first, extra=('SAMPLE',))

    def test_linked_and_unfinished_copies(self):
        first = encode(self.pins['deleted'])
        for path in (CATALOGUE, WITNESS):
            home = self.workspace()
            os.link(home / path, home / 'duplicate')
            self.launch(home, first)
            self.assertFalse((home / 'quarantine').exists())
            home = self.workspace()
            (home / path).with_suffix('.sqlite-wal').touch()
            self.launch(home, first)
            self.assertFalse((home / 'quarantine').exists())


if __name__ == '__main__':
    unittest.main()
