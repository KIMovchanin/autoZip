from __future__ import annotations

import io
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
import zipfile

import py7zr

from autozip.backends import detect_backends, extract_archive
from autozip.discovery import build_extraction_jobs


class BackendsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.caps = detect_backends(force_refresh=True)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_detect_backends_finds_windows_bsdtar(self) -> None:
        self.assertIsNotNone(self.caps.bsdtar)
        self.assertTrue(self.caps.can_extract_rar)
        self.assertTrue(self.caps.has_py7zr)

    def test_extract_zip_7z_and_tar_variants(self) -> None:
        archives: list[tuple[Path, str, str]] = []

        zip_path = self.root / "sample.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("hello.txt", "zip ok")
        archives.append((zip_path, "hello.txt", "zip ok"))

        sz_path = self.root / "sample.7z"
        tmp_src = self.root / "sz_src.txt"
        tmp_src.write_text("7z ok", encoding="utf-8")
        with py7zr.SevenZipFile(sz_path, "w") as sz:
            sz.write(tmp_src, arcname="hello.txt")
        tmp_src.unlink()
        archives.append((sz_path, "hello.txt", "7z ok"))

        for ext, mode in (
            (".tar", "w"),
            (".tar.gz", "w:gz"),
            (".tar.bz2", "w:bz2"),
            (".tar.xz", "w:xz"),
        ):
            t_path = self.root / f"sample{ext}"
            data = f"tar {ext}".encode("utf-8")
            with tarfile.open(t_path, mode) as tf:
                info = tarfile.TarInfo("hello.txt")
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
            archives.append((t_path, "hello.txt", f"tar {ext}"))

        zst_path = self.root / "sample.tar.zst"
        data = b"tar .tar.zst"
        with tarfile.open(zst_path, "w:zst") as tf:
            info = tarfile.TarInfo("hello.txt")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        archives.append((zst_path, "hello.txt", "tar .tar.zst"))

        for idx, (archive_path, inner_name, expected) in enumerate(archives):
            dest = self.root / f"out_{idx}"
            job = build_extraction_jobs([archive_path], dest)[0]
            result = extract_archive(job, capabilities=self.caps)
            self.assertTrue(result.success, f"Failed {archive_path.name}: {result.message}")
            extracted = (job.output_dir / inner_name).read_text(encoding="utf-8")
            self.assertEqual(expected, extracted)

    def test_extract_cyrillic_zip_utf8_and_cp866(self) -> None:
        utf8_zip = self.root / "кириллица_utf8.zip"
        with zipfile.ZipFile(utf8_zip, "w") as zf:
            zf.writestr("папка/привет.txt", "привет utf8")

        cp866_zip = self.root / "кириллица_cp866.zip"
        legacy_name = "привет_oem.txt"
        cp866_bytes = legacy_name.encode("cp866")
        placeholder = "A" * len(cp866_bytes)
        with zipfile.ZipFile(cp866_zip, "w") as zf:
            zf.writestr(placeholder, "привет cp866")
        raw_zip = cp866_zip.read_bytes().replace(placeholder.encode("ascii"), cp866_bytes)
        cp866_zip.write_bytes(raw_zip)

        job_utf8 = build_extraction_jobs([utf8_zip], self.root / "out_cyr_1")[0]
        res_utf8 = extract_archive(job_utf8, capabilities=self.caps)
        self.assertTrue(res_utf8.success, res_utf8.message)
        self.assertEqual(
            "привет utf8",
            (job_utf8.output_dir / "папка" / "привет.txt").read_text(encoding="utf-8"),
        )

        job_cp866 = build_extraction_jobs([cp866_zip], self.root / "out_cyr_2")[0]
        res_cp866 = extract_archive(job_cp866, capabilities=self.caps)
        self.assertTrue(res_cp866.success, res_cp866.message)
        self.assertEqual(
            "привет cp866",
            (job_cp866.output_dir / "привет_oem.txt").read_text(encoding="utf-8"),
        )

    def test_extract_cyrillic_7z_and_tar_gz(self) -> None:
        sz_path = self.root / "архив_7z.7z"
        src = self.root / "документ.txt"
        src.write_text("тест 7z", encoding="utf-8")
        with py7zr.SevenZipFile(sz_path, "w") as sz:
            sz.write(src, arcname="документ.txt")
        src.unlink()

        job_sz = build_extraction_jobs([sz_path], self.root / "out_cyr_7z")[0]
        res_sz = extract_archive(job_sz, capabilities=self.caps)
        self.assertTrue(res_sz.success, res_sz.message)
        self.assertEqual(
            "тест 7z",
            (job_sz.output_dir / "документ.txt").read_text(encoding="utf-8"),
        )

        tgz_path = self.root / "архив_tar.tar.gz"
        payload = "тест tar".encode("utf-8")
        with tarfile.open(tgz_path, "w:gz") as tf:
            info = tarfile.TarInfo("файл.txt")
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))

        job_tgz = build_extraction_jobs([tgz_path], self.root / "out_cyr_tgz")[0]
        res_tgz = extract_archive(job_tgz, capabilities=self.caps)
        self.assertTrue(res_tgz.success, res_tgz.message)
        self.assertEqual(
            "тест tar",
            (job_tgz.output_dir / "файл.txt").read_text(encoding="utf-8"),
        )

    def test_zip_slip_is_blocked(self) -> None:
        evil_zip = self.root / "evil.zip"
        with zipfile.ZipFile(evil_zip, "w") as zf:
            zf.writestr("../../escaped.txt", "boom")

        dest_root = self.root / "safe_out"
        job = build_extraction_jobs([evil_zip], dest_root)[0]
        result = extract_archive(job, capabilities=self.caps)

        self.assertFalse(result.success)
        self.assertIn("path traversal", result.message.lower())
        self.assertFalse((self.root / "escaped.txt").exists())
        self.assertFalse((dest_root / "escaped.txt").exists())

    def test_corrupt_archive_returns_error_and_cleans_empty_dir(self) -> None:
        bad_zip = self.root / "broken.zip"
        bad_zip.write_bytes(b"definitely not a zip file")

        dest_root = self.root / "out_broken"
        job = build_extraction_jobs([bad_zip], dest_root)[0]
        result = extract_archive(job, capabilities=self.caps)

        self.assertFalse(result.success)
        self.assertFalse(result.cancelled)
        self.assertFalse(job.output_dir.exists())


if __name__ == "__main__":
    unittest.main()
