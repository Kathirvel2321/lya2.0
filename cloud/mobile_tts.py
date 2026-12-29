"""Public Amy voice, one CPU thread, RAM-only audio. No credentials or network."""
import base64
import ctypes
from functools import lru_cache
import io
import json
from pathlib import Path
import re
import sys
import wave

MODEL=Path('/opt/lya-connect/models/en_US-amy-medium.onnx')
MAX_WAV=180*22050*2+44
MAX_SPAN = 180 if sys.platform == 'win32' else 80
SENTENCES = re.compile(r'(?<!\b[a-z]\.[a-z]\.)(?<!\b(?:mr|ms|dr|no|st)\.)(?<=[.!?…])\s+|\n+', re.I)


def speech_spans(text, *, first_limit=None):
    """Keep natural sentence boundaries and bound each inference on the host."""
    limit = min(first_limit, MAX_SPAN) if first_limit else MAX_SPAN
    for sentence in SENTENCES.split(text):
        remaining = ' '.join(sentence.split())
        if not re.search(r'\w', remaining):
            continue
        while len(remaining) > limit:
            window = remaining[:limit + 1]
            cuts = list(re.finditer(r'[,;:—](?=\s)', window))
            phrase_cut = cuts[-1].end() if cuts else 0
            cut = phrase_cut if phrase_cut >= limit // 3 else window.rfind(' ')
            if cut <= 0:
                cut = limit
            yield remaining[:cut].rstrip(), 45
            remaining = remaining[cut:].lstrip()
            limit = MAX_SPAN
        if remaining:
            yield remaining, 115
            limit = MAX_SPAN


@lru_cache(maxsize=2)
def load_voice(model):
    import onnxruntime as ort
    from piper import PiperVoice
    from piper.config import PiperConfig
    options=ort.SessionOptions();options.intra_op_num_threads=2 if sys.platform == 'win32' else 1;options.inter_op_num_threads=1
    options.enable_cpu_mem_arena=False;options.enable_mem_pattern=False
    options.add_session_config_entry('session.intra_op.allow_spinning','0')
    options.add_session_config_entry('session.inter_op.allow_spinning','0')
    session=ort.InferenceSession(str(model),sess_options=options,providers=['CPUExecutionProvider'])
    config=PiperConfig.from_dict(json.loads(model.with_suffix('.onnx.json').read_text(encoding='utf-8')))
    return PiperVoice(session,config)


def pcm_chunks(text, *, model=MODEL, tamil_model=None, cancelled=None, first_limit=None):
    if type(text) is not str or not 1<=len(text.strip())<=4000:raise ValueError('Reply too long for voice.')
    import numpy as np
    from piper.config import SynthesisConfig
    trim=ctypes.CDLL('libc.so.6').malloc_trim if sys.platform.startswith('linux') else None
    size=0
    config = SynthesisConfig(length_scale=.98, noise_scale=.55, noise_w_scale=.7)
    pause = 0
    for span, pause_after in speech_spans(text, first_limit=first_limit):
        # Return freed neural buffers between spans on this Linux-only worker.
        if cancelled is not None and cancelled.is_set():raise InterruptedError('Cancelled.')
        if trim is not None:trim(0)
        voice = load_voice(tamil_model if tamil_model and re.search(r'[\u0b80-\u0bff]', span) else model)
        for chunk in voice.synthesize(span,config):
            if cancelled is not None and cancelled.is_set():raise InterruptedError('Cancelled.')
            samples=np.asarray(chunk.audio_float_array,dtype=np.float32)
            # Match the desktop's everyday loudness target; keep the same Amy model.
            rms=float(np.sqrt(np.mean(samples*samples))) if samples.size else 0
            if rms>1e-6:
                peak=float(np.max(np.abs(samples)))
                samples=samples*min(4.,10**(-16/20)/rms,.96/peak)
            pcm=bytes(pause)+(samples*32767).astype('<i2').tobytes()
            pause=round(pause_after*22050/1000)*2
            size+=len(pcm)
            if chunk.sample_rate!=22050 or size>MAX_WAV-44:raise ValueError('Reply audio exceeds limit.')
            yield pcm
    if not size:raise ValueError('No reply audio.')


def as_wav(pcm):
    out=io.BytesIO()
    with wave.open(out,'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(22050);f.writeframes(pcm)
    return out.getvalue()


def synthesize(text, *, model=MODEL, tamil_model=None, cancelled=None):
    return as_wav(b''.join(pcm_chunks(text, model=model, tamil_model=tamil_model, cancelled=cancelled)))


def main():
    raw=sys.stdin.buffer.read(24001)
    if len(raw)>24000:raise ValueError('Oversize voice request.')
    packet=json.loads(raw)
    if type(packet) is not dict or set(packet)!={'text'}:raise ValueError('Invalid voice request.')
    audio=synthesize(packet['text'])
    print(json.dumps({'audio':base64.b64encode(audio).decode('ascii')}),flush=True)


if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('LYA reply voice unavailable; details withheld.')
