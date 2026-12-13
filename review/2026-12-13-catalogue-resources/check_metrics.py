import tempfile
import unittest
from metrics import footprint, peak_rss_bytes
from pathlib import Path


class BenchmarkHelperTests(unittest.TestCase):
    def test_footprint_groups_and_version_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {
                root / "source" / "authority" / "objects" / "v1" / "a.bin": b"a" * 10,
                root / "source" / "authority" / "objects" / "v2" / "nested" / "b.bin": b"b" * 25,
                root / "source" / "publications" / "v1-100" / "c.bin": b"c" * 40,
                root / "backup.sqlite": b"d" * 12,
                root / "latest.sqlite": b"e" * 18,
                root / "misc" / "extra.bin": b"f" * 7,
            }
            for path, payload in files.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)

            try:
                (root / "misc" / "link.bin").symlink_to(root / "backup.sqlite")
                (root / "source" / "publications" / "link-dir").symlink_to(
                    root / "source" / "authority" / "objects" / "v1",
                    target_is_directory=True,
                )
            except OSError:
                pass

            self.assertEqual(
                footprint(root),
                {
                    "objects": 35,
                    "publications": 40,
                    "backup": 12,
                    "latest": 18,
                    "other": 7,
                    "version_dirs": 3,
                    "bytes": 112,
                },
            )

    def test_peak_rss_bytes(self) -> None:
        peak = peak_rss_bytes()
        self.assertIsInstance(peak, int)
        self.assertGreater(peak, 0)


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
