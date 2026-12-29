from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ArchiveEntry:
    path: Path
    archive_type: str
    size_bytes: int = 0


@dataclass(frozen=True)
class ExtractionJob:
    archive_path: Path
    archive_type: str
    output_dir: Path
    size_bytes: int = 0
    separate_folder: bool = True


@dataclass(frozen=True)
class ExtractionResult:
    archive_path: Path
    archive_type: str
    output_dir: Path
    success: bool
    message: str
    duration_seconds: float
    backend: str = ""
    cancelled: bool = False
    size_bytes: int = 0


@dataclass(frozen=True)
class BackendCapabilities:
    seven_zip: Path | None = None
    unrar: Path | None = None
    bsdtar: Path | None = None
    has_py7zr: bool = False

    @property
    def can_extract_rar(self) -> bool:
        return bool(self.seven_zip or self.unrar or self.bsdtar)

    @property
    def native_accelerator_name(self) -> str:
        if self.seven_zip is not None:
            return "7-Zip"
        if self.bsdtar is not None:
            return "Windows Native"
        if self.unrar is not None:
            return "WinRAR"
        return "Python"

    def rar_status_message(self) -> str:
        if self.seven_zip is not None:
            return f"RAR поддерживается через 7-Zip ({self.seven_zip.name})."
        if self.unrar is not None:
            return f"RAR поддерживается через WinRAR ({self.unrar.name})."
        if self.bsdtar is not None:
            return (
                "RAR поддерживается через Windows Native (bsdtar). "
                "Для зашифрованных RAR рекомендуется 7-Zip."
            )
        return (
            "Для распаковки RAR установите 7-Zip или WinRAR "
            "(на Windows 11 также используется встроенный tar/libarchive)."
        )


@dataclass
class AppSettings:
    destination: str = ""
    mode: str = "sequential"
    parallel_workers: int = 4
    recursive: bool = False
    separate_folders: bool = True
    window_geometry: str = ""
