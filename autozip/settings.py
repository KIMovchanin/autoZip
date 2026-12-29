from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import json
import os
import tempfile

from .models import AppSettings


def default_settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "AutoZip" / "settings.json"
    return Path.home() / ".autozip_settings.json"


def load_settings(path: Path | None = None) -> AppSettings:
    target = path or default_settings_path()
    try:
        if not target.is_file():
            return AppSettings()
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppSettings()
    except (OSError, ValueError, TypeError):
        return AppSettings()

    default_workers = min(4, max(2, os.cpu_count() or 2))
    raw_workers = raw.get("parallel_workers", default_workers)
    try:
        workers = max(2, int(raw_workers))
    except (TypeError, ValueError):
        workers = default_workers

    mode = raw.get("mode", "sequential")
    if mode not in ("sequential", "parallel"):
        mode = "sequential"

    return AppSettings(
        destination=str(raw.get("destination", "") or ""),
        mode=mode,
        parallel_workers=workers,
        recursive=bool(raw.get("recursive", False)),
        separate_folders=bool(raw.get("separate_folders", True)),
        window_geometry=str(raw.get("window_geometry", "") or ""),
    )


def save_settings(settings: AppSettings, path: Path | None = None) -> None:
    target = path or default_settings_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(settings), ensure_ascii=False, indent=2)
        fd, temp_name = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                tmp_file.write(payload)
            os.replace(temp_name, target)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
    except OSError:
        pass
