from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from autozip.models import AppSettings
from autozip.settings import load_settings, save_settings


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.settings_path = Path(self.temp_dir.name) / "settings.json"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_save_and_load_roundtrip(self) -> None:
        original = AppSettings(
            destination=r"C:\Temp\Out",
            mode="parallel",
            parallel_workers=6,
            recursive=True,
            separate_folders=False,
            window_geometry="1024x700+50+50",
        )
        save_settings(original, path=self.settings_path)
        loaded = load_settings(path=self.settings_path)
        self.assertEqual(original, loaded)

    def test_corrupt_json_falls_back_to_defaults(self) -> None:
        self.settings_path.write_text("{not valid json", encoding="utf-8")
        loaded = load_settings(path=self.settings_path)
        self.assertEqual("sequential", loaded.mode)
        self.assertTrue(loaded.separate_folders)
        self.assertFalse(loaded.recursive)


if __name__ == "__main__":
    unittest.main()
