"""Exercise the real phone handlers and HTTP server with a blocked fake recognizer."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from measure import ROOT, post
sys.path.insert(0, str(ROOT))
from test_mobile import COOKIE
from test_mobile_timing import TimingChecks
from test_mobile_voice import sound


def run():
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node is required.")
    check = TimingChecks()
    entered, release = threading.Event(), threading.Event()
    seen = []

    def transcribe(audio, cancelled):
        entered.set()
        if not release.wait(25):
            raise RuntimeError("Synthetic recognizer timed out.")
        seen.append(cancelled.is_set())
        return "late synthetic result"

    try:
        check.setUp()
        check.app.laptop_hosted = True
        check.app.transcriber = transcribe
        token = check.start_http()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(post, check, token, sound(), "1" * 32)
            try:
                check.assertTrue(entered.wait(4))
                payload = {"port": check.http.server_port, "cookie": COOKIE + "=" + token}
                env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
                with tempfile.TemporaryDirectory() as home:
                    proc = subprocess.run([node, str(HERE / "transport.mjs")], encoding="utf-8",
                                          input=json.dumps(payload), capture_output=True, timeout=15,
                                          env=env, cwd=home, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if proc.returncode:
                    raise RuntimeError("Phone handler exercise failed.")
                result = json.loads(proc.stdout)
                check.assertFalse(pending.done())
                code, body, *_ = check.request(token, "/session", {})
                check.assertEqual((code, body["verified"]), (200, True))
                result["verified_during_retry"] = True
            finally:
                release.set()
            status, body, *_ = pending.result(timeout=5)
            check.assertEqual((status, body), (409, {"error": "Cancelled."}))
            check.assertEqual(seen, [True])
            check.assertEqual(check.calls, [])
            check.assertEqual(check.app.session(token)["history"], [])
            result["cancelled_status"] = status
        code, body, *_ = check.request(token, "/chat", {"id": "3" * 32, "text": "Synthetic question"})
        check.assertEqual((code, body.get("text")), (200, "Synthetic reply."))
        check.assertEqual(len(check.calls), 1)
        result["new_chat_after_completion"] = code
        return result
    finally:
        check.doCleanups()


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
