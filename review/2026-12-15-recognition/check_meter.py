"""Unit tests for stage_meter."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
import unittest

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stage_meter import meter


class FakeClock:
    def __init__(self, start: int = 1000) -> None:
        self.now = start

    def __call__(self) -> int:
        return self.now

    def advance(self, delta: int) -> None:
        self.now += delta


class FakeModel:
    def __init__(self, clock: FakeClock) -> None:
        self._clock = clock
        self.calls: list[tuple[str, tuple[object, ...], dict[str, object]]] = []

    def encode(self, features: int, *, scale: int = 1) -> tuple[int, int]:
        self.calls.append(("encode", (features,), {"scale": scale}))
        self._clock.advance(25)
        return features * scale, 1

    def generate_with_fallback(
        self, encoded: tuple[int, int], *, beam: int = 1
    ) -> tuple[int, int, int]:
        self.calls.append(("decode", (encoded,), {"beam": beam}))
        self._clock.advance(40)
        return encoded[0] + beam, encoded[1], beam

    def transcribe(self, chunks: list[int]) -> Iterator[tuple[int, int, int]]:
        for chunk in chunks:
            self._clock.advance(5)
            enc = self.encode(chunk, scale=2)
            self._clock.advance(7)
            yield self.generate_with_fallback(enc, beam=3)


class StageMeterTests(unittest.TestCase):
    def test_lazy_multiple_calls_and_mutable_readings(self) -> None:
        clock = FakeClock()
        model = FakeModel(clock)
        segments: list[tuple[int, int, int]] = []

        with meter(model, clock=clock) as readings:
            self.assertIs(type(readings), dict)
            gen = model.transcribe([10, 20])
            self.assertEqual(readings["encode_calls"], 0)
            for seg in gen:
                segments.append(seg)
                clock.advance(3)

        self.assertEqual(segments, [(23, 1, 3), (43, 1, 3)])
        self.assertEqual(
            readings,
            {
                "encode_ns": 50,
                "encode_calls": 2,
                "decode_ns": 80,
                "decode_calls": 2,
                "total_ns": 160,
                "other_ns": 30,
            },
        )
        self.assertTrue(all(type(v) is int for v in readings.values()))
        readings["total_ns"] += 1
        self.assertEqual(readings["total_ns"], 161)

    def test_instance_only_and_state_restoration(self) -> None:
        clock = FakeClock()
        m1 = FakeModel(clock)
        m2 = FakeModel(clock)
        cls_encode = FakeModel.encode
        cls_decode = FakeModel.generate_with_fallback

        with meter(m1, clock=clock) as readings:
            self.assertIs(FakeModel.encode, cls_encode)
            self.assertIs(FakeModel.generate_with_fallback, cls_decode)
            self.assertNotIn("encode", m2.__dict__)
            self.assertEqual(m2.encode(4), (4, 1))
            self.assertEqual(m2.generate_with_fallback((4, 1)), (5, 1, 1))
            self.assertEqual(readings["encode_calls"], 0)
            self.assertEqual(readings["decode_calls"], 0)
            self.assertEqual(m1.encode(5, scale=3), (15, 1))

        self.assertNotIn("encode", m1.__dict__)
        self.assertNotIn("generate_with_fallback", m1.__dict__)
        self.assertEqual(readings["encode_calls"], 1)

        orig_enc = lambda x: x + 1  # noqa: E731
        orig_dec = lambda x: x * 2  # noqa: E731
        ns = SimpleNamespace(encode=orig_enc, generate_with_fallback=orig_dec)
        with meter(ns, clock=clock) as ns_readings:
            self.assertEqual(ns.encode(4), 5)
            self.assertEqual(ns.generate_with_fallback(4), 8)
        self.assertIs(ns.encode, orig_enc)
        self.assertIs(ns.generate_with_fallback, orig_dec)
        self.assertEqual(ns_readings["encode_calls"], 1)
        self.assertEqual(ns_readings["decode_calls"], 1)

    def test_abnormal_exit_and_method_exceptions(self) -> None:
        clock = FakeClock()
        model = FakeModel(clock)

        with self.assertRaisesRegex(RuntimeError, "abort"):
            with meter(model, clock=clock) as readings:
                gen = model.transcribe([10, 20])
                self.assertEqual(next(gen), (23, 1, 3))
                clock.advance(10)
                raise RuntimeError("abort")

        self.assertEqual(
            readings,
            {
                "encode_ns": 25,
                "encode_calls": 1,
                "decode_ns": 40,
                "decode_calls": 1,
                "total_ns": 87,
                "other_ns": 22,
            },
        )
        self.assertNotIn("encode", model.__dict__)
        self.assertNotIn("generate_with_fallback", model.__dict__)

        class FailingDecode(FakeModel):
            def generate_with_fallback(
                self, encoded: tuple[int, int], *, beam: int = 1
            ) -> tuple[int, int, int]:
                self._clock.advance(12)
                raise ValueError("decode boom")

        failing = FailingDecode(clock)
        with self.assertRaisesRegex(ValueError, "decode boom"):
            with meter(failing, clock=clock) as fail_readings:
                enc = failing.encode(2)
                failing.generate_with_fallback(enc)

        self.assertEqual(fail_readings["encode_ns"], 25)
        self.assertEqual(fail_readings["decode_ns"], 12)
        self.assertEqual(fail_readings["decode_calls"], 1)
        self.assertNotIn("encode", failing.__dict__)

        partial = SimpleNamespace(encode=lambda x: x)
        with self.assertRaises(AttributeError):
            with meter(partial, clock=clock):
                pass
        self.assertEqual(set(partial.__dict__), {"encode"})

    def test_prevent_nested_instrumentation_same_instance(self) -> None:
        clock = FakeClock()
        m1 = FakeModel(clock)
        m2 = FakeModel(clock)

        with meter(m1, clock=clock) as r1:
            with self.assertRaises(RuntimeError):
                with meter(m1, clock=clock):
                    pass
            m1.encode(1)
            with meter(m2, clock=clock) as r2:
                m2.generate_with_fallback((1, 1))
            self.assertEqual(r2["decode_calls"], 1)

        self.assertEqual(r1["encode_calls"], 1)
        with meter(m1, clock=clock) as r3:
            self.assertEqual(r3["encode_calls"], 0)

    def test_reject_overlapping_stage_invocation(self) -> None:
        clock = FakeClock()

        class OverlappingModel:
            def __init__(self, catch: bool = False) -> None:
                self.catch = catch

            def encode(self, x: int) -> str:
                clock.advance(10)
                if self.catch:
                    try:
                        self.generate_with_fallback(x)
                    except RuntimeError:
                        clock.advance(5)
                        return "caught"
                self.generate_with_fallback(x)
                return "ok"

            def generate_with_fallback(self, x: int) -> int:
                clock.advance(20)
                return x

        uncaught = OverlappingModel(catch=False)
        with self.assertRaisesRegex(RuntimeError, "overlapping"):
            with meter(uncaught, clock=clock) as r_uncaught:
                uncaught.encode(1)
        self.assertEqual(r_uncaught["encode_calls"], 1)
        self.assertEqual(r_uncaught["encode_ns"], 10)
        self.assertEqual(r_uncaught["decode_calls"], 0)
        self.assertNotIn("encode", uncaught.__dict__)

        caught = OverlappingModel(catch=True)
        with meter(caught, clock=clock) as r_caught:
            self.assertEqual(caught.encode(1), "caught")
        self.assertEqual(r_caught["encode_calls"], 1)
        self.assertEqual(r_caught["encode_ns"], 15)
        self.assertEqual(r_caught["decode_calls"], 0)

    def test_reject_nonmonotone_and_invalid_clocks_and_sum_exceeding_total(self) -> None:
        clock = FakeClock()
        model = FakeModel(clock)

        backwards_stage = iter([100, 110, 105])
        with self.assertRaisesRegex(ValueError, "nonmonotone"):
            with meter(model, clock=lambda: next(backwards_stage)):
                model.encode(1)
        self.assertNotIn("encode", model.__dict__)

        backwards_exit = iter([100, 110, 135, 120])
        with self.assertRaisesRegex(ValueError, "nonmonotone"):
            with meter(model, clock=lambda: next(backwards_exit)):
                model.encode(1)
        self.assertNotIn("encode", model.__dict__)

        bad_type = iter([100, True])
        with self.assertRaises(TypeError):
            with meter(model, clock=lambda: next(bad_type)):
                model.encode(1)
        self.assertNotIn("encode", model.__dict__)

        with self.assertRaisesRegex(ValueError, "exceeds"):
            with meter(model, clock=clock) as readings:
                readings["encode_ns"] = 500
                clock.advance(10)
        self.assertNotIn("encode", model.__dict__)

    def test_default_clock_smoke(self) -> None:
        model = FakeModel(FakeClock())
        with meter(model) as readings:
            list(model.transcribe([1]))
        self.assertEqual(readings["encode_calls"], 1)
        self.assertEqual(readings["decode_calls"], 1)
        self.assertEqual(
            readings["encode_ns"] + readings["decode_ns"] + readings["other_ns"],
            readings["total_ns"],
        )


if __name__ == "__main__":
    unittest.main()
