"""Download and verify the public Parakeet speech model for on-laptop hearing.

Run once with the Python that runs LYA. It never reads the microphone. The
archive is about 460 MB; the installed model uses about 630 MB of disk and
about 1 GB of memory while LYA is listening.
"""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio import local_parakeet

NAME = 'sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8'
URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/' + NAME + '.tar.bz2'
SHA256 = {
    'encoder.int8.onnx': '92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b',
    'decoder.int8.onnx': '4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41',
    'joiner.int8.onnx': '77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428',
    'tokens.txt': 'ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d',
}
NOTICE = ('Parakeet TDT 0.6B v2 by NVIDIA, licensed CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/).\n'
          'Converted and quantized to int8 by the sherpa-onnx project.\n' + URL + '\n')


def digest(path):
    with open(path, 'rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def install(archive, target):
    """Copy only the four expected files, each checked before it becomes active."""
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, 'r:bz2') as bundle:
        for name, expected in SHA256.items():
            source = bundle.extractfile(NAME + '/' + name)
            part = target / (name + '.part')
            try:
                with part.open('wb') as output:
                    shutil.copyfileobj(source, output, 1 << 20)
                if digest(part) != expected:
                    raise RuntimeError('Model integrity check failed: ' + name)
                os.replace(part, target / name)
            finally:
                part.unlink(missing_ok=True)
    (target / 'NOTICE.txt').write_text(NOTICE, encoding='utf-8')


def main():
    from importlib.util import find_spec
    if find_spec('sherpa_onnx') is None:
        print('Install the speech library first:\n  "' + sys.executable + '" -m pip install sherpa-onnx==2.0.4')
        return 1
    target = local_parakeet.model_path()
    if all((target / name).is_file() and digest(target / name) == value for name, value in SHA256.items()):
        print('Fast hearing is already installed: ' + str(target))
        return 0
    with tempfile.TemporaryDirectory(prefix='lya-hearing-') as folder:
        archive = Path(folder) / 'model.tar.bz2'
        print('Downloading the public speech model (about 460 MB)...', flush=True)
        with urllib.request.urlopen(URL, timeout=60) as source, archive.open('wb') as output:
            shutil.copyfileobj(source, output, 1 << 20)
        print('Checking and installing...', flush=True)
        install(archive, target)
    print('Fast hearing is ready: ' + str(target) + '\nRestart LYA and LYA Phone Chat to use it.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
