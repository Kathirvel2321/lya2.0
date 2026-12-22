"""Compare the same generated waveforms through direct and HTTP hearing paths."""
import base64
import http.client
import json
import os
from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_turn import CASES, classify, edit_count, normalized
from questions import make_inputs


def main(takes):
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    os.environ.pop("LYA_WHISPER_MODEL", None)
    from cloud.mobile_local import transcribe
    from test_mobile import COOKIE, ORIGIN
    from test_mobile_timing import TimingChecks

    check = TimingChecks()
    rows = []
    try:
        check.setUp()
        check.app.laptop_hosted = True
        check.app.transcriber = transcribe
        token = check.start_http()
        clips = json.loads(make_inputs((CASES[0],) * takes))
        expected = normalized(CASES[0][0])
        for i, encoded in enumerate(clips):
            source = base64.b64decode(encoded, validate=True)
            rid = f"{i:032x}"

            def http_hearing():
                link = http.client.HTTPConnection("127.0.0.1", check.http.server_port, timeout=60)
                try:
                    link.request("POST", "/transcribe", source, {
                        "Host": ORIGIN.split("://")[1], "Origin": ORIGIN, "Cookie": COOKIE + "=" + token,
                        "Content-Type": "audio/wav", "X-LYA-Request": rid,
                    })
                    with link.getresponse() as reply:
                        body = json.loads(reply.read(32001))
                        if reply.status != 200 or body.get("id") != rid:
                            raise ValueError("Invalid hearing response.")
                        return normalized(body["text"])
                finally:
                    link.close()

            if i % 2:
                remote = http_hearing()
            direct = normalized(transcribe(source, threading.Event()))
            if not i % 2:
                remote = http_hearing()
            rows.append({"http_first": bool(i % 2), "input_ms": round((len(source) - 44) / 32, 3),
                         "direct_match": classify(direct), "http_match": classify(remote),
                         "same_words": remote == direct, "http_edits": edit_count(expected, remote),
                         "direct_edits": edit_count(expected, direct),
                         "mismatch_positions_one_based": [k for k, (a, b) in
                             enumerate(zip(expected, remote), 1) if a != b] if len(expected) == len(remote) else None})
    finally:
        check.doCleanups()
    print(json.dumps({"case": 0, "synthetic": True, "distinct_waves": len(set(clips)), "pairs": rows}))
    return int(any(not r["same_words"] for r in rows))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--six"]):
        raise SystemExit("Unknown probe option.")
    sys.exit(main(6 if sys.argv[1:] else 3))
