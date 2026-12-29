"""Backwards-compatible facade re-exporting autoZip v2.0 core modules."""

from __future__ import annotations

from .backends import (
    WINDOWS_7ZIP_CANDIDATES,
    detect_backends,
    extract_archive,
    find_bsdtar_executable,
    find_seven_zip_executable,
    find_unrar_executable,
    rar_backend_message,
    rar_backend_note,
)
from .discovery import (
    SUPPORTED_ARCHIVE_PATTERNS,
    SUPPORTED_FORMATS_DISPLAY,
    archive_folder_name,
    build_extraction_jobs,
    collect_archive_entries,
    detect_archive_type,
    discover_archive_entries_in_directory,
    discover_archives_in_directory,
    filter_supported_archives,
    format_size,
    is_supported_archive,
)
from .engine import ExtractionEngine, run_extraction_jobs
from .models import ArchiveEntry, BackendCapabilities, ExtractionJob, ExtractionResult

__all__ = [
    "SUPPORTED_ARCHIVE_PATTERNS",
    "SUPPORTED_FORMATS_DISPLAY",
    "WINDOWS_7ZIP_CANDIDATES",
    "ArchiveEntry",
    "BackendCapabilities",
    "ExtractionEngine",
    "ExtractionJob",
    "ExtractionResult",
    "archive_folder_name",
    "build_extraction_jobs",
    "collect_archive_entries",
    "detect_archive_type",
    "detect_backends",
    "discover_archive_entries_in_directory",
    "discover_archives_in_directory",
    "extract_archive",
    "filter_supported_archives",
    "find_bsdtar_executable",
    "find_seven_zip_executable",
    "find_unrar_executable",
    "format_size",
    "is_supported_archive",
    "rar_backend_message",
    "rar_backend_note",
    "run_extraction_jobs",
]
