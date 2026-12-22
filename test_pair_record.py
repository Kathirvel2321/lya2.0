import hashlib
import hmac
import unittest
from unittest.mock import patch

from storage.latest_pair import Stamp
from storage.pair_record import encode, fingerprint, verify

LINEAGE_A = "a" * 32
LINEAGE_B = "b" * 32
DIGEST_1 = "c1" * 32
DIGEST_2 = "2" * 64
DIGEST_3 = "3" * 64
MAX_GEN = (1 << 53) - 1


class BytesSub(bytes):
    pass


class StrSub(str):
    pass


class PairRecordTests(unittest.TestCase):
    def test_roundtrip_and_canonical_format(self) -> None:
        for gen in (1, 42, MAX_GEN):
            stamp = Stamp(LINEAGE_A, gen, DIGEST_1, DIGEST_2)
            encoded = encode(stamp)
            expected_bytes = (
                f"PAIR1|{LINEAGE_A}|{gen}|{DIGEST_1}|{DIGEST_2}\n".encode("ascii")
            )
            self.assertEqual(encoded, expected_bytes)
            self.assertLessEqual(len(encoded), 200)
            fp = fingerprint(stamp)
            self.assertEqual(fp, hashlib.sha256(encoded).hexdigest())
            self.assertEqual(verify(encoded, fp, LINEAGE_A), stamp)

    def test_empty_selections(self) -> None:
        cases = (
            (None, None, b"-", b"-"),
            (DIGEST_1, None, DIGEST_1.encode("ascii"), b"-"),
            (None, DIGEST_2, b"-", DIGEST_2.encode("ascii")),
        )
        for desktop, markdown, raw_desktop, raw_markdown in cases:
            stamp = Stamp(LINEAGE_A, 7, desktop, markdown)
            encoded = encode(stamp)
            self.assertEqual(
                encoded,
                b"PAIR1|"
                + LINEAGE_A.encode("ascii")
                + b"|7|"
                + raw_desktop
                + b"|"
                + raw_markdown
                + b"\n",
            )
            self.assertEqual(verify(encoded, fingerprint(stamp), LINEAGE_A), stamp)

    def test_valid_rollback_under_current_expected_digest(self) -> None:
        older = Stamp(LINEAGE_A, 1, DIGEST_1, DIGEST_2)
        newer = Stamp(LINEAGE_A, 2, DIGEST_3, None)
        old_raw = encode(older)
        new_raw = encode(newer)
        old_fp = fingerprint(older)
        new_fp = fingerprint(newer)

        self.assertEqual(verify(old_raw, old_fp, LINEAGE_A), older)
        with self.assertRaises(ValueError):
            verify(old_raw, new_fp, LINEAGE_A)
        with self.assertRaises(ValueError):
            verify(new_raw, old_fp, LINEAGE_A)

    def test_cross_lineage_rejected(self) -> None:
        stamp = Stamp(LINEAGE_A, 3, DIGEST_1, DIGEST_2)
        raw = encode(stamp)
        fp = fingerprint(stamp)
        with self.assertRaises(ValueError) as ctx:
            verify(raw, fp, LINEAGE_B)
        msg = str(ctx.exception)
        self.assertNotIn(LINEAGE_A, msg)
        self.assertNotIn(LINEAGE_B, msg)
        self.assertNotIn(fp, msg)

    def test_noncanonical_rejected_even_with_matching_sha(self) -> None:
        noncanonical = (
            f"PAIR1|{LINEAGE_A}|1|-|-".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1|-|-\n\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1|-|-\r\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|01|-|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|+1|-|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1_0|-|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}| 1|-|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1| -|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1|{DIGEST_1.upper()}|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A.upper()}|1|-|-\n".encode("ascii"),
            f"PAIR2|{LINEAGE_A}|1|-|-\n".encode("ascii"),
            f"pair1|{LINEAGE_A}|1|-|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1|-|-|extra\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|0|-|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|{MAX_GEN + 1}|-|-\n".encode("ascii"),
            f"PAIR1|{LINEAGE_A}|1||-\n".encode("ascii"),
            b"PAIR1|" + LINEAGE_A.encode("ascii") + b"|\xc2\xb9|-|-\n",
        )
        for raw in noncanonical:
            sha = hashlib.sha256(raw).hexdigest()
            with self.assertRaises(ValueError) as ctx:
                verify(raw, sha, LINEAGE_A)
            msg = str(ctx.exception)
            self.assertNotIn(LINEAGE_A, msg)
            self.assertNotIn(sha, msg)

    def test_malformed_types_bounds_and_digest(self) -> None:
        valid_stamp = Stamp(LINEAGE_A, 1, DIGEST_1, None)
        valid_raw = encode(valid_stamp)
        valid_fp = fingerprint(valid_stamp)

        for bad_stamp in (None, {}, ("PAIR1",), valid_raw):
            with self.assertRaises(ValueError):
                encode(bad_stamp)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                fingerprint(bad_stamp)  # type: ignore[arg-type]

        for bad_record in (
            valid_raw.decode("ascii"),
            bytearray(valid_raw),
            memoryview(valid_raw),
            BytesSub(valid_raw),
            None,
        ):
            with self.assertRaises(ValueError):
                verify(bad_record, valid_fp, LINEAGE_A)  # type: ignore[arg-type]

        for bad_expected in (
            valid_fp.encode("ascii"),
            StrSub(valid_fp),
            valid_fp.upper(),
            valid_fp[:-1],
            valid_fp + "0",
            "g" * 64,
            None,
        ):
            with self.assertRaises(ValueError):
                verify(valid_raw, bad_expected, LINEAGE_A)  # type: ignore[arg-type]

        for bad_lineage in (
            LINEAGE_A.encode("ascii"),
            StrSub(LINEAGE_A),
            LINEAGE_A.upper(),
            LINEAGE_A[:-1],
            LINEAGE_A + "a",
            "z" * 32,
            None,
        ):
            with self.assertRaises(ValueError):
                verify(valid_raw, valid_fp, bad_lineage)  # type: ignore[arg-type]

        oversized = b"x" * 201
        oversized_sha = hashlib.sha256(oversized).hexdigest()
        with self.assertRaises(ValueError):
            verify(oversized, oversized_sha, LINEAGE_A)

        wrong_fp = ("0" if valid_fp[0] != "0" else "1") + valid_fp[1:]
        with self.assertRaises(ValueError):
            verify(valid_raw, wrong_fp, LINEAGE_A)

    def test_compare_digest_called_before_parsing(self) -> None:
        garbage = b"\xff\xfenot-pair1"
        with patch.object(hmac, "compare_digest", wraps=hmac.compare_digest) as cmp_spy:
            with self.assertRaises(ValueError):
                verify(garbage, "0" * 64, LINEAGE_A)
        cmp_spy.assert_called_once()

    def test_generic_value_error_no_payload(self) -> None:
        secret_record = b"SECRET_PAYLOAD_BYTES"
        with self.assertRaises(ValueError) as ctx:
            verify(secret_record, DIGEST_1, LINEAGE_A)
        err = ctx.exception
        self.assertEqual(type(err), ValueError)
        self.assertIsNone(err.__cause__)
        self.assertNotIn("SECRET_PAYLOAD_BYTES", str(err))
        self.assertNotIn(DIGEST_1, str(err))
        self.assertNotIn(LINEAGE_A, str(err))


if __name__ == "__main__":
    unittest.main()
