"""Measure Stop over loopback with generated speech and the installed offline model."""
import base64
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-14-voice-timing"))
from questions import CASES, ROOT, make_inputs


def clips():
    process = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE / "measure.py"), "--generate"],
                             capture_output=True, timeout=120,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if process.returncode:
        raise RuntimeError("Generation failed.")
    return [base64.b64decode(x, validate=True) for x in json.loads(process.stdout)]


def post(check, token, clip, rid):
    from test_mobile import COOKIE, ORIGIN
    conn = http.client.HTTPConnection("127.0.0.1", check.http.server_port, timeout=90)
    start = time.perf_counter_ns()
    try:
        conn.request("POST", "/transcribe", clip, {
            "Host": "lya.synthetic.ts.net", "Origin": ORIGIN, "Cookie": COOKIE + "=" + token,
            "Content-Type": "audio/wav", "X-LYA-Request": rid,
        })
        response = conn.getresponse()
        data = json.loads(response.read())
        return response.status, data, start, time.perf_counter_ns()
    finally:
        conn.close()


def millis(end, start):
    return round((end - start) / 1e6, 3)


def trial(check, token, model, index, stage, clip, silence):
    ready = threading.Event()
    entry = []
    completed = []
    original = getattr(model, stage)
    rid, follow, chat = (format(3 * index + i, "032x") for i in (1, 2, 3))

    def observe(*args, **kwargs):
        entry.append(time.perf_counter_ns())
        ready.set()
        try:
            return original(*args, **kwargs)
        finally:
            completed.append(time.perf_counter_ns())

    with patch.object(model, stage, new=observe), ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(post, check, token, clip, rid)
        if not ready.wait(65):
            if pending.done():
                pending.result()
            raise RuntimeError("Missing recognition stage.")
        sent = time.perf_counter_ns()
        status, body, *_ = check.request(token, "/stop", {"id": rid})
        ack = time.perf_counter_ns()
        check.assertEqual((status, body), (200, {"stopped": True}))
        overlap = check.request(token, "/transcribe", silence, follow)[0]
        typed = check.request(token, "/chat", {"id": chat, "text": "Synthetic question."})[0]
        session_code, session, *_ = check.request(token, "/session", {})
        observed = time.perf_counter_ns()
        check.assertEqual((session_code, session.get("verified")), (200, True))
        status, result, start, finish = pending.result(timeout=90)
    check.assertEqual((status, result), (409, {"error": "Cancelled."}))
    check.assertEqual(len(entry), 1)
    check.assertEqual(len(completed), 1)
    check.assertLess(observed, completed[0], "Inconclusive overlap, stage already finished.")
    check.assertEqual(check.calls, [])
    check.assertEqual(check.app.session(token)["history"], [])
    check.assertTrue(400 <= overlap < 500 and 400 <= typed < 500)
    code, body, *_ = check.request(token, "/transcribe", silence, follow)
    check.assertEqual((code, body), (200, {"text": "", "id": follow}))
    return dict(stage=stage, case=index, stop_ms=millis(ack, sent),
                until_stop_ms=millis(sent, start), stage_remaining_ms=millis(completed[0], ack),
                until_cancelled_response_ms=millis(finish, ack), original_status=status,
                immediate_speech_status=overlap, immediate_text_status=typed,
                session_verified=session["verified"], after_completion_status=code)


def main():
    generated = clips()
    sys.path.insert(0, str(ROOT))
    from audio import local_whisper
    from cloud.mobile_local import transcribe
    from test_mobile_timing import TimingChecks
    from test_mobile_voice import sound

    check = TimingChecks()
    try:
        check.setUp()
        check.app.laptop_hosted = True
        check.app.transcriber = transcribe
        token = check.start_http()
        model = local_whisper.load(str(local_whisper.DEFAULT_MODEL))
        code, body, *_ = post(check, token, generated[1], "f" * 32)
        check.assertTrue(code == 200 and bool(body.get("text")))
        print("Warm-up completed", flush=True)
        rows = []
        for i, stage in enumerate(("encode", "generate_with_fallback", "generate_with_fallback", "encode")):
            row = trial(check, token, model, i, stage, generated[(1, 2, 1, 2)[i]], sound(frames=32000))
            rows.append(row)
            print(json.dumps(row), flush=True)
    finally:
        check.doCleanups()


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    os.environ.pop("LYA_WHISPER_MODEL", None)
    if sys.argv[1:] == ["--generate"]:
        sys.stdout.buffer.write(make_inputs(CASES))
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit("No external input accepted.")
