"""Opt-in desktop decision for one synthetic phone suggestion. No publication.

A trusted controller supplies a disposable Windows drill, trusted Node executable,
separately authorized bot read and the same dedicated test vault and queue.
The caller must hold exclusive access to the temporary workspace.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from cloud.portable_notes.review_decision import Decision
from storage import markdown_recovery as md, recovery

_WORKER = Path(__file__).resolve().with_name("review_worker.mjs")


def _line(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def _read(child):
    raw = child.stdout.readline(4097)
    if len(raw) > 4096 or not raw.endswith(b"\n"):
        raise ValueError("Incomplete review response.")
    msg = json.loads(raw.decode("utf-8"))
    if type(msg) is not dict or _line(msg) != raw:
        raise ValueError("Unexpected review response.")
    return msg


def _exchange(node, data, decision):
    sent_commit = False
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    try:
        with subprocess.Popen([str(node), str(_WORKER)], cwd=_WORKER.parent, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW) as child:
            timer = threading.Timer(155, child.kill)
            timer.start()
            try:
                child.stdin.write(data)
                child.stdin.flush()
                for phase in ("approve", "commit"):
                    msg = _read(child)
                    if set(msg) == {"state"}:
                        break
                    if (set(msg) != {"phase", "nonce", "preview"} or msg["phase"] != phase
                            or type(msg["nonce"]) is not str or not re.fullmatch("[0-9a-f]{32}", msg["nonce"])):
                        return "blocked"
                    allow = (decision.approve if phase == "approve" else decision.commit)(msg["preview"])
                    sent_commit = phase == "commit" and allow
                    child.stdin.write(_line({"nonce": msg["nonce"], "allow": allow}))
                    child.stdin.flush()
                    if not allow:
                        return "declined" if phase == "approve" else "blocked"
                else:
                    msg = _read(child)
                child.stdin.close()
                if child.stdout.read(1) or child.wait(timeout=5) or set(msg) != {"state"}:
                    return "uncertain" if sent_commit else "blocked"
                state = msg["state"]
                if sent_commit:
                    return "local_change" if state == "local_change" else "uncertain"
                return "retry" if state == "retry" else "blocked"
            finally:
                timer.cancel()
                if child.poll() is None:
                    child.kill()
                child.wait()
    except (OSError, EOFError, ValueError, RecursionError, subprocess.SubprocessError):
        return "uncertain" if sent_commit else "blocked"


def review_suggestion(drill, *, node, page_id, block_id, app_id, owner_id, token, base,
                      approved=False, no_charge_confirmed=False, monotonic=time.monotonic):
    """Approve a local edit only. A lost final reply requires local inspection."""
    if (type(drill) is not md.Drill or approved is not True or no_charge_confirmed is not True
            or type(base) is not int or base not in (1, 2)
            or not all(type(v) is str for v in (page_id, block_id, app_id, owner_id, token))):
        return "blocked"
    try:
        root = drill._root()
        node = Path(node)
        if not node.is_absolute() or node.name.lower() != "node.exe" or not node.is_file():
            return "blocked"
        session = recovery._session(drill.get_session, drill.clock)

        def active():
            drill._check(root, session)
            return drill.cancelled() is False

        if not callable(drill.approve.verifier) or not active():
            return "blocked"
        route = dict(approved=True, syntheticOnly=True, vault=str(root / "vault"),
                     directory=str(root / "queue"), pageId=page_id, blockId=block_id, appId=app_id)
        operator = dict(approved=True, syntheticOnly=True, noChargeConfirmed=True, ownerId=owner_id,
                        operation=f"review-{base}", appId=app_id, token=token)
        digest = hashlib.sha256(_line([route, owner_id, base])).hexdigest()
        data = _line({"route": route, "operator": operator})
        if len(data) > 16384:
            return "blocked"
        decision = Decision(digest, authorize=lambda action, params: drill.approve(action, params, session),
                            active=active, clock=monotonic)
    except Exception:
        return "blocked"
    return _exchange(node, data, decision)
