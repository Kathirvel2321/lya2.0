from __future__ import annotations

from dataclasses import FrozenInstanceError
import sqlite3
import unittest

from storage.latest_pair import Stamp, current, install, publish

L1 = "0123456789abcdef0123456789abcdef"
L2 = "fedcba9876543210fedcba9876543210"
FP1 = "a" * 64
FP2 = "b" * 64
FP3 = "c" * 64
MAX_GEN = (1 << 53) - 1


class LatestPairTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        install(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_stamp_frozen_and_validation(self) -> None:
        s = Stamp(L1, 1, None, FP1)
        with self.assertRaises(FrozenInstanceError):
            s.generation = 2  # type: ignore[misc]

        self.assertEqual(Stamp(L1, MAX_GEN, None, None).generation, MAX_GEN)

        for bad_lineage in ("", "a" * 31, "a" * 33, "A" * 32, "g" * 32, L1 + "\n", 123, None):
            with self.assertRaises(ValueError):
                Stamp(bad_lineage, 1, None, None)  # type: ignore[arg-type]

        for bad_gen in (0, -1, MAX_GEN + 1, True, False, 1.0, "1", None):
            with self.assertRaises(ValueError):
                Stamp(L1, bad_gen, None, None)  # type: ignore[arg-type]

        for bad_fp in ("", "a" * 63, "a" * 65, "A" * 64, "z" * 64, FP1 + "\n", 123, b"a" * 64):
            with self.assertRaises(ValueError):
                Stamp(L1, 1, bad_fp, None)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                Stamp(L1, 1, None, bad_fp)  # type: ignore[arg-type]

    def test_db_validation_and_caller_transaction_preserved(self) -> None:
        default_db = sqlite3.connect(":memory:")
        self.addCleanup(default_db.close)
        for conn in (default_db, None, "not-a-db"):
            with self.assertRaises(ValueError):
                install(conn)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                current(conn, L1)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                publish(conn, None, Stamp(L1, 1, None, None))  # type: ignore[arg-type]

        self.db.execute("CREATE TABLE caller_notes (x INTEGER)")
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO caller_notes VALUES (42)")
        with self.assertRaises(ValueError):
            install(self.db)
        with self.assertRaises(ValueError):
            publish(self.db, None, Stamp(L1, 1, None, None))
        self.assertTrue(self.db.in_transaction)
        self.db.execute("COMMIT")
        self.assertEqual(self.db.execute("SELECT x FROM caller_notes").fetchall(), [(42,)])

    def test_install_idempotent_and_current_absent(self) -> None:
        s1 = publish(self.db, None, Stamp(L1, 1, FP1, FP2))
        install(self.db)
        self.assertEqual(current(self.db, L1), s1)
        self.assertIsNone(current(self.db, L2))
        with self.assertRaises(ValueError):
            current(self.db, "bad")

    def test_publish_lifecycle_and_max_gen(self) -> None:
        s1 = Stamp(L1, 1, None, None)
        s2 = Stamp(L1, 2, FP1, None)
        s3 = Stamp(L1, 3, None, FP2)
        s4 = Stamp(L1, 4, FP1, FP2)

        self.assertEqual(publish(self.db, None, s1), s1)
        self.assertEqual(current(self.db, L1), s1)
        self.assertEqual(publish(self.db, s1, s2), s2)
        self.assertEqual(publish(self.db, s2, s3), s3)
        self.assertEqual(publish(self.db, s3, s4), s4)
        self.assertEqual(current(self.db, L1), s4)
        self.assertFalse(self.db.in_transaction)

        self.db.execute(
            "INSERT INTO latest_pair (lineage, generation, desktop, markdown) VALUES (?, ?, ?, ?)",
            (L2, MAX_GEN - 1, FP1, None),
        )
        prev_max = Stamp(L2, MAX_GEN - 1, FP1, None)
        at_max = Stamp(L2, MAX_GEN, FP2, None)
        self.assertEqual(publish(self.db, prev_max, at_max), at_max)
        self.assertEqual(current(self.db, L2), at_max)

    def test_idempotent_replay(self) -> None:
        s1 = Stamp(L1, 1, None, FP1)
        self.assertEqual(publish(self.db, None, s1), s1)
        self.assertEqual(publish(self.db, None, s1), s1)
        self.assertFalse(self.db.in_transaction)

        s2 = Stamp(L1, 2, FP2, FP3)
        self.assertEqual(publish(self.db, s1, s2), s2)
        self.assertEqual(publish(self.db, s1, s2), s2)
        self.assertEqual(current(self.db, L1), s2)
        self.assertFalse(self.db.in_transaction)

    def test_reject_mismatches_and_stale_writes(self) -> None:
        s1 = Stamp(L1, 1, FP1, None)
        s2 = Stamp(L1, 2, FP2, FP1)
        s3 = Stamp(L1, 3, FP3, FP2)

        with self.assertRaises(ValueError):
            publish(self.db, None, Stamp(L1, 2, FP1, None))
        with self.assertRaises(ValueError):
            publish(self.db, s1, s2)

        publish(self.db, None, s1)
        publish(self.db, s1, s2)
        publish(self.db, s2, s3)

        bad_calls = [
            (None, Stamp(L1, 1, FP2, None)),
            (s1, Stamp(L2, 2, FP1, None)),
            (s3, Stamp(L1, 1, FP1, None)),
            (s3, Stamp(L1, 2, FP1, None)),
            (s3, Stamp(L1, 3, FP1, FP2)),
            (s3, Stamp(L1, 5, FP1, FP2)),
            (s1, s2),
            (Stamp(L1, 3, FP2, FP2), Stamp(L1, 4, FP1, FP1)),
            (Stamp(L1, 3, FP3, None), Stamp(L1, 4, FP1, FP1)),
            (s3, "not-a-stamp"),
            ("not-a-stamp", Stamp(L1, 4, FP1, FP1)),
        ]
        for prev, prop in bad_calls:
            with self.assertRaises(ValueError):
                publish(self.db, prev, prop)  # type: ignore[arg-type]
            self.assertFalse(self.db.in_transaction)
            self.assertEqual(current(self.db, L1), s3)

    def test_unrelated_rows_untouched(self) -> None:
        a1 = publish(self.db, None, Stamp(L1, 1, FP1, None))
        b1 = publish(self.db, None, Stamp(L2, 1, None, FP2))
        a2 = publish(self.db, a1, Stamp(L1, 2, FP2, FP3))
        with self.assertRaises(ValueError):
            publish(self.db, a1, Stamp(L1, 2, FP3, FP3))
        self.assertEqual(current(self.db, L1), a2)
        self.assertEqual(current(self.db, L2), b1)

    def test_locking_trace_and_no_transaction_leak(self) -> None:
        sql_log: list[str] = []
        self.db.set_trace_callback(sql_log.append)
        s1 = Stamp(L1, 1, FP1, FP2)
        publish(self.db, None, s1)
        self.assertIn("BEGIN IMMEDIATE", sql_log)
        self.assertIn("COMMIT", sql_log)
        self.assertFalse(self.db.in_transaction)

        sql_log.clear()
        with self.assertRaises(ValueError):
            publish(self.db, None, Stamp(L1, 1, FP2, FP2))
        self.assertIn("BEGIN IMMEDIATE", sql_log)
        self.assertIn("ROLLBACK", sql_log)
        self.assertFalse(self.db.in_transaction)

    def test_malformed_rows_rejected_on_read_and_write(self) -> None:
        malformed_rows = [
            (L1, 0, None, None),
            (L1, -5, FP1, None),
            (L1, MAX_GEN + 1, FP1, None),
            (L1, "1", FP1, None),
            (L1, 1.5, FP1, None),
            (L1, b"bad", FP1, None),
            (L1, 1, "A" * 64, None),
            (L1, 1, "a" * 63, None),
            (L1, 1, 123, None),
            (L1, 1, b"a" * 64, None),
            (L1, 1, None, "g" * 64),
            (L1, 1, None, ""),
        ]
        for row in malformed_rows:
            self.db.execute("DELETE FROM latest_pair")
            self.db.execute(
                "INSERT INTO latest_pair (lineage, generation, desktop, markdown) VALUES (?, ?, ?, ?)",
                row,
            )
            with self.assertRaises(ValueError):
                current(self.db, L1)
            with self.assertRaises(ValueError):
                publish(self.db, None, Stamp(L1, 1, None, None))
            self.assertFalse(self.db.in_transaction)
            with self.assertRaises(ValueError):
                publish(self.db, Stamp(L1, 1, FP1, FP2), Stamp(L1, 2, FP2, FP3))
            self.assertFalse(self.db.in_transaction)


if __name__ == "__main__":
    unittest.main()
