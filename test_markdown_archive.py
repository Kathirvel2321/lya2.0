"""Synthetic vectors, ephemeral keys, no I/O."""
import base64
import json
import unittest
from cryptography.fernet import Fernet

from storage.markdown_archive import MAGIC, SCHEMA_PURPOSE, SCHEMA_VERSION, canonical_names, seal, unseal


class MarkdownArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.key = Fernet.generate_key()

    def test_canonical_names_sorting_and_nfc(self) -> None:
        raw = ("Known Fixes/z.md", "Decisions/a/b/c/d/e.md", "Projects/caf\u00e9.md")
        self.assertEqual(
            canonical_names(raw),
            ("Decisions/a/b/c/d/e.md", "Known Fixes/z.md", "Projects/caf\u00e9.md"),
        )
        max_len = "Projects/" + "a" * 188 + ".md"
        self.assertEqual(canonical_names((max_len,)), (max_len,))

    def test_roundtrip_bom_crlf_unicode_and_bounds(self) -> None:
        files = {
            "Projects/empty.md": b"",
            "Decisions/bom_crlf.md": b"\xef\xbb\xbf# \xe2\x9c\x93\r\nLine\r\n",
            "Known Fixes/max.md": b"x" * 65536,
        }
        blob = seal(files, self.key, synthetic_only=True)
        self.assertTrue(blob.startswith(MAGIC))
        self.assertLessEqual(len(blob), 3 * 1024 * 1024)
        self.assertEqual(unseal(blob, self.key, synthetic_only=True), files)

        many = {f"Projects/f{i}.md": b"a" * 65536 for i in range(24)}
        many_blob = seal(many, self.key, synthetic_only=True)
        self.assertLessEqual(len(many_blob), 3 * 1024 * 1024)
        self.assertEqual(len(unseal(many_blob, self.key, synthetic_only=True)), 24)

    def test_synthetic_only_requires_literal_true(self) -> None:
        blob = seal({"Projects/a.md": b"hi"}, self.key, synthetic_only=True)
        for flag in (False, 1, "yes", None):
            with self.assertRaises(PermissionError):
                seal({"Projects/a.md": b"hi"}, self.key, synthetic_only=flag)
            with self.assertRaises(PermissionError):
                unseal(blob, self.key, synthetic_only=flag)

    def test_invalid_keys_and_no_leak(self) -> None:
        raw32 = base64.urlsafe_b64decode(self.key)
        std_b64 = base64.b64encode(b"\xff\xef" + raw32[2:])
        alt_pad = self.key[:-2] + b"B="
        for bad in (raw32, self.key[:-1], std_b64, alt_pad, self.key.decode(), b"bad"):
            with self.assertRaises(ValueError) as ctx:
                seal({"Projects/secret-path.md": b"secret-body"}, bad, synthetic_only=True)
            self.assertNotIn("secret", str(ctx.exception))

    def test_invalid_paths_and_collisions(self) -> None:
        for paths in ((), ["Projects/a.md"], tuple(f"Projects/{i}.md" for i in range(25))):
            with self.assertRaises(ValueError):
                canonical_names(paths)
        bad_singles = [
            "Projects/cafe\u0301.md",
            "", "Projects", "Notes/a.md", "projects/a.md", "Projects/a.MD",
            "Projects/b/c/d/e/f/g.md", "Projects/" + "a" * 189 + ".md",
            "Projects/../a.md", "Projects/./a.md", "Projects//a.md", "/Projects/a.md",
            "Projects/.hidden/a.md", "Projects/.md", "Projects/CON.md", "Projects/COM\u00b9.md",
            "Projects/lpt\u00b2/a.md", "Projects/CONIN$.md", "Projects/CONOUT$/a.md",
            "Projects/a.md:stream", "Projects/a\\b.md", "Projects/NOTE~1.md",
            "Projects/a\u200b.md", "Projects/a\u202eb.md", "Projects/a\x07.md",
            "Projects/a?b.md", "Projects/ a.md", "Projects/a.md ", "Projects/dir./a.md",
        ]
        for path in bad_singles:
            with self.subTest(path=path), self.assertRaises(ValueError) as ctx:
                canonical_names((path,))
            self.assertNotIn("Projects", str(ctx.exception))

        bad_sets = [
            ("Projects/Note.md", "Projects/note.md"),
            ("Projects/cafe\u0301.md", "Projects/caf\u00e9.md"),
            ("Projects/Alpha/a.md", "Projects/alpha/b.md"),
            ("Projects/item.md", "Projects/item.md/sub.md"),
            ("Projects/Item.md/sub.md", "Projects/item.md"),
        ]
        for pair in bad_sets:
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                canonical_names(pair)

    def test_content_and_count_limits(self) -> None:
        for files in (
            {},
            {f"Projects/f{i}.md": b"x" for i in range(25)},
            {"Projects/secret.md": b"a" * 65537},
            {"Projects/secret.md": b"a\x00b"},
            {"Projects/secret.md": b"\xff\xfe"},
        ):
            with self.assertRaises(ValueError) as ctx:
                seal(files, self.key, synthetic_only=True)
            self.assertNotIn("secret", str(ctx.exception))

    def test_tampering_and_token_encoding(self) -> None:
        blob = seal({"Projects/a.md": b"a" * 10}, self.key, synthetic_only=True)
        tok = blob[len(MAGIC):]
        tampered = bytearray(blob)
        tampered[-4] ^= 0x01
        bad_pad_tok = tok[:-3] + (b"B" if tok[-3:-2] == b"A" else b"A") + b"=="
        bad_blobs = [
            b"BADMAGIC" + tok,
            blob + b" ",
            blob + b"\x00",
            MAGIC + tok + b"=",
            MAGIC + bad_pad_tok,
            bytes(tampered),
            b"\x00" * (3 * 1024 * 1024 + 1),
        ]
        for bad in bad_blobs:
            with self.assertRaises(ValueError):
                unseal(bad, self.key, synthetic_only=True)
        with self.assertRaises(ValueError):
            unseal(blob, Fernet.generate_key(), synthetic_only=True)

    def test_schema_and_noncanonical_json_rejection(self) -> None:
        f = Fernet(self.key)
        b64 = base64.b64encode(b"ok").decode("ascii")
        valid_pt = json.dumps(
            {"files": {"Projects/a.md": b64}, "purpose": SCHEMA_PURPOSE, "version": SCHEMA_VERSION},
            separators=(",", ":"), sort_keys=True,
        ).encode("utf-8")
        self.assertEqual(unseal(MAGIC + f.encrypt(valid_pt), self.key, synthetic_only=True), {"Projects/a.md": b"ok"})

        bad_payloads = [
            b"[" * 2000 + b"]" * 2000,
            valid_pt.replace(b"Projects/a.md", b"Projects/../a.md"),
            valid_pt.replace(b'"b2s="', b'null'),
            valid_pt + b" ",
            valid_pt.replace(b'{"files":', b'{ "files":'),
            valid_pt.replace(b"Projects/a.md", b"Projects/\\u0061.md"),
            valid_pt.replace(b'"Projects/a.md":"b2s="', b'"Projects/a.md":"b2s=","Projects/a.md":"b2s="'),
            valid_pt.replace(b'"b2s="', b'"b2t="'),
            valid_pt.replace(b"Projects/a.md", "Projects/e\u0301.md".encode("utf-8")),
            valid_pt.replace(b'"b2s="', b"NaN"),
            json.dumps({"files": {"Projects/a.md": b64}, "purpose": "other", "version": SCHEMA_VERSION}, separators=(",", ":"), sort_keys=True).encode(),
            json.dumps({"files": {"Projects/a.md": b64}, "purpose": SCHEMA_PURPOSE, "version": "2"}, separators=(",", ":"), sort_keys=True).encode(),
            json.dumps({"extra": 1, "files": {"Projects/a.md": b64}, "purpose": SCHEMA_PURPOSE, "version": SCHEMA_VERSION}, separators=(",", ":"), sort_keys=True).encode(),
        ]
        for pt in bad_payloads:
            with self.subTest(pt=pt), self.assertRaises(ValueError):
                unseal(MAGIC + f.encrypt(pt), self.key, synthetic_only=True)


if __name__ == "__main__":
    unittest.main()
