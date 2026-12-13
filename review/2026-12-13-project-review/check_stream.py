import base64
import http.client
import io
import json
import unittest

from stream_baseline import read_stream


class _FakeSocket:
    def __init__(self, raw):
        self._buf = io.BytesIO(raw)

    def makefile(self, mode, buffering=-1):
        return self._buf


def _fake_response(body, status=200, content_type="application/x-ndjson"):
    headers = [f"HTTP/1.1 {status} OK"]
    if content_type is not None:
        headers.append(f"Content-Type: {content_type}")
    headers.append(f"Content-Length: {len(body)}")
    raw = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + body
    resp = http.client.HTTPResponse(_FakeSocket(raw))
    resp.begin()
    return resp


class ReadStreamTests(unittest.TestCase):
    def setUp(self):
        self.request_id = "req-synthetic-123"
        self.audio = base64.b64encode(b"synthetic-pcm-frame").decode("ascii")
        self.valid_lines = [
            json.dumps({"text": "Synthetic reply.", "id": self.request_id}).encode("utf-8"),
            json.dumps({"audio": self.audio}).encode("utf-8"),
            json.dumps({"audio": self.audio}).encode("utf-8"),
            json.dumps({"done": True, "voice_unavailable": False}).encode("utf-8"),
        ]

    def test_valid_stream(self):
        body = b"\n".join(self.valid_lines) + b"\n"
        ticks = iter([10.5, 22.0, 35.5, 40.0])
        result = read_stream(_fake_response(body), self.request_id, self.audio, lambda: next(ticks))
        self.assertEqual(
            result,
            {
                "text_ms": 10.5,
                "first_audio_ms": 22.0,
                "final_audio_ms": 35.5,
                "total_ms": 40.0,
            },
        )

    def test_rejects_bad_status_and_content_type(self):
        body = b"\n".join(self.valid_lines) + b"\n"
        with self.assertRaises(ValueError):
            read_stream(_fake_response(body, status=503), self.request_id, self.audio, lambda: 1.0)
        with self.assertRaises(ValueError):
            read_stream(_fake_response(body, content_type="application/json"), self.request_id, self.audio, lambda: 1.0)
        with self.assertRaises(ValueError):
            read_stream(_fake_response(body, content_type=None), self.request_id, self.audio, lambda: 1.0)

    def test_rejects_malformed_or_unexpected_streams_without_echo(self):
        bad_bodies = [
            b"\n".join(self.valid_lines),
            b"\n".join(self.valid_lines[:3]) + b"\n",
            b"\n".join(self.valid_lines + [b"{}"]) + b"\n",
            b"\n".join([self.valid_lines[1], self.valid_lines[0], self.valid_lines[2], self.valid_lines[3]]) + b"\n",
            b"\n".join([
                json.dumps({"text": "Synthetic reply.", "id": "wrong-id"}).encode("utf-8"),
                *self.valid_lines[1:],
            ]) + b"\n",
            b"\n".join([
                *self.valid_lines[:3],
                b'{"done":1,"voice_unavailable":0}',
            ]) + b"\n",
            b"\n".join([
                *self.valid_lines[:3],
                b'{"done":false,"done":true,"voice_unavailable":false}',
            ]) + b"\n",
            b"\xff\xfe\n",
            b"not-json\n",
            b'{"text":"' + (b"x" * 10000) + b'"}\n',
        ]
        for body in bad_bodies:
            with self.assertRaises(ValueError) as ctx:
                read_stream(_fake_response(body), self.request_id, self.audio, lambda: 1.0)
            msg = str(ctx.exception)
            self.assertNotIn(self.request_id, msg)
            self.assertNotIn(self.audio, msg)


if __name__ == "__main__":
    unittest.main()
