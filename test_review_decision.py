import json
import threading
import unittest

from cloud.portable_notes.review_decision import Decision

ROUTE = "0123456789abcdef" * 4
REV1 = (
    "---\nid: harbor\nrevision: 1\n---\n\n"
    "# Harbor garden\n\n"
    "The sample garden uses blue planters.\n\n"
    "Next step: Label the seedlings."
)
REV2 = (
    "---\nid: harbor\nrevision: 2\n---\n\n"
    "# Harbor garden\n\n"
    "The sample garden uses green planters.\n\n"
    "Next step: Water the seedlings."
)


def make_preview(base: int = 1, target: int = 2, attempt: int = 1) -> dict:
    return {
        "path": "Projects/harbor.md",
        "base": base,
        "target": target,
        "attempt": attempt,
        "current": REV1 if base == 1 else REV2,
        "replacement": None if target == 3 else REV2,
    }


class TestReviewDecision(unittest.TestCase):
    def test_success_write_and_forget(self) -> None:
        for base, target, expected_action, attempt in (
            (1, 2, "memory_write", 1),
            (1, 3, "memory_forget", 42),
            (2, 3, "memory_forget", (1 << 53) - 1),
        ):
            events: list[tuple] = []
            preview = make_preview(base=base, target=target, attempt=attempt)
            now = [100.0]

            def active() -> bool:
                events.append(("active",))
                return True

            def authorize(action: str, params: str) -> bool:
                events.append(("authorize", action, params))
                return True

            d = Decision(ROUTE, authorize=authorize, active=active, clock=lambda: now[0])
            self.assertIs(d.approve(preview), True)
            expected_json = json.dumps(
                {
                    "attempt": attempt,
                    "base": base,
                    "current": preview["current"],
                    "operation": "local-synthetic-review",
                    "path": "Projects/harbor.md",
                    "replacement": preview["replacement"],
                    "route": ROUTE,
                    "target": target,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            self.assertEqual(
                events,
                [("active",), ("authorize", expected_action, expected_json), ("active",)],
            )
            now[0] = 219.999
            self.assertIs(d.commit(preview), True)
            self.assertEqual(len(events), 4)

    def test_denials_and_exceptions_close(self) -> None:
        preview = make_preview()

        # Pre-active non-True (truthy int 1) short-circuits authorize
        auth_called = [False]
        d = Decision(
            ROUTE,
            authorize=lambda *_: auth_called.__setitem__(0, True) or True,
            active=lambda: 1,
            clock=lambda: 1.0,
        )
        self.assertIs(d.approve(preview), False)
        self.assertFalse(auth_called[0])
        self.assertIs(d.commit(preview), False)

        # Authorize declines or returns truthy non-bool
        for ret in (False, 1, "yes", None):
            post_calls = [0]

            def active_fn() -> bool:
                post_calls[0] += 1
                return True

            d = Decision(
                ROUTE,
                authorize=lambda *_, r=ret: r,
                active=active_fn,
                clock=lambda: 1.0,
            )
            self.assertIs(d.approve(preview), False)
            self.assertEqual(post_calls[0], 1)
            self.assertIs(d.commit(preview), False)

        # Post-active false closes
        states = iter([True, False, True])
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: next(states), clock=lambda: 1.0)
        self.assertIs(d.approve(preview), False)
        self.assertIs(d.commit(preview), False)

        # Exceptions in callbacks close without leaking
        def boom(*_args: object) -> bool:
            raise RuntimeError("sensitive-secret")

        for kwargs in (
            {"authorize": boom, "active": lambda: True, "clock": lambda: 1.0},
            {"authorize": lambda *_: True, "active": boom, "clock": lambda: 1.0},
            {"authorize": lambda *_: True, "active": lambda: True, "clock": boom},
        ):
            d = Decision(ROUTE, **kwargs)
            self.assertIs(d.approve(preview), False)
            self.assertIs(d.approve(preview), False)
            self.assertIs(d.commit(preview), False)

        # Commit active non-True / exception closes
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: 1.0)
        self.assertIs(d.approve(preview), True)
        d._active = lambda: 1
        self.assertIs(d.commit(preview), False)
        d._active = lambda: True
        self.assertIs(d.commit(preview), False)

    def test_ordering_replay_and_mismatch(self) -> None:
        preview = make_preview()

        # Commit before approve closes permanently
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: 1.0)
        self.assertIs(d.commit(preview), False)
        self.assertIs(d.approve(preview), False)

        # Second approve closes permanently
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: 1.0)
        self.assertIs(d.approve(preview), True)
        self.assertIs(d.approve(preview), False)
        self.assertIs(d.commit(preview), False)

        # Replay commit fails
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: 1.0)
        self.assertIs(d.approve(preview), True)
        self.assertIs(d.commit(preview), True)
        self.assertIs(d.commit(preview), False)

        # Mismatched preview on commit closes permanently
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: 1.0)
        self.assertIs(d.approve(preview), True)
        self.assertIs(d.commit(make_preview(attempt=2)), False)
        self.assertIs(d.commit(preview), False)

    def test_clock_lifetime_and_monotonicity(self) -> None:
        preview = make_preview()

        # Verifier delay counts toward >=120s lifetime
        now = [10.0]

        def slow_auth(_a: str, _p: str) -> bool:
            now[0] += 120.0
            return True

        d = Decision(ROUTE, authorize=slow_auth, active=lambda: True, clock=lambda: now[0])
        self.assertIs(d.approve(preview), False)
        self.assertIs(d.commit(preview), False)

        # Nonmonotonic and equal clock
        readings = iter([10.0] * 8)
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: next(readings))
        self.assertIs(d.approve(preview), True)
        self.assertIs(d.commit(preview), True)

        readings = iter([10.0] * 4 + [9.9])
        d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: next(readings))
        self.assertIs(d.approve(preview), True)
        self.assertIs(d.commit(preview), False)

        # Clock expires inside the final session check.
        now[0] = 0.0
        def delayed():
            if now[0] > 0:
                now[0] += 1
            return True
        d = Decision(ROUTE, authorize=lambda *_: True, active=delayed, clock=lambda: now[0])
        self.assertTrue(d.approve(preview))
        now[0] = 119.0
        self.assertFalse(d.commit(preview))

        # Nonfinite and invalid clock readings
        class FloatSub(float):
            pass

        for bad_t in (float("nan"), float("inf"), float("-inf"), True, FloatSub(1.0), "1.0"):
            d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda v=bad_t: v)
            self.assertIs(d.approve(preview), False)

    def test_reentrancy_and_concurrency(self) -> None:
        preview = make_preview()

        # Reentrant call from authorize closes both inner and outer
        holder: list[Decision] = []

        def reentrant_auth(_a: str, _p: str) -> bool:
            self.assertIs(holder[0].commit(preview), False)
            return True

        d = Decision(ROUTE, authorize=reentrant_auth, active=lambda: True, clock=lambda: 1.0)
        holder.append(d)
        self.assertIs(d.approve(preview), False)
        self.assertIs(d.commit(preview), False)

        # Reentrant call from commit active closes both inner and outer
        holder2: list[Decision] = []
        in_commit = [False]

        def reentrant_active() -> bool:
            if in_commit[0]:
                self.assertIs(holder2[0].commit(preview), False)
            return True

        d2 = Decision(ROUTE, authorize=lambda *_: True, active=reentrant_active, clock=lambda: 1.0)
        holder2.append(d2)
        self.assertIs(d2.approve(preview), True)
        in_commit[0] = True
        self.assertIs(d2.commit(preview), False)
        self.assertIs(d2.commit(preview), False)

        # Callback does not hold lock: another thread can call without deadlocking
        entered = threading.Event()
        proceed = threading.Event()
        concurrent_res: list[bool] = []

        def blocking_auth(_a: str, _p: str) -> bool:
            entered.set()
            self.assertTrue(proceed.wait(timeout=2.0))
            return True

        d3 = Decision(ROUTE, authorize=blocking_auth, active=lambda: True, clock=lambda: 1.0)

        def racer() -> None:
            self.assertTrue(entered.wait(timeout=2.0))
            concurrent_res.append(d3.approve(preview))
            proceed.set()

        t = threading.Thread(target=racer)
        t.start()
        outer = d3.approve(preview)
        t.join(timeout=2.0)
        self.assertEqual(concurrent_res, [False])
        self.assertIs(outer, True)

        # Concurrent commit race allows at most/exactly one commit
        d4 = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: 1.0)
        self.assertIs(d4.approve(preview), True)
        barrier = threading.Barrier(4)
        results: list[bool] = []
        res_lock = threading.Lock()

        def do_commit() -> None:
            barrier.wait(timeout=2.0)
            ok = d4.commit(preview)
            with res_lock:
                results.append(ok)

        threads = [threading.Thread(target=do_commit) for _ in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=2.0)
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 3)

    def test_input_validation_and_mutation(self) -> None:
        class StrSub(str):
            pass

        class IntSub(int):
            pass

        class DictSub(dict):
            pass

        for bad_route in (123, StrSub(ROUTE), "a" * 63, "A" * 64, "g" + "a" * 63):
            with self.assertRaises((TypeError, ValueError)) as ctx:
                Decision(bad_route, authorize=lambda *_: True, active=lambda: True)
            self.assertNotIn(str(bad_route), str(ctx.exception))

        with self.assertRaises(TypeError):
            Decision(ROUTE, authorize="nope", active=lambda: True)  # type: ignore[arg-type]

        bad_previews: list[object] = [
            None,
            DictSub(make_preview()),
            {**make_preview(), "extra": 1},
            {k: v for k, v in make_preview().items() if k != "attempt"},
            {StrSub(k): v for k, v in make_preview().items()},
            {**make_preview(), "path": StrSub("Projects/harbor.md")},
            {**make_preview(), "path": "Projects/other.md"},
            {**make_preview(), "base": True},
            {**make_preview(), "base": IntSub(1)},
            {**make_preview(), "base": 2, "target": 2, "current": REV2},
            {**make_preview(), "target": True},
            {**make_preview(), "attempt": True},
            {**make_preview(), "attempt": 0},
            {**make_preview(), "attempt": 1 << 53},
            {**make_preview(), "current": REV2},
            {**make_preview(), "replacement": None},
            {**make_preview(1, 3), "replacement": REV2},
        ]
        for bad in bad_previews:
            d = Decision(ROUTE, authorize=lambda *_: True, active=lambda: True, clock=lambda: 1.0)
            self.assertIs(d.approve(bad), False)
            self.assertIs(d.approve(make_preview()), False)

        # Mutation during authorize or between approve and commit
        preview = make_preview()
        seen_params: list[str] = []

        def mutating_auth(_a: str, params: str) -> bool:
            seen_params.append(params)
            preview["attempt"] = 999
            return True

        d = Decision(ROUTE, authorize=mutating_auth, active=lambda: True, clock=lambda: 1.0)
        self.assertIs(d.approve(preview), True)
        self.assertIn('"attempt":1', seen_params[0])
        self.assertIs(d.commit(preview), False)
        self.assertIs(d.commit(make_preview()), False)


if __name__ == "__main__":
    unittest.main()
