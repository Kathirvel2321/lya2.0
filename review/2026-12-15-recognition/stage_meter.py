"""Single-threaded synchronous stage timing for speech models."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
import functools
import time
from typing import Any
from unittest.mock import patch

_ACTIVE_MODELS: set[int] = set()
_STAGE_ATTRS: tuple[tuple[str, str], ...] = (
    ("encode", "encode"),
    ("generate_with_fallback", "decode"),
)


@contextmanager
def meter(
    model: Any,
    clock: Callable[[], int] = time.perf_counter_ns,
) -> Iterator[dict[str, int]]:
    """Time synchronous encode and generate_with_fallback calls on one instance."""
    model_id = id(model)
    if model_id in _ACTIVE_MODELS:
        raise RuntimeError("model instance is already being metered")

    readings: dict[str, int] = {
        "encode_ns": 0,
        "encode_calls": 0,
        "decode_ns": 0,
        "decode_calls": 0,
        "total_ns": 0,
        "other_ns": 0,
    }
    last_ts: int | None = None
    active_stage: str | None = None
    active_clock_error: BaseException | None = None

    def read_clock() -> int:
        nonlocal last_ts, active_clock_error
        try:
            ts = clock()
            if isinstance(ts, bool) or not isinstance(ts, int):
                raise TypeError(
                    f"clock must return int nanoseconds, got {type(ts).__name__}"
                )
            if last_ts is not None and ts < last_ts:
                raise ValueError(f"nonmonotone clock reading: {ts} < {last_ts}")
            last_ts = ts
            return ts
        except BaseException as exc:
            active_clock_error = exc
            raise

    def make_wrapper(orig: Callable[..., Any], stage: str) -> Callable[..., Any]:
        ns_key = f"{stage}_ns"
        calls_key = f"{stage}_calls"

        @functools.wraps(orig)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            nonlocal active_stage
            if active_stage is not None:
                raise RuntimeError(
                    f"overlapping {stage} call while {active_stage} is active"
                )
            start = read_clock()
            active_stage = stage
            try:
                return orig(*args, **kwargs)
            finally:
                active_stage = None
                end = read_clock()
                readings[ns_key] += end - start
                readings[calls_key] += 1

        return wrapper

    def finalize(start_ts: int) -> None:
        end_ts = read_clock()
        total_ns = end_ts - start_ts
        measured_ns = readings["encode_ns"] + readings["decode_ns"]
        if measured_ns > total_ns:
            raise ValueError(
                f"measured stage time {measured_ns} exceeds total_ns {total_ns}"
            )
        readings["total_ns"] = total_ns
        readings["other_ns"] = total_ns - measured_ns

    _ACTIVE_MODELS.add(model_id)
    try:
        with ExitStack() as stack:
            for attr, stage in _STAGE_ATTRS:
                orig = getattr(model, attr)
                if not callable(orig):
                    raise TypeError(f"{attr} must be callable")
                stack.enter_context(
                    patch.object(model, attr, new=make_wrapper(orig, stage))
                )
            start_ts = read_clock()
            try:
                yield readings
            except BaseException as exc:
                if exc is active_clock_error:
                    raise
                finalize(start_ts)
                raise
            else:
                finalize(start_ts)
    finally:
        _ACTIVE_MODELS.discard(model_id)
