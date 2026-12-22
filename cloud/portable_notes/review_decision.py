"""Single-use approval of an exact synthetic phone suggestion."""
import json
import math
import threading
import time

_HEX_CHARS = frozenset("0123456789abcdef")
_MAX_ATTEMPT = (1 << 53) - 1
_LIFETIME_SECONDS = 120
_TARGET_PATH = "Projects/harbor.md"
_OPERATION = "local-synthetic-review"
_PREVIEW_KEYS = frozenset(
    {"path", "base", "target", "attempt", "current", "replacement"}
)

_REV1_MARKDOWN = (
    "---\n"
    "id: harbor\n"
    "revision: 1\n"
    "---\n"
    "\n"
    "# Harbor garden\n"
    "\n"
    "The sample garden uses blue planters.\n"
    "\n"
    "Next step: Label the seedlings."
)
_REV2_MARKDOWN = (
    "---\n"
    "id: harbor\n"
    "revision: 2\n"
    "---\n"
    "\n"
    "# Harbor garden\n"
    "\n"
    "The sample garden uses green planters.\n"
    "\n"
    "Next step: Water the seedlings."
)
_REVISION_MARKDOWN = {1: _REV1_MARKDOWN, 2: _REV2_MARKDOWN}


def _validate_route(route: object) -> str:
    if type(route) is not str:
        raise TypeError("invalid route")
    if len(route) != 64 or not all(ch in _HEX_CHARS for ch in route):
        raise ValueError("invalid route")
    return route


def _parse_preview(
    preview: object,
) -> tuple[str, int, int, int, str, str | None] | None:
    if type(preview) is not dict:
        return None
    snap = preview.copy()
    if len(snap) != 6:
        return None
    for key in snap:
        if type(key) is not str:
            return None
    if snap.keys() != _PREVIEW_KEYS:
        return None

    path = snap["path"]
    base = snap["base"]
    target = snap["target"]
    attempt = snap["attempt"]
    current = snap["current"]
    replacement = snap["replacement"]

    if type(path) is not str or path != _TARGET_PATH:
        return None
    if type(base) is not int or base not in (1, 2):
        return None
    if type(target) is not int or target not in (2, 3) or target <= base:
        return None
    if type(attempt) is not int or attempt < 1 or attempt > _MAX_ATTEMPT:
        return None
    if type(current) is not str or current != _REVISION_MARKDOWN[base]:
        return None
    if target == 3:
        if replacement is not None:
            return None
    elif type(replacement) is not str or replacement != _REVISION_MARKDOWN[target]:
        return None

    return (path, base, target, attempt, current, replacement)


class Decision:
    """Check callbacks outside the lock. Only the thread that started a phase can finish it."""

    def __init__(self, route, *, authorize, active, clock=time.monotonic):
        self._route = _validate_route(route)
        if not all(callable(fn) for fn in (authorize, active, clock)):
            raise TypeError("callback must be callable")
        self._authorize, self._active, self._clock = authorize, active, clock
        self._lock = threading.Lock()
        self._state = "new"
        self._thread = self._snapshot = self._start = self._last = None

    def _claim(self, expected):
        with self._lock:
            if self._thread is not None:
                if self._thread == threading.get_ident():
                    self._state = "closed"
                return False
            if self._state != expected:
                self._state = "closed"
                return False
            self._thread = threading.get_ident()
            return True

    def _finish(self, accepted, next_state):
        with self._lock:
            self._thread = None
            accepted = accepted and self._state != "closed"
            self._state = next_state if accepted else "closed"
            return accepted

    def _timely(self):
        now = self._clock()
        if type(now) not in (int, float) or not math.isfinite(now):
            return False
        if self._start is None:
            self._start = self._last = now
        if now < self._last or now - self._start >= _LIFETIME_SECONDS:
            return False
        self._last = now
        with self._lock:
            return self._state != "closed"

    def _check(self):
        return self._timely() and self._active() is True and self._timely()

    def approve(self, preview):
        if not self._claim("new"):
            return False
        accepted = False
        try:
            self._snapshot = _parse_preview(preview)
            if self._snapshot is not None and self._check():
                path, base, target, attempt, current, replacement = self._snapshot
                action = "memory_forget" if target == 3 else "memory_write"
                parameters = json.dumps(dict(
                    operation=_OPERATION, route=self._route, path=path, base=base,
                    target=target, attempt=attempt, current=current, replacement=replacement,
                ), sort_keys=True, separators=(",", ":"), allow_nan=False)
                accepted = self._authorize(action, parameters) is True and self._check()
        except Exception:
            accepted = False
        finally:
            approved = self._finish(accepted, "approved")
        return approved

    def commit(self, preview):
        if not self._claim("approved"):
            return False
        accepted = False
        try:
            accepted = _parse_preview(preview) == self._snapshot and self._check()
        except Exception:
            accepted = False
        finally:
            committed = self._finish(accepted, "closed")
        return committed
