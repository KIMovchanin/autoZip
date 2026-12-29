from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import subprocess
import threading

from .backends import detect_backends, extract_archive
from .models import ExtractionJob, ExtractionResult

ProgressCallback = Callable[[str, ExtractionJob | ExtractionResult], None]


class ExtractionEngine:
    """Thread-safe extraction orchestrator with LPT scheduling and instant cancellation."""

    def __init__(self, cancel_event: threading.Event | None = None) -> None:
        self.cancel_event = cancel_event or threading.Event()
        self._lock = threading.Lock()
        self._active_procs: set[subprocess.Popen[str]] = set()

    def register_process(self, proc: subprocess.Popen[str]) -> None:
        with self._lock:
            self._active_procs.add(proc)

    def unregister_process(self, proc: subprocess.Popen[str]) -> None:
        with self._lock:
            self._active_procs.discard(proc)

    def cancel(self) -> None:
        """Signal cooperative cancellation and terminate any active archiver subprocesses."""
        self.cancel_event.set()
        with self._lock:
            procs = list(self._active_procs)
        for proc in procs:
            try:
                if proc.poll() is None:
                    proc.terminate()
            except OSError:
                pass

    def _cancelled_result(self, job: ExtractionJob) -> ExtractionResult:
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

    def run(
        self,
        jobs: list[ExtractionJob],
        parallel: bool = False,
        max_workers: int | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> list[ExtractionResult]:
        if not jobs:
            return []

        capabilities = detect_backends()

        def emit(event_name: str, payload: ExtractionJob | ExtractionResult) -> None:
            if progress_callback is not None:
                progress_callback(event_name, payload)

        if not parallel:
            results: list[ExtractionResult] = []
            for job in jobs:
                if self.cancel_event.is_set():
                    result = self._cancelled_result(job)
                    results.append(result)
                    emit("finished", result)
                    continue

                emit("started", job)
                result = extract_archive(
                    job,
                    capabilities=capabilities,
                    parallel_threads_per_job="on",
                    cancel_event=self.cancel_event,
                    register_proc=self.register_process,
                    unregister_proc=self.unregister_process,
                )
                results.append(result)
                emit("finished", result)
            return results

        cpu_count = os.cpu_count() or 2
        worker_count = max_workers or min(len(jobs), max(2, cpu_count))
        worker_count = max(1, min(worker_count, len(jobs)))
        threads_per_job = str(max(1, cpu_count // worker_count))

        # LPT scheduling: submit largest archives first to minimize tail latency.
        indexed_jobs = sorted(
            enumerate(jobs),
            key=lambda item: (-item[1].size_bytes, item[0]),
        )

        ordered_results: list[ExtractionResult | None] = [None] * len(jobs)

        def run_one(index: int, job: ExtractionJob) -> tuple[int, ExtractionResult]:
            if self.cancel_event.is_set():
                result = self._cancelled_result(job)
                emit("finished", result)
                return index, result

            emit("started", job)
            result = extract_archive(
                job,
                capabilities=capabilities,
                parallel_threads_per_job=threads_per_job,
                cancel_event=self.cancel_event,
                register_proc=self.register_process,
                unregister_proc=self.unregister_process,
            )
            emit("finished", result)
            return index, result

        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(run_one, index, job) for index, job in indexed_jobs]
            for future in as_completed(futures):
                index, result = future.result()
                ordered_results[index] = result

        return [
            item if item is not None else self._cancelled_result(jobs[idx])
            for idx, item in enumerate(ordered_results)
        ]


def run_extraction_jobs(
    jobs: list[ExtractionJob],
    parallel: bool = False,
    max_workers: int | None = None,
    progress_callback: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> list[ExtractionResult]:
    engine = ExtractionEngine(cancel_event=cancel_event)
    return engine.run(
        jobs,
        parallel=parallel,
        max_workers=max_workers,
        progress_callback=progress_callback,
    )
