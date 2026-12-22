import base64
import io
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_packets
from voice_packets import read_voice, read_buffered

def make_wav(samples, channels=1, rate=22050, width=2):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(samples)}{'h' if width == 2 else 'B'}", *samples))
    return buf.getvalue()

def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")

def ndjson(*objs) -> list[bytes]:
    return [json.dumps(o).encode("utf-8") + b"\n" for o in objs]

class FakeReply:
    def __init__(self, lines, status=200, content_type="application/x-ndjson", on_read=None):
        self.status, self._ct, self._lines, self._on_read = status, content_type, list(lines), on_read
    def getheader(self, name):
        return self._ct if name.lower() == "content-type" else None
    def readline(self, maxbytes=-1):
        if self._on_read:
            self._on_read()
        if not self._lines:
            return b""
        line = self._lines.pop(0)
        if 0 <= maxbytes < len(line):
            self._lines.insert(0, line[maxbytes:])
            return line[:maxbytes]
        return line

class TestVoicePackets(unittest.TestCase):
    def test_spelling_classification_never_masks_other_mismatches(self):
        from local_turn import classify, edit_count, normalized
        original = normalized("What color are the garden pots?")
        spelling = normalized("What colour are the garden pots?")
        self.assertEqual(classify(original), "exact")
        self.assertEqual(classify(spelling), "alternate_spelling")
        self.assertEqual(edit_count(original, spelling), 1)
        self.assertEqual(classify(normalized("What colour are the garden dots?")), "other")
        self.assertEqual(classify([]), "uncertain")

    def test_synthetic_word_distance_counts_substitution_insertion_and_omission(self):
        from local_turn import edit_count, normalized
        question = normalized("Where are the green pots?")
        for candidate, errors in [
            ("WHERE are the green pots.", 0), ("Where are the green dots?", 1),
            ("Where are the tall green pots?", 1), ("Where are the pots?", 1),
            ("Where are the dots?", 2), ("", 5),
        ]:
            self.assertEqual(edit_count(question, normalized(candidate)), errors)

    def test_latency_summary_keeps_failed_attempts_out_of_completed_times(self):
        from benchmark import summarize
        rows = [{"first_audio_ms": 12}, {"failed": "uncertain"}, {"first_audio_ms": 8}]
        self.assertEqual(summarize(rows), {"attempts": 3, "recognized": 2,
                                           "first_audio_ms": {"median": 10, "p95": 12}})
        self.assertEqual(summarize(rows[1:2]), {"attempts": 1, "recognized": 0})

    def test_valid_lateness_underflow_and_clipping(self):
        c1 = make_wav([32767, -32768, 500] + [100] * 4407)
        c2 = make_wav([0] * 2205)
        c3 = make_wav([250] * 2205)
        lines = ndjson({"id": "r1", "text": "hi"}, {"audio": b64(c1)}, {"audio": b64(c2)}, {"audio": b64(c3)}, {"done": True, "voice_unavailable": False})
        ticks = iter([15, 50, 200, 500, 550, 620])
        res = read_voice(FakeReply(lines), "r1", "hi", lambda: next(ticks))
        self.assertEqual(res, {"text_ms": 15, "first_audio_ms": 50, "last_audio_ms": 500, "total_ms": 620, "clips": 3, "audio_ms": 400.0, "stall_ms": 150.0, "simulated_end_ms": 600.0, "clipped_samples": 2, "pcm_bytes": 17640})

    def test_timestamp_captured_before_decode(self):
        order, lines = [], ndjson({"id": "r1", "text": "ok"}, {"audio": b64(make_wav([100] * 2205))}, {"done": True, "voice_unavailable": False})
        def tick():
            order.append("tick")
            return order.count("tick") * 10
        original = voice_packets._decode_wav
        def decode(audio):
            order.append("decode")
            return original(audio)
        with patch.object(voice_packets, "_decode_wav", decode):
            res = read_voice(FakeReply(lines, on_read=lambda: order.append("read")), "r1", "ok", tick)
        self.assertEqual(order, ["read", "tick", "read", "tick", "decode", "read", "tick", "read", "tick"])
        self.assertEqual(res["total_ms"], 40)

    def test_buffered_only_counts_a_complete_valid_answer(self):
        def read(**updates):
            body = {"id": "r", "text": "answer", "audio": b64(make_wav([250] * 2205))}
            reply = FakeReply([], content_type="application/json")
            reply.read = io.BytesIO(json.dumps(body | updates).encode()).read
            return read_buffered(reply, "r", "answer", lambda: 22)
        self.assertEqual(read()["simulated_end_ms"], 122)
        for change in ({"id": "late"}, {"text": "other"}, {"voice_unavailable": True},
                       {"audio": b64(make_wav([0] * 100))}, {"audio": "bad"}):
            with self.assertRaises(ValueError):
                read(**change)

    def test_wrong_format_and_framing(self):
        aud = json.dumps({"audio": b64(make_wav([10] * 100))}).encode() + b"\n"
        hdr, ftr = b'{"id":"SECRET_ID","text":"SECRET_TEXT"}\n', b'{"done":true,"voice_unavailable":false}\n'
        bad = [
            FakeReply([hdr, aud, ftr], status=500),
            FakeReply([hdr, aud, ftr], content_type="application/json"),
            FakeReply([hdr[:-1] + b"\r\n", aud, ftr]),
            FakeReply([b"\xff\n", aud, ftr]),
            FakeReply([b'{"id":"SECRET_ID","id":"SECRET_ID","text":"SECRET_TEXT"}\n', aud, ftr]),
            FakeReply([aud, hdr, ftr]),
            FakeReply([hdr, ftr]),
            FakeReply([hdr] + [aud] * 25 + [ftr]),
            FakeReply([hdr, aud, ftr, b"\n"]),
            FakeReply([hdr, aud, b'{"done":true,"voice_unavailable":true}\n']),
            FakeReply([hdr, b'{"audio":"' + b"A" * (2 * 1024 * 1024) + b'"}\n', ftr]),
            FakeReply([hdr, aud, ftr[:-1]]),
        ]
        for rep in bad:
            with self.assertRaises(ValueError) as ctx:
                read_voice(rep, "SECRET_ID", "SECRET_TEXT", lambda: 1)
            self.assertNotIn("SECRET_ID", str(ctx.exception))
            self.assertNotIn("SECRET_TEXT", str(ctx.exception))

    def test_invalid_audio_silence_duration_and_clock(self):
        good = make_wav([100] * 100)
        s_good = b64(good)
        bad_pad = s_good[:-3] + {"A": "B", "Q": "R", "g": "h", "w": "x"}[s_good[-3]] + "=="
        odd_wav = good[:4] + struct.pack("<I", 237) + good[8:40] + struct.pack("<I", 201) + good[44:] + b"\x00"
        long_aud = b64(make_wav([1] * (31 * 22050)))
        silent_aud = b64(make_wav([0] * 100))
        hdr, ftr = {"id": "r", "text": "t"}, {"done": True, "voice_unavailable": False}
        cases = [
            ([hdr, {"audio": bad_pad}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(good[:30])}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(good[:-2])}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(good + b"\x00\x00")}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(good[:4] + struct.pack("<I", 999) + good[8:])}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(odd_wav)}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(make_wav([]))}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(make_wav([100] * 100, channels=2))}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(make_wav([100] * 100, rate=16000))}, ftr], [1, 2, 3, 4]),
            ([hdr, {"audio": b64(make_wav([10] * 100, width=1))}, ftr], [1, 2, 3, 4]),
            ([hdr] + [{"audio": long_aud}] * 6 + [ftr], list(range(1, 10))),
            ([hdr, {"audio": silent_aud}, {"audio": silent_aud}, ftr], [1, 2, 3, 4, 5]),
            ([hdr, {"audio": s_good}, ftr], [10, 5, 20, 30]),
            ([hdr, {"audio": s_good}, ftr], [-1, 5, 20, 30]),
        ]
        for objs, ts in cases:
            it = iter(ts)
            with self.assertRaises(ValueError):
                read_voice(FakeReply(ndjson(*objs)), "r", "t", lambda: next(it))

if __name__ == "__main__":
    unittest.main()
