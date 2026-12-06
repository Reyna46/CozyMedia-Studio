"""Batch queue widget with thumbnails, status badges, progress bars, and retry/remove actions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from metaclean.core.models import CleanResult, InspectionReport, JobStatus
from metaclean.ui.theme import format_bytes

STATUS_STYLES: dict[JobStatus, tuple[str, str, str]] = {
    JobStatus.QUEUED: ("Queued", "#8B9BB0", "#1A2430"),
    JobStatus.INSPECTING: ("Inspecting…", "#38BDF8", "#0C2A3B"),
    JobStatus.CLEANING: ("Cleaning…", "#2DD4BF", "#0F2E2E"),
    JobStatus.VERIFYING: ("Verifying…", "#2DD4BF", "#0F2E2E"),
    JobStatus.VERIFIED_CLEAN: ("Verified Clean", "#34D399", "#0B2E22"),
    JobStatus.PARTIALLY_CLEAN: ("Partial Clean", "#FBBF24", "#33250B"),
    JobStatus.UNSUPPORTED: ("Unsupported", "#F59E0B", "#33220B"),
    JobStatus.FAILED: ("Failed", "#F87171", "#331418"),
    JobStatus.CANCELLED: ("Cancelled", "#94A3B8", "#1E2530"),
}


@dataclass
class QueueRecord:
    file_key: str
    file_path: Path
    status: JobStatus = JobStatus.QUEUED
    progress: int = 0
    inspection: InspectionReport | None = None
    result: CleanResult | None = None
    thumbnail_bytes: bytes | None = None


class QueueItemRow(QWidget):
    """Single row inside the batch queue list."""

    retry_clicked = Signal(str)
    remove_clicked = Signal(str)

    def __init__(self, record: QueueRecord, parent=None) -> None:
        super().__init__(parent)
        self.file_key = record.file_key

        root = QHBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(12)

        # Thumbnail
        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(52, 52)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setStyleSheet(
            "background-color: #16202C; border: 1px solid #253445; border-radius: 8px; color: #64748B; font-size: 11px;"
        )
        self.thumb_label.setText(record.file_path.suffix.lstrip(".").upper()[:4] or "FILE")
        root.addWidget(self.thumb_label)

        # Middle info + progress bar
        mid = QVBoxLayout()
        mid.setSpacing(4)

        top_line = QHBoxLayout()
        top_line.setSpacing(8)

        self.name_label = QLabel(record.file_path.name)
        self.name_label.setStyleSheet("font-weight: 600; color: #E6EDF3; font-size: 13px;")
        self.name_label.setToolTip(str(record.file_path))

        self.fmt_badge = QLabel(record.file_path.suffix.lstrip(".").upper() or "FILE")
        self.fmt_badge.setStyleSheet(
            "background-color: #1B2838; color: #94A3B8; border-radius: 5px; "
            "padding: 1px 6px; font-size: 10px; font-weight: 600;"
        )

        top_line.addWidget(self.name_label, 1)
        top_line.addWidget(self.fmt_badge)

        self.meta_label = QLabel("Waiting for inspection…")
        self.meta_label.setObjectName("MutedLabel")

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(6)

        mid.addLayout(top_line)
        mid.addWidget(self.meta_label)
        mid.addWidget(self.progress_bar)
        root.addLayout(mid, 1)

        # Right status pill + retry/remove buttons
        right = QVBoxLayout()
        right.setSpacing(6)
        right.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.status_badge = QLabel()
        self.status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_badge.setMinimumWidth(98)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)
        self.btn_retry = QPushButton("Retry")
        self.btn_retry.setObjectName("SmallIconButton")
        self.btn_retry.setVisible(False)
        self.btn_retry.clicked.connect(lambda: self.retry_clicked.emit(self.file_key))

        self.btn_remove = QPushButton("✕")
        self.btn_remove.setObjectName("SmallIconButton")
        self.btn_remove.setToolTip("Remove from queue")
        self.btn_remove.setFixedWidth(28)
        self.btn_remove.clicked.connect(lambda: self.remove_clicked.emit(self.file_key))

        btn_row.addWidget(self.btn_retry)
        btn_row.addWidget(self.btn_remove)

        right.addWidget(self.status_badge)
        right.addLayout(btn_row)
        root.addLayout(right)

        self.update_from_record(record)

    def set_thumbnail(self, png_bytes: bytes) -> None:
        pix = QPixmap()
        if pix.loadFromData(png_bytes):
            scaled = pix.scaled(
                48,
                48,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.thumb_label.setPixmap(scaled)

    def update_from_record(self, record: QueueRecord) -> None:
        label_text, fg, bg = STATUS_STYLES.get(
            record.status, ("Queued", "#8B9BB0", "#1A2430")
        )
        self.status_badge.setText(label_text)
        self.status_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {fg}44; "
            "border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )
        self.progress_bar.setValue(record.progress)

        if record.result is not None:
            res = record.result
            if res.error and res.verification_status.value in ("failed", "unsupported"):
                self.meta_label.setText(res.error[:90])
            else:
                size_str = f"{format_bytes(res.size_before)} → {format_bytes(res.size_after)}"
                self.meta_label.setText(
                    f"Removed {res.removed_count} field(s) • {size_str} • {res.processing_seconds:.2f}s"
                )
        elif record.inspection is not None:
            ins = record.inspection
            if not ins.format_info.is_supported:
                self.meta_label.setText("Unsupported format")
            elif ins.errors:
                self.meta_label.setText(f"Error: {ins.errors[0][:75]}")
            else:
                res_dim = ins.technical_summary.get("resolution", "")
                dim_part = f"{res_dim} • " if res_dim else ""
                self.meta_label.setText(
                    f"{dim_part}{format_bytes(ins.file_size)} • {ins.removable_count} removable tag(s)"
                )
        else:
            try:
                sz = format_bytes(record.file_path.stat().st_size)
                self.meta_label.setText(f"{sz} • Inspecting metadata…")
            except OSError:
                self.meta_label.setText("File unavailable")

        self.btn_retry.setVisible(
            record.status in (JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.PARTIALLY_CLEAN)
        )


class BatchQueueWidget(QListWidget):
    """Queue list managing QueueRecords and emitting selection/retry/remove signals."""

    record_selected = Signal(object)   # QueueRecord | None
    retry_requested = Signal(str)      # file_key
    remove_requested = Signal(str)     # file_key

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSpacing(2)
        self.setUniformItemSizes(False)
        self._records: dict[str, QueueRecord] = {}
        self._items: dict[str, QListWidgetItem] = {}
        self._rows: dict[str, QueueItemRow] = {}
        self.currentItemChanged.connect(self._on_current_changed)

    def add_file(self, file_path: Path) -> QueueRecord | None:
        key = str(file_path.resolve())
        if key in self._records:
            return None
        record = QueueRecord(file_key=key, file_path=file_path.resolve())
        self._records[key] = record

        item = QListWidgetItem(self)
        item.setData(Qt.ItemDataRole.UserRole, key)
        row = QueueItemRow(record, self)
        row.retry_clicked.connect(self.retry_requested.emit)
        row.remove_clicked.connect(self.remove_requested.emit)
        item.setSizeHint(QSize(0, 74))

        self.addItem(item)
        self.setItemWidget(item, row)
        self._items[key] = item
        self._rows[key] = row

        if self.count() == 1:
            self.setCurrentItem(item)
        return record

    def get_record(self, file_key: str) -> QueueRecord | None:
        return self._records.get(file_key)

    def all_records(self) -> list[QueueRecord]:
        return list(self._records.values())

    def current_record(self) -> QueueRecord | None:
        item = self.currentItem()
        if item is None:
            return None
        key = item.data(Qt.ItemDataRole.UserRole)
        return self._records.get(key)

    def update_record(self, file_key: str) -> None:
        rec = self._records.get(file_key)
        row = self._rows.get(file_key)
        if rec and row:
            row.update_from_record(rec)
            if self.current_record() is rec:
                self.record_selected.emit(rec)

    def set_thumbnail(self, file_key: str, png_bytes: bytes) -> None:
        rec = self._records.get(file_key)
        row = self._rows.get(file_key)
        if rec and row:
            rec.thumbnail_bytes = png_bytes
            row.set_thumbnail(png_bytes)
            if self.current_record() is rec:
                self.record_selected.emit(rec)

    def remove_file(self, file_key: str) -> None:
        item = self._items.pop(file_key, None)
        self._rows.pop(file_key, None)
        self._records.pop(file_key, None)
        if item is not None:
            idx = self.row(item)
            self.takeItem(idx)
        if self.count() == 0:
            self.record_selected.emit(None)

    def clear_all(self) -> None:
        self.clear()
        self._records.clear()
        self._items.clear()
        self._rows.clear()
        self.record_selected.emit(None)

    def _on_current_changed(self, current: QListWidgetItem | None, _prev) -> None:
        if current is None:
            self.record_selected.emit(None)
            return
        key = current.data(Qt.ItemDataRole.UserRole)
        self.record_selected.emit(self._records.get(key))
