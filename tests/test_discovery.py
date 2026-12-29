from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from autozip.discovery import (
    SUPPORTED_ARCHIVE_PATTERNS,
    archive_folder_name,
    build_extraction_jobs,
    collect_archive_entries,
    detect_archive_type,
    discover_archive_entries_in_directory,
    format_size,
)


class DiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_detect_all_supported_patterns_case_insensitive(self) -> None:
        for pattern in SUPPORTED_ARCHIVE_PATTERNS:
            self.assertEqual(pattern, detect_archive_type(f"Sample{pattern}"))
            self.assertEqual(pattern, detect_archive_type(f"SAMPLE{pattern.upper()}"))
        self.assertIsNone(detect_archive_type("readme.txt"))
        self.assertIsNone(detect_archive_type("photo.jpg"))
        self.assertIsNone(detect_archive_type("doc.docx"))

    def test_folder_name_strips_multipart_extensions(self) -> None:
        self.assertEqual("backup", archive_folder_name(Path("backup.tar.gz")))
        self.assertEqual("data", archive_folder_name(Path("data.tar.zst")))
        self.assertEqual("release", archive_folder_name(Path("release.tar.xz")))
        self.assertEqual("archive", archive_folder_name(Path("archive.zip")))

    def test_directory_scan_counts_ignored_non_archives(self) -> None:
        z1 = self.root / "first.zip"
        with zipfile.ZipFile(z1, "w") as zf:
            zf.writestr("a.txt", "hello world")
        (self.root / "ignore1.txt").write_text("nope", encoding="utf-8")
        (self.root / "ignore2.jpg").write_bytes(b"\xff\xd8\xff")

        nested = self.root / "sub"
        nested.mkdir()
        z2 = nested / "second.tar.zst"
        z2.write_bytes(b"fake")
        (nested / "ignore3.docx").write_bytes(b"nope")

        shallow_entries, shallow_ignored = discover_archive_entries_in_directory(
            self.root, recursive=False
        )
        self.assertEqual([z1.resolve()], [e.path for e in shallow_entries])
        self.assertEqual(2, shallow_ignored)
        self.assertGreater(shallow_entries[0].size_bytes, 0)

        rec_entries, rec_ignored = discover_archive_entries_in_directory(
            self.root, recursive=True
        )
        self.assertEqual(2, len(rec_entries))
        self.assertEqual(3, rec_ignored)

    def test_collect_archive_entries_mixed_files_and_dirs(self) -> None:
        folder = self.root / "mix"
        folder.mkdir()
        a1 = folder / "one.zip"
        a2 = self.root / "two.zip"
        a1.write_bytes(b"123")
        a2.write_bytes(b"4567")
        bad = self.root / "notes.txt"
        bad.write_text("skip", encoding="utf-8")

        entries, ignored = collect_archive_entries([folder, a1, a2, bad], recursive=False)
        self.assertEqual(
            sorted([a1.resolve(), a2.resolve()], key=lambda p: str(p).lower()),
            [e.path for e in entries],
        )
        self.assertEqual(1, ignored)

    def test_build_extraction_jobs_separate_and_flat_modes(self) -> None:
        a1 = self.root / "pack.zip"
        a2 = self.root / "pack.tar"
        a1.write_bytes(b"1")
        a2.write_bytes(b"2")
        dest = self.root / "out"
        (dest / "pack").mkdir(parents=True)

        sep_jobs = build_extraction_jobs([a1, a2], dest, separate_folders=True)
        self.assertEqual(["pack-2", "pack-3"], [j.output_dir.name for j in sep_jobs])
        self.assertTrue(all(j.separate_folder for j in sep_jobs))

        flat_jobs = build_extraction_jobs([a1, a2], dest, separate_folders=False)
        self.assertEqual([dest.resolve(), dest.resolve()], [j.output_dir for j in flat_jobs])
        self.assertTrue(all(not j.separate_folder for j in flat_jobs))

    def test_format_size(self) -> None:
        self.assertEqual("0 Б", format_size(0))
        self.assertEqual("512 Б", format_size(512))
        self.assertEqual("2.0 КБ", format_size(2048))
        self.assertEqual("5.0 МБ", format_size(5 * 1024 * 1024))


if __name__ == "__main__":
    unittest.main()
