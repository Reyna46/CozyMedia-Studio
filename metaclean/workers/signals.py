"""Qt signals for thread-safe communication between background workers and UI."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class WorkerSignals(QObject):
    inspection_ready = Signal(str, object)      # (file_key, InspectionReport)
    thumbnail_ready = Signal(str, bytes)        # (file_key, png_bytes)
    file_stage = Signal(str, str)               # (file_key, stage_name)
    file_progress = Signal(str, int)            # (file_key, percent 0..100)
    file_finished = Signal(str, object)         # (file_key, CleanResult)
    batch_finished = Signal()
