"""Fast private English recognition: Parakeet TDT 0.6B v2 on this laptop's CPU.

The model runs in its own process because sherpa-onnx and Piper each bring an
onnxruntime library, which Windows can confuse inside one process. Audio passes
through a pipe in memory. Nothing is saved, sent or downloaded here.
"""
import io
import json
import os
from pathlib import Path
import queue
import struct
import subprocess
import sys
import threading
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = ROOT / 'models/speech/parakeet-tdt-v2'
FILES = ('encoder.int8.onnx', 'decoder.int8.onnx', 'joiner.int8.onnx', 'tokens.txt')
START_TIMEOUT = 60
DECODE_TIMEOUT = 45
MAX_PCM = 120 * 32000
MIN_PCM = 6400  # The model fails or guesses on less than 0.2 seconds.
# Mean token log-probability. Clear synthetic questions stayed above -0.11 and
# badly garbled ones fell below -0.25. A rejection heuristic, not proof.
MIN_CONFIDENCE = -0.3


def model_path():
    return Path(os.environ.get('LYA_PARAKEET_MODEL') or DEFAULT_MODEL)


def available():
    from importlib.util import find_spec
    return all((model_path() / name).is_file() for name in FILES) and find_spec('sherpa_onnx') is not None


class Worker:
    def __init__(self, folder):
        executable = Path(sys.executable)
        if executable.name.lower() == 'pythonw.exe' and executable.with_name('python.exe').is_file():
            executable = executable.with_name('python.exe')
        self.replies, self.number = queue.Queue(), 0
        self.process = subprocess.Popen(
            [str(executable), '-B', str(Path(__file__).resolve()), str(folder)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self._wait(0, START_TIMEOUT, None)
        except BaseException:
            self.close()
            raise

    def _read(self):
        for line in self.process.stdout:
            try:
                self.replies.put(json.loads(line))
            except ValueError:
                break
        self.replies.put(None)

    def _wait(self, number, timeout, cancelled):
        deadline = time.monotonic() + timeout
        while True:
            if cancelled is not None and cancelled.is_set():
                raise InterruptedError('Cancelled.')
            try:
                reply = self.replies.get(timeout=.05)
            except queue.Empty:
                if time.monotonic() >= deadline:
                    raise RuntimeError('Local hearing took too long.') from None
                continue
            if reply is None:
                raise RuntimeError('Local hearing stopped.')
            if reply.get('id') == number:  # Older cancelled answers are discarded.
                return reply

    def decode(self, pcm, cancelled):
        self.number += 1
        try:
            self.process.stdin.write(struct.pack('<II', self.number, len(pcm)) + pcm)
            self.process.stdin.flush()
        except OSError:
            raise RuntimeError('Local hearing stopped.') from None
        return self._wait(self.number, DECODE_TIMEOUT, cancelled)

    def close(self):
        try:
            self.process.stdin.close()
        except OSError:
            pass
        self.process.kill()
        self.process.wait()


_lock = threading.Lock()
_worker = None


def _ready():
    global _worker
    if _worker is None or _worker.process.poll() is not None:
        if not available():
            raise RuntimeError('The local Parakeet model is not installed.')
        _worker = Worker(model_path())
    return _worker


def load():
    """Start the model before the first question."""
    with _lock:
        _ready()


def _drop():
    """Forget a stopped worker so the next question starts a fresh one."""
    global _worker
    if _worker is not None:
        _worker.close()
        _worker = None


def close():
    with _lock:
        _drop()


def transcribe(wav_bytes, cancelled=None):
    from audio.voice import RecognitionUncertain
    with wave.open(io.BytesIO(wav_bytes), 'rb') as sound:
        if (sound.getframerate(), sound.getnchannels(), sound.getsampwidth()) != (16000, 1, 2):
            raise ValueError('Local hearing needs mono 16 kHz PCM16 audio.')
        pcm = sound.readframes(sound.getnframes())
    if len(pcm) > MAX_PCM:
        raise ValueError('Question exceeds 120 seconds.')
    if len(pcm) < MIN_PCM:
        raise RecognitionUncertain('That was too short to understand.')
    with _lock:
        try:
            reply = _ready().decode(pcm, cancelled)
        except RuntimeError:
            _drop()
            raise
    text = reply.get('text', '').strip()
    if not text or reply.get('confidence', 0) < MIN_CONFIDENCE:
        raise RecognitionUncertain('Please repeat the question; local recognition was uncertain.', text)
    return text


def serve(folder):
    import numpy as np
    import sherpa_onnx
    output = os.fdopen(os.dup(1), 'w', encoding='ascii')
    os.dup2(2, 1)  # Library messages must never mix with replies.
    model = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(folder / FILES[0]), decoder=str(folder / FILES[1]), joiner=str(folder / FILES[2]),
        tokens=str(folder / FILES[3]), num_threads=min(4, os.cpu_count() or 1), model_type='nemo_transducer')

    def decode(samples):
        stream = model.create_stream()
        stream.accept_waveform(16000, samples)
        model.decode_stream(stream)
        scores = list(getattr(stream.result, 'ys_log_probs', None) or [])
        return stream.result.text, sum(scores) / len(scores) if scores else 0

    def say(packet):
        output.write(json.dumps(packet) + '\n')
        output.flush()

    decode(np.zeros(16000, dtype=np.float32))  # The first run is slower; spend it before a question.
    say({'id': 0})
    source = sys.stdin.buffer
    while len(header := source.read(8)) == 8:
        number, size = struct.unpack('<II', header)
        if size > MAX_PCM or len(pcm := source.read(size)) != size:
            return
        try:
            text, confidence = decode(np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768)
            say({'id': number, 'text': text, 'confidence': confidence})
        except Exception:
            say({'id': number, 'text': ''})


if __name__ == '__main__':
    sys.path[0] = str(ROOT)  # Never import this folder's modules by bare name.
    serve(Path(sys.argv[1]))
