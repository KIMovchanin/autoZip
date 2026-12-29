from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import os
import shutil
import subprocess
import tarfile
import threading
import time
import zipfile

from .models import BackendCapabilities, ExtractionJob, ExtractionResult

try:
    import py7zr
except ImportError:  # pragma: no cover - optional fallback safety
    py7zr = None  # type: ignore[assignment]

WINDOWS_7ZIP_CANDIDATES: tuple[Path, ...] = (
    Path(r"C:\Program Files\7-Zip\7z.exe"),
    Path(r"C:\Program Files\7-Zip\7zz.exe"),
    Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
    Path(r"C:\Program Files (x86)\7-Zip\7zz.exe"),
)

WINDOWS_UNRAR_CANDIDATES: tuple[Path, ...] = (
    Path(r"C:\Program Files\WinRAR\UnRAR.exe"),
    Path(r"C:\Program Files (x86)\WinRAR\UnRAR.exe"),
)

WINDOWS_BSDTAR_CANDIDATES: tuple[Path, ...] = (
    Path(r"C:\Windows\System32\tar.exe"),
)

# Use native tools for ZIP files >= 2 MB; smaller ZIPs avoid subprocess spawn overhead.
NATIVE_ZIP_THRESHOLD = 2 * 1024 * 1024
COPY_BUFFER_SIZE = 256 * 1024
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_cached_capabilities: BackendCapabilities | None = None
_cache_lock = threading.Lock()


class ExtractionCancelled(Exception):
    """Raised when extraction is cancelled by the user."""


def find_seven_zip_executable() -> Path | None:
    for command_name in ("7z", "7zz"):
        command_path = shutil.which(command_name)
        if command_path:
            return Path(command_path)

    for candidate in WINDOWS_7ZIP_CANDIDATES:
        if candidate.is_file():
            return candidate

    return None


def find_unrar_executable() -> Path | None:
    command_path = shutil.which("unrar")
    if command_path:
        return Path(command_path)

    for candidate in WINDOWS_UNRAR_CANDIDATES:
        if candidate.is_file():
            return candidate

    return None


def _is_bsdtar(executable: Path) -> bool:
    try:
        completed = subprocess.run(
            [str(executable), "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=5,
            check=False,
            creationflags=_CREATE_NO_WINDOW,
        )
        banner = f"{completed.stdout}\n{completed.stderr}".lower()
        return "bsdtar" in banner or "libarchive" in banner
    except (OSError, subprocess.SubprocessError):
        return False


def find_bsdtar_executable() -> Path | None:
    candidates: list[Path] = [path for path in WINDOWS_BSDTAR_CANDIDATES if path.is_file()]
    which_tar = shutil.which("tar")
    if which_tar:
        tar_path = Path(which_tar)
        if all(str(tar_path).lower() != str(existing).lower() for existing in candidates):
            candidates.append(tar_path)

    for candidate in candidates:
        if _is_bsdtar(candidate):
            return candidate

    return None


def detect_backends(force_refresh: bool = False) -> BackendCapabilities:
    global _cached_capabilities
    with _cache_lock:
        if _cached_capabilities is not None and not force_refresh:
            return _cached_capabilities
        caps = BackendCapabilities(
            seven_zip=find_seven_zip_executable(),
            unrar=find_unrar_executable(),
            bsdtar=find_bsdtar_executable(),
            has_py7zr=py7zr is not None,
        )
        _cached_capabilities = caps
        return caps


def rar_backend_message(caps: BackendCapabilities | None = None) -> str | None:
    capabilities = caps or detect_backends()
    if capabilities.can_extract_rar:
        return None
    return capabilities.rar_status_message()


def rar_backend_note(caps: BackendCapabilities | None = None) -> str:
    capabilities = caps or detect_backends()
    return capabilities.rar_status_message()


def _safe_target_path(output_dir: Path, member_name: str) -> Path:
    """Resolve an archive member path safely inside output_dir (Zip Slip protection)."""
    root_resolved = output_dir.resolve()
    normalized = member_name.replace("\\", "/")

    # Reject absolute POSIX paths or Windows drive-prefixed paths.
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise ValueError(f"Обнаружен небезопасный путь в архиве (path traversal): {member_name}")

    candidate = (root_resolved / normalized).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(
            f"Обнаружен небезопасный путь в архиве (path traversal): {member_name}"
        ) from exc

    return candidate


def _decode_zip_filename(info: zipfile.ZipInfo) -> str:
    """Decode legacy non-UTF-8 ZIP member names (common on Russian Windows systems)."""
    if info.flag_bits & 0x800:
        return info.filename

    try:
        raw_bytes = info.filename.encode("cp437")
    except UnicodeEncodeError:
        return info.filename

    for encoding in ("utf-8", "cp866"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue

    return info.filename


def _run_subprocess(
    command: list[str],
    cancel_event: threading.Event | None = None,
    register_proc: Callable[[subprocess.Popen[str]], None] | None = None,
    unregister_proc: Callable[[subprocess.Popen[str]], None] | None = None,
) -> tuple[int, str]:
    """Run an external archiver with zero pipe-deadlock risk and live cancellation."""
    if cancel_event is not None and cancel_event.is_set():
        raise ExtractionCancelled("Отменено пользователем.")

    proc = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        creationflags=_CREATE_NO_WINDOW,
    )

    if register_proc is not None:
        register_proc(proc)

    try:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise ExtractionCancelled("Отменено пользователем.")

        _, stderr = proc.communicate()

        if cancel_event is not None and cancel_event.is_set():
            raise ExtractionCancelled("Отменено пользователем.")

        return proc.returncode, (stderr or "").strip()
    finally:
        if unregister_proc is not None:
            unregister_proc(proc)


def _extract_with_7zip(
    job: ExtractionJob,
    seven_zip_path: Path,
    threads_per_job: str,
    cancel_event: threading.Event | None,
    register_proc: Callable[[subprocess.Popen[str]], None] | None,
    unregister_proc: Callable[[subprocess.Popen[str]], None] | None,
) -> None:
    command = [
        str(seven_zip_path),
        "x",
        str(job.archive_path),
        f"-o{job.output_dir}",
        "-y",
        "-bd",
        f"-mmt={threads_per_job}",
    ]
    returncode, stderr = _run_subprocess(
        command,
        cancel_event=cancel_event,
        register_proc=register_proc,
        unregister_proc=unregister_proc,
    )
    if returncode != 0:
        raise RuntimeError(stderr or f"7-Zip завершился с кодом {returncode}.")


def _extract_with_unrar(
    job: ExtractionJob,
    unrar_path: Path,
    cancel_event: threading.Event | None,
    register_proc: Callable[[subprocess.Popen[str]], None] | None,
    unregister_proc: Callable[[subprocess.Popen[str]], None] | None,
) -> None:
    command = [
        str(unrar_path),
        "x",
        "-o+",
        "-y",
        "-idq",
        str(job.archive_path),
        f"{job.output_dir}{os.sep}",
    ]
    returncode, stderr = _run_subprocess(
        command,
        cancel_event=cancel_event,
        register_proc=register_proc,
        unregister_proc=unregister_proc,
    )
    if returncode != 0:
        raise RuntimeError(stderr or f"UnRAR завершился с кодом {returncode}.")


def _extract_with_bsdtar(
    job: ExtractionJob,
    bsdtar_path: Path,
    cancel_event: threading.Event | None,
    register_proc: Callable[[subprocess.Popen[str]], None] | None,
    unregister_proc: Callable[[subprocess.Popen[str]], None] | None,
) -> None:
    command = [
        str(bsdtar_path),
        "-xf",
        str(job.archive_path),
        "-C",
        str(job.output_dir),
    ]
    returncode, stderr = _run_subprocess(
        command,
        cancel_event=cancel_event,
        register_proc=register_proc,
        unregister_proc=unregister_proc,
    )
    if returncode != 0:
        raise RuntimeError(stderr or f"bsdtar завершился с кодом {returncode}.")


def _extract_zip_python(job: ExtractionJob, cancel_event: threading.Event | None) -> None:
    with zipfile.ZipFile(job.archive_path, "r") as archive_file:
        for info in archive_file.infolist():
            if cancel_event is not None and cancel_event.is_set():
                raise ExtractionCancelled("Отменено пользователем.")

            decoded_name = _decode_zip_filename(info)
            target_path = _safe_target_path(job.output_dir, decoded_name)

            if info.is_dir():
                target_path.mkdir(parents=True, exist_ok=True)
                continue

            target_path.parent.mkdir(parents=True, exist_ok=True)
            with archive_file.open(info, "r") as src, target_path.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=COPY_BUFFER_SIZE)


def _extract_tar_python(job: ExtractionJob, cancel_event: threading.Event | None) -> None:
    with tarfile.open(job.archive_path, mode="r:*") as archive_file:
        for member in archive_file.getmembers():
            if cancel_event is not None and cancel_event.is_set():
                raise ExtractionCancelled("Отменено пользователем.")

            _safe_target_path(job.output_dir, member.name)
            try:
                archive_file.extract(member, path=job.output_dir, filter="data")
            except TypeError:
                # Fallback for older Python versions without extraction filter.
                archive_file.extract(member, path=job.output_dir)


def _extract_7z_python(job: ExtractionJob, cancel_event: threading.Event | None) -> None:
    if py7zr is None:
        raise RuntimeError("Для распаковки 7Z требуется библиотека py7zr или установленный 7-Zip.")

    if cancel_event is not None and cancel_event.is_set():
        raise ExtractionCancelled("Отменено пользователем.")

    with py7zr.SevenZipFile(job.archive_path, mode="r") as archive_file:
        for name in archive_file.getnames():
            if cancel_event is not None and cancel_event.is_set():
                raise ExtractionCancelled("Отменено пользователем.")
            _safe_target_path(job.output_dir, name)

        if cancel_event is not None and cancel_event.is_set():
            raise ExtractionCancelled("Отменено пользователем.")

        archive_file.extractall(path=job.output_dir)


def _cleanup_output_dir(output_dir: Path, created_dir: bool, cancelled: bool) -> None:
    if not created_dir or not output_dir.exists():
        return
    try:
        if cancelled:
            shutil.rmtree(output_dir, ignore_errors=True)
        elif not any(output_dir.iterdir()):
            output_dir.rmdir()
    except OSError:
        pass


def _is_path_traversal_error(exc: Exception) -> bool:
    return isinstance(exc, ValueError) and "path traversal" in str(exc).lower()


def _try_backends(
    candidates: list[tuple[str, Callable[[], None]]],
) -> str:
    errors: list[str] = []
    for name, fn in candidates:
        try:
            fn()
            return name
        except ExtractionCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - try fallback backends
            if _is_path_traversal_error(exc):
                raise
            errors.append(f"{name}: {exc}")

    if not errors:
        raise RuntimeError("Не найден подходящий движок для распаковки данного формата.")
    if len(errors) == 1:
        raise RuntimeError(errors[0].split(": ", 1)[1])
    raise RuntimeError(" | ".join(errors))


def extract_archive(
    job: ExtractionJob,
    capabilities: BackendCapabilities | None = None,
    seven_zip_path: Path | None = None,
    parallel_threads_per_job: str = "on",
    cancel_event: threading.Event | None = None,
    register_proc: Callable[[subprocess.Popen[str]], None] | None = None,
    unregister_proc: Callable[[subprocess.Popen[str]], None] | None = None,
) -> ExtractionResult:
    started_at = time.perf_counter()

    if cancel_event is not None and cancel_event.is_set():
        return ExtractionResult(
            archive_path=job.archive_path,
            archive_type=job.archive_type,
            output_dir=job.output_dir,
            success=False,
            message="Отменено пользователем.",
            duration_seconds=0.0,
            cancelled=True,
            size_bytes=job.size_bytes,
        )

    caps = capabilities or detect_backends()
    effective_7z = seven_zip_path if seven_zip_path is not None else caps.seven_zip
    size_bytes = job.size_bytes
    if size_bytes <= 0:
        try:
            size_bytes = job.archive_path.stat().st_size
        except OSError:
            size_bytes = 0

    created_dir = job.separate_folder and not job.output_dir.exists()
    try:
        job.output_dir.mkdir(parents=True, exist_ok=True)
        candidates: list[tuple[str, Callable[[], None]]] = []

        if job.archive_type == ".zip":
            if size_bytes >= NATIVE_ZIP_THRESHOLD:
                if effective_7z is not None:
                    candidates.append(
                        (
                            "7-Zip",
                            lambda: _extract_with_7zip(
                                job,
                                effective_7z,
                                parallel_threads_per_job,
                                cancel_event,
                                register_proc,
                                unregister_proc,
                            ),
                        )
                    )
                if caps.bsdtar is not None:
                    candidates.append(
                        (
                            "Windows Native",
                            lambda: _extract_with_bsdtar(
                                job, caps.bsdtar, cancel_event, register_proc, unregister_proc
                            ),
                        )
                    )
                candidates.append(("Python ZIP", lambda: _extract_zip_python(job, cancel_event)))
            else:
                candidates.append(("Python ZIP", lambda: _extract_zip_python(job, cancel_event)))
                if effective_7z is not None:
                    candidates.append(
                        (
                            "7-Zip",
                            lambda: _extract_with_7zip(
                                job,
                                effective_7z,
                                parallel_threads_per_job,
                                cancel_event,
                                register_proc,
                                unregister_proc,
                            ),
                        )
                    )
                if caps.bsdtar is not None:
                    candidates.append(
                        (
                            "Windows Native",
                            lambda: _extract_with_bsdtar(
                                job, caps.bsdtar, cancel_event, register_proc, unregister_proc
                            ),
                        )
                    )

        elif job.archive_type == ".7z":
            if effective_7z is not None:
                candidates.append(
                    (
                        "7-Zip",
                        lambda: _extract_with_7zip(
                            job,
                            effective_7z,
                            parallel_threads_per_job,
                            cancel_event,
                            register_proc,
                            unregister_proc,
                        ),
                    )
                )
            if caps.bsdtar is not None:
                candidates.append(
                    (
                        "Windows Native",
                        lambda: _extract_with_bsdtar(
                            job, caps.bsdtar, cancel_event, register_proc, unregister_proc
                        ),
                    )
                )
            if caps.has_py7zr:
                candidates.append(("py7zr", lambda: _extract_7z_python(job, cancel_event)))

        elif job.archive_type == ".rar":
            if effective_7z is not None:
                candidates.append(
                    (
                        "7-Zip",
                        lambda: _extract_with_7zip(
                            job,
                            effective_7z,
                            parallel_threads_per_job,
                            cancel_event,
                            register_proc,
                            unregister_proc,
                        ),
                    )
                )
            if caps.unrar is not None:
                candidates.append(
                    (
                        "WinRAR",
                        lambda: _extract_with_unrar(
                            job, caps.unrar, cancel_event, register_proc, unregister_proc
                        ),
                    )
                )
            if caps.bsdtar is not None:
                candidates.append(
                    (
                        "Windows Native",
                        lambda: _extract_with_bsdtar(
                            job, caps.bsdtar, cancel_event, register_proc, unregister_proc
                        ),
                    )
                )
            if not candidates:
                raise RuntimeError(caps.rar_status_message())

        else:
            # TAR and compressed TAR variants (.tar, .tar.gz, .tgz, .tar.bz2, .tar.xz, .tar.zst, ...)
            if caps.bsdtar is not None:
                candidates.append(
                    (
                        "Windows Native",
                        lambda: _extract_with_bsdtar(
                            job, caps.bsdtar, cancel_event, register_proc, unregister_proc
                        ),
                    )
                )
            candidates.append(("Python TAR", lambda: _extract_tar_python(job, cancel_event)))

        backend_used = _try_backends(candidates)
        return ExtractionResult(
            archive_path=job.archive_path,
            archive_type=job.archive_type,
            output_dir=job.output_dir,
            success=True,
            message=f"Готово ({backend_used})",
            duration_seconds=time.perf_counter() - started_at,
            backend=backend_used,
            size_bytes=size_bytes,
        )
    except ExtractionCancelled:
        _cleanup_output_dir(job.output_dir, created_dir, cancelled=True)
        return ExtractionResult(
            archive_path=job.archive_path,
            archive_type=job.archive_type,
            output_dir=job.output_dir,
            success=False,
            message="Отменено пользователем.",
            duration_seconds=time.perf_counter() - started_at,
            cancelled=True,
            size_bytes=size_bytes,
        )
    except Exception as exc:  # noqa: BLE001 - user-facing error conversion
        _cleanup_output_dir(job.output_dir, created_dir, cancelled=False)
        message = str(exc)
        if job.archive_type == ".rar" and effective_7z is None and caps.unrar is None:
            message = f"{message} (Для зашифрованных или RAR5-архивов установите 7-Zip или WinRAR.)"
        return ExtractionResult(
            archive_path=job.archive_path,
            archive_type=job.archive_type,
            output_dir=job.output_dir,
            success=False,
            message=message,
            duration_seconds=time.perf_counter() - started_at,
            size_bytes=size_bytes,
        )
