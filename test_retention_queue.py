import sqlite3
import traceback
import unittest
from cryptography.fernet import Fernet
from brain.retention_queue import load_queue, save_queue


class _SpyFernet(Fernet):
    def __init__(self, key: bytes) -> None:
        super().__init__(key)
        self.decrypt_calls = 0

    def decrypt(self, token: bytes | str, ttl: int | None = None) -> bytes:
        self.decrypt_calls += 1
        return super().decrypt(token, ttl=ttl)


class RetentionQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.cipher = Fernet(Fernet.generate_key())

    def tearDown(self) -> None:
        self.db.close()

    def _begin(self) -> None:
        self.db.execute("BEGIN IMMEDIATE")

    def test_requires_active_transaction_and_no_auto_commit_or_rollback(self) -> None:
        with self.assertRaises(RuntimeError):
            load_queue(self.db, self.cipher, initialize=True)
        with self.assertRaises(RuntimeError):
            save_queue(self.db, self.cipher, [])

        self._begin()
        self.assertEqual(load_queue(self.db, self.cipher, initialize=True), [])
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()

        self._begin()
        with self.assertRaises(RuntimeError):
            load_queue(self.db, self.cipher)
        self.assertEqual(load_queue(self.db, self.cipher, initialize=True), [])
        save_queue(self.db, self.cipher, [b"alpha"])
        self.assertTrue(self.db.in_transaction)
        self.db.commit()

        self._begin()
        save_queue(self.db, self.cipher, [b"beta"])
        self.db.rollback()

        self._begin()
        self.assertEqual(load_queue(self.db, self.cipher), [b"alpha"])
        self.db.commit()

    def test_round_trip_and_row_factory_and_single_table(self) -> None:
        self.db.row_factory = sqlite3.Row
        self._begin()
        self.assertEqual(load_queue(self.db, self.cipher, initialize=True), [])
        tickets = (b"a", b"b\nc\td", b"z" * 8192)
        save_queue(self.db, self.cipher, tickets)
        self.assertEqual(load_queue(self.db, self.cipher, initialize=True), list(tickets))
        max_tickets = [b"a" * 8192, b"b" * 8192, b"c" * 8192]
        save_queue(self.db, self.cipher, max_tickets)
        self.assertEqual(load_queue(self.db, self.cipher), max_tickets)
        objects = self.db.execute("SELECT type, name FROM sqlite_master").fetchall()
        self.assertEqual([(r[0], r[1]) for r in objects], [("table", "maintenance_receipts")])
        self.db.commit()

    def test_domain_prefix_and_key_isolation(self) -> None:
        self._begin()
        load_queue(self.db, self.cipher, initialize=True)
        save_queue(self.db, self.cipher, [b"t1"])
        blob = self.db.execute("SELECT payload FROM maintenance_receipts WHERE id=1").fetchone()[0]
        raw = self.cipher.decrypt(blob)
        self.assertFalse(raw.startswith(b"["))
        self.assertTrue(raw.endswith(b'["t1"]'))
        wrong_cipher = Fernet(Fernet.generate_key())
        with self.assertRaises(ValueError):
            load_queue(self.db, wrong_cipher)
        self.db.execute(
            "UPDATE maintenance_receipts SET payload=? WHERE id=1",
            (self.cipher.encrypt(b'["t1"]'),),
        )
        with self.assertRaises(ValueError):
            load_queue(self.db, self.cipher)

    def test_rejects_invalid_inputs_and_closed_db(self) -> None:
        with self.assertRaises(TypeError):
            load_queue(None, self.cipher)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            load_queue(self.db, None)  # type: ignore[arg-type]
        closed = sqlite3.connect(":memory:")
        closed.close()
        with self.assertRaises(RuntimeError):
            load_queue(closed, self.cipher)
        self._begin()
        with self.assertRaises(TypeError):
            load_queue(self.db, self.cipher, initialize=1)  # type: ignore[arg-type]
        load_queue(self.db, self.cipher, initialize=True)
        for bad_container in (b"x", "x", {b"x"}):
            with self.assertRaises(TypeError):
                save_queue(self.db, self.cipher, bad_container)  # type: ignore[arg-type]
        for bad_elem in (["x"], [1], [bytearray(b"x")]):
            with self.assertRaises(TypeError):
                save_queue(self.db, self.cipher, bad_elem)  # type: ignore[arg-type]
        for bad_val in ([b""], [b"a" * 8193], [b"\x80"], [b"a", b"a"], [b"1", b"2", b"3", b"4"]):
            with self.assertRaises(ValueError):
                save_queue(self.db, self.cipher, bad_val)

    def test_rejects_missing_extra_and_wrong_id_rows_without_recreating(self) -> None:
        self._begin()
        with self.assertRaises(RuntimeError):
            save_queue(self.db, self.cipher, [b"a"])
        load_queue(self.db, self.cipher, initialize=True)
        self.db.execute("INSERT INTO maintenance_receipts(id, payload) VALUES (2, ?)", (b"x",))
        with self.assertRaises(RuntimeError):
            load_queue(self.db, self.cipher, initialize=True)
        with self.assertRaises(RuntimeError):
            save_queue(self.db, self.cipher, [b"a"])
        self.db.execute("DELETE FROM maintenance_receipts WHERE id=1")
        with self.assertRaises(ValueError):
            load_queue(self.db, self.cipher, initialize=True)
        self.db.execute("DELETE FROM maintenance_receipts")
        with self.assertRaises(RuntimeError):
            load_queue(self.db, self.cipher, initialize=True)
        with self.assertRaises(RuntimeError):
            save_queue(self.db, self.cipher, [b"a"])

    def test_sql_length_guard_types_and_diagnostics_redaction(self) -> None:
        spy = _SpyFernet(Fernet.generate_key())
        self._begin()
        load_queue(self.db, spy, initialize=True)
        with self.assertRaises(ValueError) as ctx:
            save_queue(self.db, spy, [b"SECRET_DUP", b"SECRET_DUP"])
        self.assertNotIn("SECRET_DUP", "".join(traceback.format_exception(ctx.exception)))
        valid_blob = self.db.execute("SELECT payload FROM maintenance_receipts WHERE id=1").fetchone()[0]
        prefix = spy.decrypt(valid_blob).removesuffix(b"[]")
        for bad_db_val in ("text", 42, None, b"bad-token", b"x" * (36 * 1024 + 1)):
            self.db.execute("UPDATE maintenance_receipts SET payload=? WHERE id=1", (bad_db_val,))
            calls_before = spy.decrypt_calls
            with self.assertRaises(ValueError) as ctx:
                load_queue(self.db, spy)
            if bad_db_val != b"bad-token":
                self.assertEqual(spy.decrypt_calls, calls_before)
            self.assertNotIn("bad-token", "".join(traceback.format_exception(ctx.exception)))
        for bad_json in (b'{"SECRET":1}', b"[123]", b'["SECRET","SECRET"]', b'["\xc3\xa9"]', b'["\\u00e9"]'):
            self.db.execute(
                "UPDATE maintenance_receipts SET payload=? WHERE id=1",
                (spy.encrypt(prefix + bad_json),),
            )
            with self.assertRaises(ValueError) as ctx:
                load_queue(self.db, spy)
            self.assertNotIn("SECRET", "".join(traceback.format_exception(ctx.exception)))
