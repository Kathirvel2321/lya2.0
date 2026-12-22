"""Validate generated phone audio packets and estimate a zero-decode-cost playback timeline."""
from array import array
import base64
import binascii
import json
import math
import struct
import sys

MAX_LINE, SAMPLE_RATE, BYTE_RATE, MAX_CLIPS = 2 * 1024 * 1024, 22050, 44100, 24
MAX_PCM_BYTES = 180 * BYTE_RATE
WAV_HDR = struct.Struct("<4sI4s4sIHHIIHH4sI")


def _no_dups(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _no_const(_: str) -> object:
    raise ValueError("invalid constant")


def _read_line(reply, elapsed_ms, prev_ms: float) -> tuple[bytes | None, float]:
    raw = reply.readline(MAX_LINE)
    t = elapsed_ms()
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < prev_ms:
        raise ValueError("invalid timestamp")
    if not isinstance(raw, (bytes, bytearray)):
        raise ValueError("invalid line")
    data = bytes(raw)
    if not data:
        return None, t
    if len(data) > MAX_LINE or not data.endswith(b"\n") or b"\r" in data:
        raise ValueError("invalid framing")
    return data[:-1], t


def _parse_json(line: bytes) -> dict[str, object]:
    try:
        obj = json.loads(line.decode("utf-8", "strict"), object_pairs_hook=_no_dups, parse_constant=_no_const)
    except (ValueError, RecursionError):
        raise ValueError("invalid json") from None
    if not isinstance(obj, dict):
        raise ValueError("invalid json object")
    return obj


def _decode_wav(b64_text: str) -> tuple[int, int, bool]:
    try:
        raw_b64 = b64_text.encode("ascii")
        wav = base64.b64decode(raw_b64, validate=True)
    except (UnicodeEncodeError, binascii.Error):
        raise ValueError("invalid base64") from None
    if base64.b64encode(wav) != raw_b64 or len(wav) < 44:
        raise ValueError("invalid audio")
    riff, rsz, wid, fid, fsz, afmt, ch, sr, br, ba, bps, did, dsz = WAV_HDR.unpack_from(wav, 0)
    pcm_len = len(wav) - 44
    if ((riff, wid, fid, fsz, afmt, ch, sr, br, ba, bps, did) != (b"RIFF", b"WAVE", b"fmt ", 16, 1, 1, SAMPLE_RATE, BYTE_RATE, 2, 16, b"data")
            or dsz != pcm_len or rsz != 36 + dsz or dsz == 0 or dsz % 2):
        raise ValueError("invalid wav")
    samples = array("h")
    samples.frombytes(memoryview(wav)[44:])
    if sys.byteorder != "little":
        samples.byteswap()
    return pcm_len, samples.count(32767) + samples.count(-32768), samples.count(0) != len(samples)


def read_voice(reply, request_id, expected_text, elapsed_ms):
    if type(getattr(reply, "status", None)) is not int or reply.status != 200:
        raise ValueError("invalid status")
    ct = reply.getheader("Content-Type")
    if not isinstance(ct, str):
        raise ValueError("invalid content-type")
    parts = [p.strip().lower() for p in ct.split(";")]
    if parts[0] != "application/x-ndjson" or not all(p in ("charset=utf-8", 'charset="utf-8"') for p in parts[1:]):
        raise ValueError("invalid content-type")
    line, text_ms = _read_line(reply, elapsed_ms, 0.0)
    if line is None:
        raise ValueError("missing header")
    head = _parse_json(line)
    if (set(head) != {"id", "text"} or type(head["id"]) is not type(request_id) or head["id"] != request_id
            or type(head["text"]) is not str or head["text"] != expected_text):
        raise ValueError("invalid header")
    prev_ms, clips, pcm_bytes, clipped_samples = text_ms, 0, 0, 0
    first_audio_ms = last_audio_ms = stall_ms = play_cursor = 0.0
    has_signal = False
    while True:
        line, t = _read_line(reply, elapsed_ms, prev_ms)
        prev_ms = t
        if line is None:
            raise ValueError("unexpected eof")
        obj = _parse_json(line)
        keys = set(obj)
        if keys == {"done", "voice_unavailable"}:
            if obj["done"] is not True or obj["voice_unavailable"] is not False or clips == 0:
                raise ValueError("invalid footer")
            tail, total_ms = _read_line(reply, elapsed_ms, prev_ms)
            if tail is not None:
                raise ValueError("trailing data")
            break
        if keys != {"audio"} or type(obj["audio"]) is not str or clips >= MAX_CLIPS:
            raise ValueError("invalid packet")
        plen, clipped, sig = _decode_wav(obj["audio"])
        pcm_bytes += plen
        if pcm_bytes > MAX_PCM_BYTES:
            raise ValueError("duration exceeded")
        clips, clipped_samples, has_signal = clips + 1, clipped_samples + clipped, has_signal or sig
        dur_ms = plen * 1000.0 / BYTE_RATE
        if clips == 1:
            first_audio_ms = play_cursor = t
        elif t > play_cursor:
            stall_ms += t - play_cursor
            play_cursor = t
        play_cursor += dur_ms
        last_audio_ms = t
    if not has_signal:
        raise ValueError("silent stream")
    return {
        "text_ms": text_ms, "first_audio_ms": first_audio_ms, "last_audio_ms": last_audio_ms,
        "total_ms": total_ms, "clips": clips, "audio_ms": pcm_bytes * 1000.0 / BYTE_RATE,
        "stall_ms": stall_ms, "simulated_end_ms": play_cursor,
        "clipped_samples": clipped_samples, "pcm_bytes": pcm_bytes,
    }


def read_buffered(reply, request_id, expected_text, elapsed_ms):
    """The non-streamed phone route sends text and WAV together as one JSON body."""
    if reply.status != 200 or reply.getheader("Content-Type") != "application/json":
        raise ValueError("Unexpected buffered response.")
    limit = 11 * 1024 * 1024
    raw = reply.read(limit + 1)
    t = elapsed_ms()
    if len(raw) > limit or type(t) not in (int, float) or not math.isfinite(t) or t < 0:
        raise ValueError("Invalid buffered length or time.")
    packet = _parse_json(raw)
    if (set(packet) != {"id", "text", "audio"} or packet["id"] != request_id or
            packet["text"] != expected_text or type(packet["audio"]) is not str):
        raise ValueError("Unexpected buffered payload.")
    size, clipped, signal = _decode_wav(packet["audio"])
    if not signal or size > MAX_PCM_BYTES:
        raise ValueError("Invalid clip.")
    duration = size * 1000 / BYTE_RATE
    return {"text_ms": t, "first_audio_ms": t, "last_audio_ms": t, "total_ms": t,
            "clips": 1, "audio_ms": duration, "stall_ms": 0, "simulated_end_ms": t + duration,
            "clipped_samples": clipped, "pcm_bytes": size}
