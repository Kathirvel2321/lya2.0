from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from brain.generation_files import MAX_FILE_SIZE, inspect_generation


def _create_valid_fixture(root: Path) -> tuple[Path, Path]:
    obj_dir = root / "object"
    pub_dir = root / "publication"
    pack_dir = pub_dir / "pack"
    obj_dir.mkdir()
    pack_dir.mkdir(parents=True)

    (obj_dir / "live.sqlite").write_bytes(b"sqlite-payload")
    (obj_dir / "backup.enc").write_bytes(b"object-backup-payload")
    (obj_dir / "checkpoint.enc").write_bytes(b"object-checkpoint-payload")
    (pub_dir / "trust.enc").write_bytes(b"trust-payload")
    (pack_dir / "backup.enc").write_bytes(b"pack-backup-payload")
    (pack_dir / "checkpoint.enc").write_bytes(b"pack-checkpoint-payload")
    (pack_dir / "keys.enc").write_bytes(b"pack-keys-payload")
    return obj_dir, pub_dir


class InspectGenerationTests(unittest.TestCase):
    def test_valid_manifest_is_complete_and_json_serializable(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            manifest = inspect_generation(obj_dir, pub_dir)
            round_tripped = json.loads(json.dumps(manifest))
            self.assertEqual(round_tripped, manifest)

            expected_keys = {
                "object",
                "object/live.sqlite",
                "object/backup.enc",
                "object/checkpoint.enc",
                "publication",
                "publication/trust.enc",
                "publication/pack",
                "publication/pack/backup.enc",
                "publication/pack/checkpoint.enc",
                "publication/pack/keys.enc",
            }
            self.assertEqual(set(manifest.keys()), expected_keys)
            for dir_key in ("object", "publication", "publication/pack"):
                self.assertEqual(len(manifest[dir_key]), 2)
            self.assertEqual(
                manifest["object/live.sqlite"][2:],
                [len(b"sqlite-payload"), hashlib.sha256(b"sqlite-payload").hexdigest()],
            )
            self.assertEqual(inspect_generation(obj_dir, pub_dir, expected=round_tripped), manifest)

    def test_missing_entry_rejected_when_expected_is_none(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            (pub_dir / "pack" / "keys.enc").unlink()
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir)

    def test_partial_tree_allowed_and_verified_when_resuming(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            expected = inspect_generation(obj_dir, pub_dir)

            (obj_dir / "backup.enc").unlink()
            for name in ("backup.enc", "checkpoint.enc", "keys.enc"):
                (pub_dir / "pack" / name).unlink()
            (pub_dir / "pack").rmdir()

            partial = inspect_generation(obj_dir, pub_dir, expected=expected)
            self.assertNotIn("object/backup.enc", partial)
            self.assertNotIn("publication/pack", partial)
            self.assertNotIn("publication/pack/keys.enc", partial)
            for key, value in partial.items():
                self.assertEqual(value, expected[key])

    def test_extra_entry_rejected_with_and_without_expected(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            expected = inspect_generation(obj_dir, pub_dir)

            (obj_dir / "extra.txt").write_bytes(b"unexpected")
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir)
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir, expected=expected)

    def test_extra_key_in_expected_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            expected = inspect_generation(obj_dir, pub_dir)
            expected["object/evil"] = [1, 2, 3, "0" * 64]
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir, expected=expected)

    def test_changed_file_vs_expected_and_during_open_or_read(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            expected = inspect_generation(obj_dir, pub_dir)

            live = obj_dir / "live.sqlite"
            live.write_bytes(b"SECRET_CONTENT_MODIFIED")
            with self.assertRaises(ValueError) as ctx:
                inspect_generation(obj_dir, pub_dir, expected=expected)
            self.assertNotIn("SECRET_CONTENT_MODIFIED", str(ctx.exception))

        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            live = obj_dir / "live.sqlite"
            orig_open = os.open

            def mutating_open(path: os.PathLike[str] | str, flags: int, *args: int) -> int:
                if Path(path) == live:
                    live.write_bytes(b"changed-size-between-lstat-and-open")
                return orig_open(path, flags, *args)

            with patch("brain.generation_files.os.open", side_effect=mutating_open):
                with self.assertRaises(ValueError):
                    inspect_generation(obj_dir, pub_dir)

        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            orig_read = os.read
            calls = 0

            def truncated_read(fd: int, n: int) -> bytes:
                nonlocal calls
                calls += 1
                data = orig_read(fd, n)
                if calls == 1 and len(data) > 1:
                    return data[:-1]
                if calls == 2:
                    return b""
                return data

            with patch("brain.generation_files.os.read", side_effect=truncated_read):
                with self.assertRaises(ValueError):
                    inspect_generation(obj_dir, pub_dir)

    def test_zero_length_and_oversized_and_non_regular_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            (obj_dir / "live.sqlite").write_bytes(b"")
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir)

            (obj_dir / "live.sqlite").write_bytes(b"a" * (MAX_FILE_SIZE + 1))
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir)

            (obj_dir / "live.sqlite").unlink()
            (obj_dir / "live.sqlite").mkdir()
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir)

    def test_hard_link_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            obj_dir, pub_dir = _create_valid_fixture(Path(tmp))
            outside = Path(tmp) / "outside.bin"
            outside.write_bytes(b"linked-data")
            target = obj_dir / "live.sqlite"
            target.unlink()
            try:
                os.link(outside, target)
            except (OSError, NotImplementedError):
                self.skipTest("hard links not supported in this environment")
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir)

    @unittest.skipUnless(os.name == "nt", "Windows directory junction")
    def test_junction_in_ancestor_rejected(self) -> None:
        import _winapi
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "real"
            base.mkdir()
            obj, pub = _create_valid_fixture(base)
            link = root / "alias"
            _winapi.CreateJunction(str(base), str(link))
            try:
                self.assertTrue(link.is_junction())
                with self.assertRaises(ValueError):
                    inspect_generation(link / "object", pub)
                self.assertEqual((obj / "live.sqlite").read_bytes(), b"sqlite-payload")
            finally:
                link.rmdir()

    def test_same_bytes_but_different_file_identity_refused(self) -> None:
        with TemporaryDirectory() as tmp:
            obj, pub = _create_valid_fixture(Path(tmp))
            manifest = inspect_generation(obj, pub)
            path = obj / "live.sqlite"
            old = Path(tmp) / "original"
            path.rename(old)
            path.write_bytes(old.read_bytes())
            with self.assertRaises(ValueError):
                inspect_generation(obj, pub, expected=manifest)

    def test_symlink_file_and_ancestor_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_base = root / "real"
            real_base.mkdir()
            obj_dir, pub_dir = _create_valid_fixture(real_base)

            outside = root / "outside.bin"
            outside.write_bytes(b"symlink-target")
            target = obj_dir / "live.sqlite"
            target.unlink()
            try:
                os.symlink(outside, target)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not supported in this environment")
            with self.assertRaises(ValueError):
                inspect_generation(obj_dir, pub_dir)

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_base = root / "real"
            real_base.mkdir()
            obj_dir, pub_dir = _create_valid_fixture(real_base)
            link_base = root / "link_base"
            try:
                os.symlink(real_base, link_base, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("directory symlinks not supported in this environment")
            with self.assertRaises(ValueError):
                inspect_generation(link_base / "object", pub_dir)
