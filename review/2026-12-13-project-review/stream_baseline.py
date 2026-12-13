"""Time first and last synthetic clips over the existing local HTTP handler."""
import base64
import http.client
import math
from pathlib import Path
import statistics
import sys
import time
import tracemalloc
import json


def _strict_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("malformed stream")
        obj[key] = value
    return obj


def _read_json_dict(reply, max_line):
    line = reply.readline(max_line + 1)
    if not line or not line.endswith(b"\n"):
        raise ValueError("unexpected end of stream")
    if len(line) > max_line:
        raise ValueError("line too long")
    try:
        obj = json.loads(line.decode("utf-8"), object_pairs_hook=_strict_pairs)
    except (RecursionError, ValueError):
        raise ValueError("malformed stream") from None
    if type(obj) is not dict:
        raise ValueError("unexpected payload")
    return obj


def read_stream(reply, request_id, audio, elapsed):
    if reply.status != 200:
        raise ValueError("unexpected status")
    content_type = (reply.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
    if content_type != "application/x-ndjson":
        raise ValueError("unexpected content type")

    max_line = max(4096, len(audio) + 256)
    if _read_json_dict(reply, max_line) != {"text": "Synthetic reply.", "id": request_id}:
        raise ValueError("unexpected payload")
    text_ms = elapsed()

    if _read_json_dict(reply, max_line) != {"audio": audio}:
        raise ValueError("unexpected payload")
    first_audio_ms = elapsed()

    if _read_json_dict(reply, max_line) != {"audio": audio}:
        raise ValueError("unexpected payload")
    final_audio_ms = elapsed()

    obj = _read_json_dict(reply, max_line)
    if len(obj) != 2 or obj.get("done") is not True or obj.get("voice_unavailable") is not False:
        raise ValueError("unexpected payload")

    if reply.readline(1) != b"":
        raise ValueError("unexpected trailing data")
    total_ms = elapsed()

    return {
        "text_ms": text_ms,
        "first_audio_ms": first_audio_ms,
        "final_audio_ms": final_audio_ms,
        "total_ms": total_ms,
    }


def request(check, token, number, audio):
    from test_mobile import COOKIE, ORIGIN

    rid = f"{number:032x}"
    headers = {"Host": ORIGIN.split("://")[1], "Origin": ORIGIN, "Cookie": COOKIE + "=" + token,
               "Content-Type": "application/json", "Accept": "application/x-ndjson"}
    data = json.dumps({"id": rid, "text": "Synthetic question", "spoken": True})
    conn = http.client.HTTPConnection("127.0.0.1", check.http.server_port, timeout=3)
    try:
        start = time.perf_counter_ns()

        def elapsed():
            return round((time.perf_counter_ns() - start) / 1_000_000, 3)

        conn.request("POST", "/chat", data, headers)
        with conn.getresponse() as reply:
            return read_stream(reply, rid, audio, elapsed)
    finally:
        conn.close()


def summarize(rows):
    success = [r for r in rows if "total_ms" in r]
    result = {"attempts": len(rows), "failed": len(rows) - len(success)}
    if success:
        for key in success[0]:
            values = sorted(r[key] for r in success)
            result[key] = {"p50": round(statistics.median(values), 3),
                           "p95": values[math.ceil(.95 * len(values)) - 1]}
    return result


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from test_mobile_timing import TimingChecks
    from test_mobile_voice import sound

    audio = base64.b64encode(sound(rate=22050)).decode("ascii")
    first, warm, traced = [], [], []
    for run in range(4):
        # Separate the memory probe so its instrumentation does not bias the timings.
        check = TimingChecks()
        try:
            check.setUp()
            token = check.start_http()
            check.app.laptop_hosted = True
            check.app.stream_speaker = lambda text, cancel: iter((audio, audio))
            if run == 3:
                tracemalloc.start()
            cpu_start = time.process_time_ns()
            for i in range(21):
                rows = traced if run == 3 else (warm if i else first)
                try:
                    rows.append(request(check, token, i + 1, audio))
                except (ValueError, OSError, http.client.HTTPException):
                    rows.append({"failed": True})
            if run == 3:
                cpu_ms = round((time.process_time_ns() - cpu_start) / 1e6, 3)
                peak = tracemalloc.get_traced_memory()[1]
        finally:
            if run == 3:
                tracemalloc.stop()
            check.doCleanups()
    result = {"mode": "synthetic_loopback_no_provider", "first_per_session": first,
              "warm": summarize(warm), "memory_probe": {"attempts": len(traced),
              "failed": summarize(traced)["failed"], "peak_traced_python_bytes": peak,
              "process_cpu_ms_with_tracing": cpu_ms}}
    print(json.dumps(result, indent=2))
    return int(any("failed" in row for row in first + warm + traced))


if __name__ == "__main__":
    sys.exit(main())
