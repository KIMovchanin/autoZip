from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
import os
import threading

from .models import ArchiveEntry, ExtractionJob

# Longest multi-part extensions must come first so ".tar.gz" matches before ".tar".
SUPPORTED_ARCHIVE_PATTERNS: tuple[str, ...] = (
    ".tar.gz",
    ".tar.bz2",
    ".tar.xz",
    ".tar.zst",
    ".tgz",
    ".tbz2",
    ".txz",
    ".tzst",
    ".zip",
    ".7z",
    ".rar",
    ".tar",
)

SUPPORTED_FORMATS_DISPLAY = "ZIP · 7Z · RAR · TAR · TAR.GZ · TAR.BZ2 · TAR.XZ · TAR.ZST"


def detect_archive_type(path: Path | str) -> str | None:
    archive_name = path.name.lower() if isinstance(path, Path) else Path(path).name.lower()
    for pattern in SUPPORTED_ARCHIVE_PATTERNS:
        if archive_name.endswith(pattern):
            return pattern
    return None


def is_supported_archive(path: Path) -> bool:
    try:
        return path.is_file() and detect_archive_type(path) is not None
    except OSError:
        return False


def format_size(size_bytes: int) -> str:
    value = float(max(0, size_bytes))
    if value < 1024:
        return f"{int(value)} Б"
    for unit in ("КБ", "МБ", "ГБ", "ТБ"):
        value /= 1024.0
        if value < 1024.0 or unit == "ТБ":
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
    return f"{value:.1f} ТБ"


def _safe_resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return Path(os.path.abspath(str(path)))


def _dedupe_and_sort_entries(entries: Iterable[ArchiveEntry]) -> list[ArchiveEntry]:
    unique: dict[str, ArchiveEntry] = {}
    for entry in entries:
        resolved = _safe_resolve(entry.path)
        key = str(resolved).lower()
        if key not in unique:
            unique[key] = ArchiveEntry(
                path=resolved,
                archive_type=entry.archive_type,
                size_bytes=entry.size_bytes,
            )
    return sorted(unique.values(), key=lambda item: str(item.path).lower())


def discover_archive_entries_in_directory(
    directory: Path,
    recursive: bool = False,
    cancel_event: threading.Event | None = None,
) -> tuple[list[ArchiveEntry], int]:
    """Fast iterative os.scandir() scanner returning (archive_entries, ignored_file_count)."""
    if not directory.exists() or not directory.is_dir():
        return [], 0

    found: list[ArchiveEntry] = []
    ignored_count = 0
    stack: list[Path] = [_safe_resolve(directory)]
    visited_dirs: set[str] = set()

    while stack:
        if cancel_event is not None and cancel_event.is_set():
            break

        current_dir = stack.pop()
        dir_key = str(current_dir).lower()
        if dir_key in visited_dirs:
            continue
        visited_dirs.add(dir_key)

        try:
            with os.scandir(current_dir) as it:
                for dir_entry in it:
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    try:
                        if dir_entry.is_dir(follow_symlinks=False):
                            if recursive:
                                stack.append(Path(dir_entry.path))
                            continue

                        if not dir_entry.is_file(follow_symlinks=False):
                            continue

                        archive_type = detect_archive_type(dir_entry.name)
                        if archive_type is None:
                            ignored_count += 1
                            continue

                        stat_info = dir_entry.stat(follow_symlinks=False)
                        found.append(
                            ArchiveEntry(
                                path=Path(dir_entry.path),
                                archive_type=archive_type,
                                size_bytes=stat_info.st_size,
                            )
                        )
                    except OSError:
                        continue
        except (PermissionError, OSError):
            continue

    return _dedupe_and_sort_entries(found), ignored_count


def collect_archive_entries(
    paths: Iterable[Path],
    recursive: bool = False,
    cancel_event: threading.Event | None = None,
) -> tuple[list[ArchiveEntry], int]:
    """Collect supported archives from any mix of files and directories."""
    found: list[ArchiveEntry] = []
    ignored_count = 0

    for raw_path in paths:
        if cancel_event is not None and cancel_event.is_set():
            break

        try:
            path = _safe_resolve(Path(raw_path))
            if path.is_dir():
                dir_entries, dir_ignored = discover_archive_entries_in_directory(
                    path,
                    recursive=recursive,
                    cancel_event=cancel_event,
                )
                found.extend(dir_entries)
                ignored_count += dir_ignored
            elif path.is_file():
                archive_type = detect_archive_type(path.name)
                if archive_type is None:
                    ignored_count += 1
                else:
                    try:
                        size_bytes = path.stat().st_size
                    except OSError:
                        size_bytes = 0
                    found.append(ArchiveEntry(path=path, archive_type=archive_type, size_bytes=size_bytes))
            else:
                ignored_count += 1
        except OSError:
            ignored_count += 1

    return _dedupe_and_sort_entries(found), ignored_count


def filter_supported_archives(paths: list[Path]) -> list[Path]:
    entries, _ = collect_archive_entries(
        (path for path in paths if path.is_file()),
        recursive=False,
    )
    return [entry.path for entry in entries]


def discover_archives_in_directory(directory: Path, recursive: bool = False) -> list[Path]:
    entries, _ = discover_archive_entries_in_directory(directory, recursive=recursive)
    return [entry.path for entry in entries]


def archive_folder_name(path: Path) -> str:
    archive_type = detect_archive_type(path)
    if archive_type is None:
        return path.stem or "archive"
    folder_name = path.name[: -len(archive_type)]
    return folder_name or path.stem or "archive"


def _normalize_to_entries(archives: Iterable[Path | ArchiveEntry]) -> list[ArchiveEntry]:
    entries: list[ArchiveEntry] = []
    for item in archives:
        if isinstance(item, ArchiveEntry):
            if detect_archive_type(item.path) is not None:
                entries.append(item)
        else:
            archive_type = detect_archive_type(item)
            if archive_type is not None and item.is_file():
                try:
                    size_bytes = item.stat().st_size
                except OSError:
                    size_bytes = 0
                entries.append(
                    ArchiveEntry(
                        path=_safe_resolve(item),
                        archive_type=archive_type,
                        size_bytes=size_bytes,
                    )
                )
    return _dedupe_and_sort_entries(entries)


def build_extraction_jobs(
    archives: list[Path] | list[ArchiveEntry],
    destination_root: Path,
    separate_folders: bool = True,
) -> list[ExtractionJob]:
    jobs: list[ExtractionJob] = []
    reserved_names: set[str] = set()
    resolved_root = _safe_resolve(destination_root)

    for entry in _normalize_to_entries(archives):
        if not separate_folders:
            jobs.append(
                ExtractionJob(
                    archive_path=entry.path,
                    archive_type=entry.archive_type,
                    output_dir=resolved_root,
                    size_bytes=entry.size_bytes,
                    separate_folder=False,
                )
            )
            continue

        base_name = archive_folder_name(entry.path)
        candidate_name = base_name
        suffix_index = 2

        while (
            candidate_name.lower() in reserved_names
            or (resolved_root / candidate_name).exists()
        ):
            candidate_name = f"{base_name}-{suffix_index}"
            suffix_index += 1

        reserved_names.add(candidate_name.lower())
        jobs.append(
            ExtractionJob(
                archive_path=entry.path,
                archive_type=entry.archive_type,
                output_dir=resolved_root / candidate_name,
                size_bytes=entry.size_bytes,
                separate_folder=True,
            )
        )

    return jobs
