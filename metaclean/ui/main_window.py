"""Main application window for MetaClean."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from metaclean.core.formats import ALL_SUPPORTED_EXTENSIONS, collect_files_from_paths
from metaclean.core.models import (
    BatchSettings,
    CleanMode,
    CleanResult,
    InspectionReport,
    JobStatus,
    VerificationStatus,
)
from metaclean.ui.dialogs import AboutDialog, SettingsDialog, confirm_deep_clean_lossy
from metaclean.ui.drop_zone import DropZoneWidget
from metaclean.ui.inspector_widget import InspectorWidget
from metaclean.ui.queue_widget import BatchQueueWidget
from metaclean.version import APP_NAME, APP_VERSION
from metaclean.workers.queue_manager import BatchQueueManager


class MainWindow(QMainWindow):
    """MetaClean main desktop window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — Offline Metadata Cleaner & Verifier")
        self.resize(1280, 800)
        self.setMinimumSize(1020, 680)

        self.settings = BatchSettings(concurrency=min(4, max(2, os.cpu_count() or 4)))
        self.manager = BatchQueueManager(self, concurrency=self.settings.concurrency)
        self._last_output_dir: Path | None = None
        self._batch_total = 0
        self._batch_done = 0

        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Top Header Bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(64)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 10, 20, 10)
        hl.setSpacing(14)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        title = QLabel(APP_NAME)
        title.setObjectName("AppTitle")
        subtitle = QLabel("100% Offline • Format-Aware Metadata Removal & Verification")
        subtitle.setObjectName("AppSubtitle")
        brand_col.addWidget(title)
        brand_col.addWidget(subtitle)
        hl.addLayout(brand_col)

        hl.addStretch(1)

        # Mode Selector (Lossless Clean vs Deep Clean)
        mode_label = QLabel("Mode:")
        mode_label.setObjectName("MutedLabel")
        hl.addWidget(mode_label)

        self.btn_lossless = QPushButton("Lossless Clean")
        self.btn_lossless.setObjectName("ModeButton")
        self.btn_lossless.setCheckable(True)
        self.btn_lossless.setChecked(True)
        self.btn_lossless.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lossless.setToolTip(
            "Default: Removes optional metadata without re-encoding media whenever technically possible."
        )

        self.btn_deep = QPushButton("Deep Clean")
        self.btn_deep.setObjectName("ModeButton")
        self.btn_deep.setCheckable(True)
        self.btn_deep.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_deep.setToolTip(
            "Reconstructs media into a fresh, sanitized container (warns before lossy re-encoding)."
        )

        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_group.addButton(self.btn_lossless)
        self.mode_group.addButton(self.btn_deep)

        hl.addWidget(self.btn_lossless)
        hl.addWidget(self.btn_deep)

        self.btn_settings = QPushButton("Settings")
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about = QPushButton("About")
        self.btn_about.setCursor(Qt.CursorShape.PointingHandCursor)
        hl.addSpacing(8)
        hl.addWidget(self.btn_settings)
        hl.addWidget(self.btn_about)

        root.addWidget(header)

        # 2. Main Split Content Area
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 14)
        body_layout.setSpacing(14)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(6)

        # Left Pane: Drop Zone + Queue
        left_card = QFrame()
        left_card.setObjectName("Card")
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(14, 14, 14, 14)
        ll.setSpacing(12)

        self.drop_zone = DropZoneWidget()
        ll.addWidget(self.drop_zone)

        queue_hdr = QHBoxLayout()
        self.queue_title = QLabel("Processing Queue (0)")
        self.queue_title.setObjectName("SectionTitle")
        self.btn_clear_queue = QPushButton("Clear Queue")
        self.btn_clear_queue.setObjectName("SmallIconButton")
        self.btn_clear_queue.setCursor(Qt.CursorShape.PointingHandCursor)
        queue_hdr.addWidget(self.queue_title)
        queue_hdr.addStretch(1)
        queue_hdr.addWidget(self.btn_clear_queue)
        ll.addLayout(queue_hdr)

        self.queue_widget = BatchQueueWidget()
        ll.addWidget(self.queue_widget, 1)

        # Right Pane: Metadata Inspector
        self.inspector_widget = InspectorWidget()

        splitter.addWidget(left_card)
        splitter.addWidget(self.inspector_widget)
        splitter.setSizes([520, 740])

        body_layout.addWidget(splitter)
        root.addWidget(body, 1)

        # 3. Bottom Action Bar
        bottom = QFrame()
        bottom.setObjectName("BottomBar")
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(20, 12, 20, 14)
        bl.setSpacing(10)

        # Overall batch progress bar
        prog_row = QHBoxLayout()
        self.batch_status_label = QLabel("Ready • No files queued")
        self.batch_status_label.setObjectName("MutedLabel")
        self.overall_progress = QProgressBar()
        self.overall_progress.setRange(0, 100)
        self.overall_progress.setValue(0)
        self.overall_progress.setFixedHeight(8)
        prog_row.addWidget(self.batch_status_label)
        prog_row.addWidget(self.overall_progress, 1)
        bl.addLayout(prog_row)

        # Output folder + primary action buttons
        act_row = QHBoxLayout()
        act_row.setSpacing(10)

        out_lbl = QLabel("Output Folder:")
        out_lbl.setObjectName("MutedLabel")
        self.output_dir_edit = QLineEdit()
        self.output_dir_edit.setReadOnly(True)
        self.output_dir_edit.setPlaceholderText("Same folder as source (adds _clean suffix)")
        self.btn_choose_out = QPushButton("Browse…")
        self.btn_choose_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_out = QPushButton("Same as Source")
        self.btn_reset_out.setObjectName("SmallIconButton")
        self.btn_open_out = QPushButton("Open Output Folder")
        self.btn_open_out.setCursor(Qt.CursorShape.PointingHandCursor)

        act_row.addWidget(out_lbl)
        act_row.addWidget(self.output_dir_edit, 1)
        act_row.addWidget(self.btn_choose_out)
        act_row.addWidget(self.btn_reset_out)
        act_row.addWidget(self.btn_open_out)
        act_row.addSpacing(12)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("DangerButton")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_clean_all = QPushButton("Remove All Metadata")
        self.btn_clean_all.setObjectName("PrimaryButton")
        self.btn_clean_all.setCursor(Qt.CursorShape.PointingHandCursor)

        act_row.addWidget(self.btn_cancel)
        act_row.addWidget(self.btn_clean_all)
        bl.addLayout(act_row)

        root.addWidget(bottom)

    def _connect_signals(self) -> None:
        self.drop_zone.paths_dropped.connect(self._add_paths)
        self.drop_zone.add_files_clicked.connect(self._on_add_files)
        self.drop_zone.add_folder_clicked.connect(self._on_add_folder)

        self.btn_lossless.clicked.connect(lambda: self._set_mode(CleanMode.LOSSLESS))
        self.btn_deep.clicked.connect(lambda: self._set_mode(CleanMode.DEEP))
        self.btn_settings.clicked.connect(self._on_settings)
        self.btn_about.clicked.connect(self._on_about)
        self.btn_clear_queue.clicked.connect(self._on_clear_queue)

        self.btn_choose_out.clicked.connect(self._on_choose_output_dir)
        self.btn_reset_out.clicked.connect(self._on_reset_output_dir)
        self.btn_open_out.clicked.connect(self._on_open_output_dir)

        self.btn_clean_all.clicked.connect(self._on_start_clean)
        self.btn_cancel.clicked.connect(self._on_cancel)

        self.queue_widget.record_selected.connect(self.inspector_widget.show_record)
        self.queue_widget.retry_requested.connect(self._on_retry_file)
        self.queue_widget.remove_requested.connect(self._on_remove_file)

        # Worker signals
        sig = self.manager.signals
        sig.inspection_ready.connect(self._on_inspection_ready)
        sig.thumbnail_ready.connect(self._on_thumbnail_ready)
        sig.file_stage.connect(self._on_file_stage)
        sig.file_progress.connect(self._on_file_progress)
        sig.file_finished.connect(self._on_file_finished)
        sig.batch_finished.connect(self._on_batch_finished)

    def _set_mode(self, mode: CleanMode) -> None:
        self.settings.mode = mode

    def _on_add_files(self) -> None:
        ext_list = " ".join(f"*{e}" for e in sorted(ALL_SUPPORTED_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Images or Videos",
            "",
            f"Supported Media ({ext_list});;All Files (*.*)",
        )
        if files:
            self._add_paths([Path(f) for f in files])

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Import")
        if folder:
            self._add_paths([Path(folder)])

    def _add_paths(self, paths: list[Path]) -> None:
        files = collect_files_from_paths(paths, recursive=self.settings.recursive_folders)
        added = 0
        for p in files:
            rec = self.queue_widget.add_file(p)
            if rec is not None:
                added += 1
                self.manager.enqueue_inspection(rec.file_key, rec.file_path)
        if added > 0:
            self._refresh_queue_summary()

    def _on_clear_queue(self) -> None:
        if self.manager.is_running:
            QMessageBox.information(
                self, "Batch Running", "Cancel or wait for the current batch to finish before clearing."
            )
            return
        self.queue_widget.clear_all()
        self.overall_progress.setValue(0)
        self._refresh_queue_summary()

    def _on_remove_file(self, file_key: str) -> None:
        if self.manager.is_running:
            return
        self.queue_widget.remove_file(file_key)
        self._refresh_queue_summary()

    def _on_choose_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self.settings.output_dir = Path(folder)
            self.output_dir_edit.setText(folder)

    def _on_reset_output_dir(self) -> None:
        self.settings.output_dir = None
        self.output_dir_edit.clear()

    def _on_open_output_dir(self) -> None:
        target = self.settings.output_dir or self._last_output_dir
        if target is None:
            rec = self.queue_widget.current_record()
            if rec is not None:
                target = rec.file_path.parent
        if target is not None and target.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        else:
            QMessageBox.information(self, "Output Folder", "No output folder is available yet.")

    def _on_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec():
            dlg.apply_to(self.settings)
            self.manager.set_concurrency(self.settings.concurrency)

    def _on_about(self) -> None:
        AboutDialog(self).exec()

    def _on_start_clean(self) -> None:
        records = self.queue_widget.all_records()
        if not records:
            QMessageBox.information(self, "No Files", "Add one or more image or video files first.")
            return

        # Warn before any lossy re-encoding in Deep Clean
        if self.settings.mode == CleanMode.DEEP:
            lossy_count = sum(
                1
                for r in records
                if r.inspection is None or r.inspection.format_info.lossy_in_deep_mode
            )
            if lossy_count > 0:
                if not confirm_deep_clean_lossy(self, lossy_count, len(records)):
                    return

        items: list[tuple[str, Path]] = []
        for rec in records:
            rec.status = JobStatus.QUEUED
            rec.progress = 0
            rec.result = None
            self.queue_widget.update_record(rec.file_key)
            items.append((rec.file_key, rec.file_path))

        self._batch_total = len(items)
        self._batch_done = 0
        self.overall_progress.setValue(0)
        self._set_running_ui(True)
        self.batch_status_label.setText(
            f"Processing {self._batch_total} file(s) ({self.settings.mode.value.title()} Clean)…"
        )
        self.manager.start_batch(items, self.settings)

    def _on_retry_file(self, file_key: str) -> None:
        if self.manager.is_running:
            return
        rec = self.queue_widget.get_record(file_key)
        if rec is None:
            return
        if self.settings.mode == CleanMode.DEEP and (
            rec.inspection is None or rec.inspection.format_info.lossy_in_deep_mode
        ):
            if not confirm_deep_clean_lossy(self, 1, 1):
                return

        rec.status = JobStatus.QUEUED
        rec.progress = 0
        rec.result = None
        self.queue_widget.update_record(file_key)
        self._batch_total = 1
        self._batch_done = 0
        self.overall_progress.setValue(0)
        self._set_running_ui(True)
        self.batch_status_label.setText(f"Retrying {rec.file_path.name}…")
        self.manager.start_batch([(rec.file_key, rec.file_path)], self.settings)

    def _on_cancel(self) -> None:
        self.btn_cancel.setEnabled(False)
        self.batch_status_label.setText("Cancelling active jobs…")
        self.manager.cancel_all()

    def _on_inspection_ready(self, file_key: str, report: InspectionReport) -> None:
        rec = self.queue_widget.get_record(file_key)
        if rec is None:
            return
        rec.inspection = report
        if not report.format_info.is_supported:
            rec.status = JobStatus.UNSUPPORTED
        elif report.errors:
            rec.status = JobStatus.FAILED
        self.queue_widget.update_record(file_key)

    def _on_thumbnail_ready(self, file_key: str, png_bytes: bytes) -> None:
        self.queue_widget.set_thumbnail(file_key, png_bytes)

    def _on_file_stage(self, file_key: str, stage: str) -> None:
        rec = self.queue_widget.get_record(file_key)
        if rec is None:
            return
        stage_map = {
            "inspecting": JobStatus.INSPECTING,
            "cleaning": JobStatus.CLEANING,
            "verifying": JobStatus.VERIFYING,
        }
        rec.status = stage_map.get(stage, JobStatus.CLEANING)
        self.queue_widget.update_record(file_key)

    def _on_file_progress(self, file_key: str, pct: int) -> None:
        rec = self.queue_widget.get_record(file_key)
        if rec is None:
            return
        rec.progress = pct
        self.queue_widget.update_record(file_key)

    def _on_file_finished(self, file_key: str, result: CleanResult) -> None:
        rec = self.queue_widget.get_record(file_key)
        if rec is None:
            return
        rec.result = result
        rec.progress = 100 if not result.cancelled else rec.progress
        if result.output_path is not None:
            self._last_output_dir = result.output_path.parent

        if result.cancelled:
            rec.status = JobStatus.CANCELLED
        elif result.verification_status == VerificationStatus.VERIFIED_CLEAN:
            rec.status = JobStatus.VERIFIED_CLEAN
        elif result.verification_status == VerificationStatus.PARTIALLY_CLEAN:
            rec.status = JobStatus.PARTIALLY_CLEAN
        elif result.verification_status == VerificationStatus.UNSUPPORTED:
            rec.status = JobStatus.UNSUPPORTED
        else:
            rec.status = JobStatus.FAILED

        self.queue_widget.update_record(file_key)

        self._batch_done += 1
        if self._batch_total > 0:
            self.overall_progress.setValue(int((self._batch_done / self._batch_total) * 100))
            self.batch_status_label.setText(
                f"Completed {self._batch_done} of {self._batch_total} file(s)…"
            )

    def _on_batch_finished(self) -> None:
        self._set_running_ui(False)
        records = self.queue_widget.all_records()
        verified = sum(1 for r in records if r.status == JobStatus.VERIFIED_CLEAN)
        partial = sum(1 for r in records if r.status == JobStatus.PARTIALLY_CLEAN)
        failed = sum(1 for r in records if r.status == JobStatus.FAILED)
        cancelled = sum(1 for r in records if r.status == JobStatus.CANCELLED)

        parts = [f"{verified} verified clean"]
        if partial:
            parts.append(f"{partial} partial")
        if failed:
            parts.append(f"{failed} failed")
        if cancelled:
            parts.append(f"{cancelled} cancelled")
        self.batch_status_label.setText("Done • " + ", ".join(parts))

    def _set_running_ui(self, running: bool) -> None:
        self.btn_clean_all.setEnabled(not running)
        self.btn_cancel.setEnabled(running)
        self.btn_clear_queue.setEnabled(not running)
        self.btn_lossless.setEnabled(not running)
        self.btn_deep.setEnabled(not running)
        self.drop_zone.setEnabled(not running)

    def _refresh_queue_summary(self) -> None:
        count = len(self.queue_widget.all_records())
        self.queue_title.setText(f"Processing Queue ({count})")
        if not self.manager.is_running:
            self.batch_status_label.setText(
                f"Ready • {count} file(s) queued" if count else "Ready • No files queued"
            )

    def closeEvent(self, event) -> None:
        self.manager.shutdown()
        super().closeEvent(event)
