"""Concurrent batch queue manager with cancellation, retry, and pre-inspection."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool

from metaclean.core.cleaner import clean_file
from metaclean.core.inspector import inspect_file
from metaclean.core.models import BatchSettings
from metaclean.core.thumbnails import generate_thumbnail_bytes
from metaclean.workers.signals import WorkerSignals


class _InspectTask(QRunnable):
    def __init__(self, file_key: str, file_path: Path, signals: WorkerSignals) -> None:
        super().__init__()
        self.file_key = file_key
        self.file_path = file_path
        self.signals = signals
        self.setAutoDelete(True)

    def run(self) -> None:
        thumb = generate_thumbnail_bytes(self.file_path, size=(96, 96))
        if thumb:
            self.signals.thumbnail_ready.emit(self.file_key, thumb)
        report = inspect_file(self.file_path)
        self.signals.inspection_ready.emit(self.file_key, report)


class _CleanTask(QRunnable):
    def __init__(
        self,
        file_key: str,
        file_path: Path,
        settings: BatchSettings,
        cancel_event: threading.Event,
        signals: WorkerSignals,
        on_done_callback,
    ) -> None:
        super().__init__()
        self.file_key = file_key
        self.file_path = file_path
        self.settings = settings
        self.cancel_event = cancel_event
        self.signals = signals
        self._on_done_callback = on_done_callback
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = clean_file(
                self.file_path,
                self.settings,
                cancel_event=self.cancel_event,
                progress_callback=lambda pct: self.signals.file_progress.emit(self.file_key, pct),
                stage_callback=lambda stg: self.signals.file_stage.emit(self.file_key, stg),
            )
            self.signals.file_finished.emit(self.file_key, result)
        finally:
            self._on_done_callback()


class BatchQueueManager(QObject):
    """Manages concurrent pre-inspection and metadata cleaning jobs."""

    def __init__(self, parent: QObject | None = None, concurrency: int = 4) -> None:
        super().__init__(parent)
        self.signals = WorkerSignals(self)
        self._inspect_pool = QThreadPool(self)
        self._inspect_pool.setMaxThreadCount(min(4, max(2, concurrency)))

        self._clean_pool = QThreadPool(self)
        self._clean_pool.setMaxThreadCount(max(1, concurrency))

        self._cancel_event = threading.Event()
        self._lock = threading.Lock()
        self._active_jobs = 0

    def set_concurrency(self, count: int) -> None:
        self._clean_pool.setMaxThreadCount(max(1, min(16, count)))

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._active_jobs > 0

    def enqueue_inspection(self, file_key: str, file_path: Path) -> None:
        self._inspect_pool.start(_InspectTask(file_key, file_path, self.signals))

    def start_batch(self, items: list[tuple[str, Path]], settings: BatchSettings) -> None:
        if not items:
            self.signals.batch_finished.emit()
            return
        self.set_concurrency(settings.concurrency)
        self._cancel_event.clear()

        with self._lock:
            self._active_jobs += len(items)

        for file_key, file_path in items:
            task = _CleanTask(
                file_key,
                file_path,
                settings,
                self._cancel_event,
                self.signals,
                self._mark_one_done,
            )
            self._clean_pool.start(task)

    def cancel_all(self) -> None:
        self._cancel_event.set()
        self._clean_pool.clear()

    def _mark_one_done(self) -> None:
        emit_done = False
        with self._lock:
            self._active_jobs = max(0, self._active_jobs - 1)
            if self._active_jobs == 0:
                emit_done = True
        if emit_done:
            self.signals.batch_finished.emit()

    def shutdown(self) -> None:
        self._cancel_event.set()
        self._inspect_pool.clear()
        self._clean_pool.clear()
        self._inspect_pool.waitForDone(3000)
        self._clean_pool.waitForDone(5000)
