"""Allowlisted, code-only ZIP application for the current synthetic catalogue format."""
import hashlib
from pathlib import Path
import zipfile

from brain.memory_custody import _approval
from brain.memory_prototype import _unlinked
from brain.memory_recovery import _publish


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    'brain/catalogue_pin.py', 'brain/conversation.py', 'brain/memory_authority.py',
    'brain/memory_authority_transfer.py', 'brain/memory_catalogue_backup.py',
    'brain/memory_custody.py', 'brain/memory_prototype.py',
    'brain/memory_publication_authority.py', 'brain/memory_recovery.py',
    'brain/memory_recovery_latest.py', 'brain/memory_recovery_pack.py',
    'brain/memory_recovery_trust.py', 'brain/memory_repository.py',
)
ENTRY = 'tools/catalogue_recovery_host.py'


def build(destination, *, synthetic_only=False, approved=False):
    """Build once to a new name. The returned digest needs separate trusted custody."""
    _approval(synthetic_only, approved, lambda: False)
    files = {'brain/__init__.py': b''}
    for name in (*SOURCES, ENTRY):
        path = ROOT / name
        _unlinked(path)
        if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 512 * 1024:
            raise ValueError('Unexpected source file.')
        content = path.read_bytes().replace(b'\r\n', b'\n')
        compile(content, name, 'exec', dont_inherit=True)
        files['__main__.py' if name == ENTRY else name] = content

    def verify(path):
        with zipfile.ZipFile(path) as archive:
            if archive.namelist() != sorted(files) or any(archive.read(k) != v for k, v in files.items()):
                raise ValueError('Recovery code readback failed.')

    def write(path):
        with zipfile.ZipFile(path, 'x') as archive:
            for name, data in sorted(files.items()):
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, data)
        verify(path)

    _publish(destination, write, lambda: False)
    verify(destination)
    data = Path(destination).read_bytes()
    return dict(synthetic_only=True, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                members={name: hashlib.sha256(files[name]).hexdigest() for name in sorted(files)})
