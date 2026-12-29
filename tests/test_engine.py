from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
import zipfile

import py7zr

from autozip.core import build_extraction_jobs, run_extraction_jobs
from autozip.engine import ExtractionEngine


class EngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _make_zip(self, name: str, content: str) -> Path:
        path = self.root / name
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("file.txt", content)
        return path

    def _make_7z(self, name: str, content: str) -> Path:
        path = self.root / name
        src = self.root / f"{name}.src"
        src.write_text(content, encoding="utf-8")
        with py7zr.SevenZipFile(path, "w") as sz:
            sz.write(src, arcname="file.txt")
        src.unlink()
        return path

    def test_sequential_and_parallel_emit_started_and_finished(self) -> None:
        z1 = self._make_zip("a.zip", "1")
        z2 = self._make_7z("b.7z", "2")
        z3 = self._make_zip("c.zip", "3")

        for parallel in (False, True):
            events: list[tuple[str, str]] = []
            lock = threading.Lock()

            def cb(name: str, payload) -> None:
                with lock:
                    target = payload.archive_path.name
                    events.append((name, target))

            jobs = build_extraction_jobs([z1, z2, z3], self.root / f"out_{parallel}")
            results = run_extraction_jobs(
                jobs,
                parallel=parallel,
                max_workers=2,
                progress_callback=cb,
            )

            self.assertEqual(3, len(results))
            self.assertTrue(all(r.success for r in results))
            started = [t for n, t in events if n == "started"]
            finished = [t for n, t in events if n == "finished"]
            self.assertEqual(3, len(started))
            self.assertEqual(3, len(finished))
            self.assertEqual([j.archive_path for j in jobs], [r.archive_path for r in results])

    def test_partial_failure_isolation(self) -> None:
        good1 = self._make_zip("good1.zip", "ok1")
        bad = self.root / "bad.zip"
        bad.write_bytes(b"corrupt")
        good2 = self._make_zip("good2.zip", "ok2")

        jobs = build_extraction_jobs([good1, bad, good2], self.root / "partial")
        results = run_extraction_jobs(jobs, parallel=True, max_workers=2)

        by_name = {r.archive_path.name: r for r in results}
        self.assertTrue(by_name["good1.zip"].success)
        self.assertFalse(by_name["bad.zip"].success)
        self.assertTrue(by_name["good2.zip"].success)

    def test_cancellation_stops_unstarted_jobs(self) -> None:
        z1 = self._make_zip("one.zip", "1")
        z2 = self._make_zip("two.zip", "2")
        jobs = build_extraction_jobs([z1, z2], self.root / "cancel_out")

        engine = ExtractionEngine()
        engine.cancel()
        results = engine.run(jobs, parallel=False)

        self.assertEqual(2, len(results))
        self.assertTrue(all(r.cancelled and not r.success for r in results))
        self.assertFalse(any(j.output_dir.exists() for j in jobs))


if __name__ == "__main__":
    unittest.main()
