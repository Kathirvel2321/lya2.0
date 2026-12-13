"""Replay generated phrases through the current phone gate and local voice models."""
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import wave

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from audio import local_whisper
from audio.voice import RecognitionUncertain
from cloud.mobile_tts import load_voice, pcm_chunks, synthesize


RATE = 16_000
VOICE = ROOT / 'models/voice'
FOREGROUND = 'Please move the meeting to Friday afternoon.'
BACKGROUND = 'The blue bicycle is parked outside the station.'


def speech(text, model, target_rms):
    with wave.open(io.BytesIO(synthesize(text, model=model)), 'rb') as audio:
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2') / 32768
        positions = np.arange(round(len(samples) * RATE / audio.getframerate()))
        pcm = np.interp(positions * audio.getframerate() / RATE, np.arange(len(samples)), samples)
    return pcm * (target_rms / np.sqrt(np.mean(pcm**2)))


def replay_gate(cases):
    script = """
const fs = require('node:fs');
const vm = require('node:vm');
const page = fs.readFileSync('cloud/mobile.html', 'utf8');
const first = page.indexOf('class TurnEnd');
const last = page.indexOf('async function beginConversation', first);
const TurnEnd = vm.runInNewContext(page.slice(first, last) + '\\nTurnEnd', { laptop: true });
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
function replay(levels, adaptive) {
  const gate = new TurnEnd(0, adaptive);
  for (const [index, level] of levels.entries()) {
    const now = (index + 1) * 80;
    if (gate.feed(level, now) === 'end') {
      return { began_ms: gate.first, submitted_ms: now, trailing_wait_ms: now - gate.last };
    }
  }
  return { submitted_ms: null, active_at_end: gate.active };
}
const output = {};
for (const [name, levels] of Object.entries(input)) {
  output[name] = { non_adaptive: replay(levels, false), current_phone: replay(levels, true) };
}
process.stdout.write(JSON.stringify(output));
"""
    step = RATE * 80 // 1000
    window = round(RATE * 2048 / 48000)
    levels = {
        name: [float(np.sqrt(np.mean(samples[end - window:end]**2)))
               for end in range(step, len(samples) + 1, step)]
        for name, samples in cases.items()
    }
    process = subprocess.run(['node', '-e', script], cwd=ROOT, input=json.dumps(levels),
                             capture_output=True, text=True, check=True)
    return json.loads(process.stdout)


def recognize(samples, gate):
    start = max(0, gate['began_ms'] - 650) * RATE // 1000
    end = gate['submitted_ms'] * RATE // 1000
    clip = samples[start:end]
    packet = io.BytesIO()
    with wave.open(packet, 'wb') as wav:
        wav.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        wav.writeframes((np.clip(clip, -1, 1) * 32767).astype('<i2').tobytes())

    started = time.perf_counter()
    try:
        text = local_whisper.transcribe(packet.getvalue())
    except RecognitionUncertain:
        text = None
    return {'transcript': text, 'clip_ms': round(len(clip) * 1000 / RATE),
            'decode_ms': round((time.perf_counter() - started) * 1000)}


def main():
    amy = VOICE / 'en_US-amy-medium.onnx'
    ljspeech = VOICE / 'en_US-ljspeech-medium.onnx'
    foreground = speech(FOREGROUND, amy, .05)
    background = speech(BACKGROUND, ljspeech, .032)
    clock = np.arange(10 * RATE) / RATE
    floor = .0015 * np.sin(2 * np.pi * 113 * clock)
    fan = floor.copy()
    fan[2 * RATE:] += .014 * np.sin(2 * np.pi * 157 * clock[2 * RATE:])
    quiet_phrase, nearby_phrase, overlapping = floor.copy(), fan.copy(), fan.copy()
    onset = int(2.8 * RATE)
    quiet_phrase[onset:onset + len(foreground)] += foreground
    nearby_phrase[onset:onset + len(background)] += background
    overlapping[:] = nearby_phrase
    onset += int(.16 * RATE)
    overlapping[onset:onset + len(foreground)] += foreground

    cases = {'steady_fan': fan, 'foreground_only': quiet_phrase,
             'nearby_speech_only': nearby_phrase, 'overlap': overlapping}
    results = replay_gate(cases)

    local_whisper.load(str(local_whisper.model_path()))
    for name, samples in cases.items():
        result = results[name]
        gate = result['current_phone']
        if gate['submitted_ms'] is not None:
            result['current_whisper'] = recognize(samples, gate)

    load_voice(amy)
    started = time.perf_counter()
    chunks = pcm_chunks('The first section is ready. The second section is also useful. Here is the final section.', model=amy)
    first = next(chunks)
    first_ms = round((time.perf_counter() - started) * 1000)
    remaining = list(chunks)
    assert first and remaining
    audio = {'first_pcm_ms': first_ms, 'full_pcm_ms': round((time.perf_counter() - started) * 1000),
             'chunks': 1 + len(remaining)}
    print(json.dumps({'fixtures': {'foreground': FOREGROUND, 'background': BACKGROUND},
                      'cases': results, 'amy': audio}, indent=2))


if __name__ == '__main__':
    main()
