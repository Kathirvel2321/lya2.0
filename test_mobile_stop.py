"""Offline loopback Stop checks with disposable credentials and generated audio."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading
import unittest

import test_mobile_timing as timing
from test_mobile_voice import sound


class StopChecks(unittest.TestCase):
    setUp = timing.TimingChecks.setUp
    response = timing.TimingChecks.response
    start_pair = timing.TimingChecks.start_pair
    pair = timing.TimingChecks.pair
    start_http = timing.TimingChecks.start_http
    request = timing.TimingChecks.request

    @contextmanager
    def in_flight(self, token, req_id, entered, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.request, token, "/transcribe", sound(), req_id)
            try:
                self.assertTrue(entered.wait(3))
                yield pending
            finally:
                release.set()

    def test_stop_before_arrival_prevents_replay(self) -> None:
        self.app.laptop_hosted = True
        transcriber_calls: list[int] = []

        def transcriber(audio: bytes, cancel_event: threading.Event) -> str:
            transcriber_calls.append(len(audio))
            return "unexpected"

        self.app.transcriber = transcriber
        token = self.start_http()
        req_id = "a" * 32

        code, body, *_ = self.request(token, "/stop", {"id": req_id})
        self.assertEqual(code, 200)
        self.assertEqual(body, {"stopped": True})

        code, body, *_ = self.request(token, "/transcribe", sound(), request_id=req_id)
        # A pre-cancelled ID is already consumed. No active worker was interrupted.
        self.assertEqual(code, 403)
        self.assertEqual(set(body), {"error"})

        replay_code, *_ = self.request(token, "/transcribe", sound(), request_id=req_id)
        self.assertEqual(replay_code, 403)
        self.assertEqual(transcriber_calls, [])
        self.assertEqual(self.app.session(token)["history"], [])
        self.assertEqual(self.calls, [])

    def test_stop_wrong_id_overlap_and_late_cancel(self) -> None:
        self.app.laptop_hosted = True
        entered = threading.Event()
        release = threading.Event()
        cancel_events: list[threading.Event] = []
        seen_cancelled: list[bool] = []
        transcriber_calls: list[int] = []

        def transcriber(audio: bytes, cancel_event: threading.Event) -> str:
            transcriber_calls.append(len(audio))
            cancel_events.append(cancel_event)
            entered.set()
            release.wait(3)
            seen_cancelled.append(cancel_event.is_set())
            return "late transcription"

        self.app.transcriber = transcriber
        token = self.start_http()
        req_id = "a" * 32
        wrong_id = "b" * 32
        overlap_id = "d" * 32
        with self.in_flight(token, req_id, entered, release) as pending:
            code, body, *_ = self.request(token, "/stop", {"id": wrong_id})
            self.assertEqual(code, 200)
            self.assertEqual(body, {"stopped": True})
            self.assertFalse(cancel_events[0].is_set())
            self.assertFalse(pending.done())

            for _ in range(2):
                code, body, *_ = self.request(token, "/stop", {"id": req_id})
                self.assertEqual(code, 200)
                self.assertEqual(body, {"stopped": True})
            self.assertTrue(cancel_events[0].is_set())

            overlap_code, *_ = self.request(
                token, "/transcribe", sound(), request_id=overlap_id
            )
            self.assertIn(overlap_code, {403, 409})

        code, body, *_ = pending.result()
        self.assertEqual(code, 409)
        self.assertEqual(body, {"error": "Cancelled."})
        self.assertEqual(seen_cancelled, [True])
        self.assertEqual(len(transcriber_calls), 1)

        replay_code, *_ = self.request(token, "/transcribe", sound(), request_id=req_id)
        self.assertEqual(replay_code, 403)
        self.assertEqual(len(transcriber_calls), 1)

        session_code, session_body, *_ = self.request(token, "/session", {})
        self.assertEqual(session_code, 200)
        self.assertTrue(session_body.get("verified"))

        ok_code, *_ = self.request(
            token, "/transcribe", sound(), request_id=overlap_id
        )
        self.assertEqual(ok_code, 200)
        self.assertEqual(len(transcriber_calls), 2)
        self.assertEqual(self.app.session(token)["history"], [])
        self.assertEqual(self.calls, [])

    def test_expiry_during_transcription_denies_stop_and_late_response(self):
        self.app.laptop_hosted = True
        entered = threading.Event()
        release = threading.Event()

        def transcriber(audio, cancel):
            entered.set()
            release.wait(3)
            return "expired synthetic words"

        self.app.transcriber = transcriber
        token = self.start_http()
        req_id = "f" * 32
        with self.in_flight(token, req_id, entered, release) as pending:
            self.now = self.app.session(token)["until"]
            self.assertEqual(self.request(token, "/stop", {"id": req_id})[0], 403)
            self.assertEqual(self.request(token, "/session", {})[0], 403)
        code, body, *_ = pending.result()
        self.assertEqual(code, 403)
        self.assertEqual(set(body), {"error"})
        self.assertEqual(self.calls, [])

    def test_invalid_token_stop_rejected(self) -> None:
        self.app.laptop_hosted = True
        entered = threading.Event()
        release = threading.Event()
        cancel_events: list[threading.Event] = []
        seen_cancelled: list[bool] = []

        def transcriber(audio: bytes, cancel_event: threading.Event) -> str:
            cancel_events.append(cancel_event)
            entered.set()
            release.wait(3)
            seen_cancelled.append(cancel_event.is_set())
            return "completed"

        self.app.transcriber = transcriber
        token = self.start_http()
        req_id = "e" * 32
        with self.in_flight(token, req_id, entered, release) as pending:
            bad_code, *_ = self.request("x" * 43, "/stop", {"id": req_id})
            self.assertEqual(bad_code, 403)
            self.assertFalse(cancel_events[0].is_set())

        code, *_ = pending.result()
        self.assertEqual(code, 200)
        self.assertEqual(seen_cancelled, [False])
        self.assertEqual(self.app.session(token)["history"], [])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
