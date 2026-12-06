"""Metadata Inspector & Before/After Verification comparison panel."""

from __future__ import annotations

from collections import defaultdict

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from metaclean.core.models import MetadataField, VerificationStatus
from metaclean.ui.queue_widget import QueueRecord
from metaclean.ui.theme import format_bytes


class InspectorWidget(QFrame):
    """Displays metadata before/after cleaning, technical info, and strict verification."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        # Header with thumbnail & filename
        header = QHBoxLayout()
        header.setSpacing(12)

        self.thumb = QLabel()
        self.thumb.setFixedSize(64, 64)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setStyleSheet(
            "background-color: #16202C; border: 1px solid #263445; border-radius: 10px; color: #64748B;"
        )
        self.thumb.setText("Preview")

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self.title_label = QLabel("Select a file to inspect metadata")
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 700; color: #F0FDF9;")
        self.path_label = QLabel("Add images or videos to inspect removable tags vs technical info.")
        self.path_label.setObjectName("MutedLabel")
        self.path_label.setWordWrap(True)
        title_col.addWidget(self.title_label)
        title_col.addWidget(self.path_label)

        header.addWidget(self.thumb)
        header.addLayout(title_col, 1)
        layout.addLayout(header)

        # Verification Banner
        self.banner = QLabel("Ready — pre-clean inspection active.")
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(
            "background-color: #141E2B; color: #94A3B8; border: 1px solid #243242; "
            "border-radius: 8px; padding: 9px 12px; font-weight: 600;"
        )
        layout.addWidget(self.banner)

        # Metrics Grid (Removed / Remaining / Size Before->After / Time)
        metrics_grid = QGridLayout()
        metrics_grid.setSpacing(8)
        self._metric_removed = self._make_metric_card("Removed Fields", "—")
        self._metric_remaining = self._make_metric_card("Remaining Optional", "—")
        self._metric_size = self._make_metric_card("File Size", "—")
        self._metric_time = self._make_metric_card("Processing Time", "—")

        metrics_grid.addWidget(self._metric_removed[0], 0, 0)
        metrics_grid.addWidget(self._metric_remaining[0], 0, 1)
        metrics_grid.addWidget(self._metric_size[0], 0, 2)
        metrics_grid.addWidget(self._metric_time[0], 0, 3)
        layout.addLayout(metrics_grid)

        # Tabs
        self.tabs = QTabWidget()

        # Tab 1: Before / After Diff
        self.diff_table = self._make_table(["Status", "Category", "Field", "Before Value", "After Value"])
        self.tabs.addTab(self.diff_table, "Before / After")

        # Tab 2: Removable Optional Metadata Tree
        self.removable_tree = QTreeWidget()
        self.removable_tree.setHeaderLabels(["Metadata Group / Tag", "Value", "Source"])
        self.removable_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.removable_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.removable_tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.removable_tree.setAlternatingRowColors(True)
        self.tabs.addTab(self.removable_tree, "Removable Metadata")

        # Tab 3: Mandatory Technical Info
        self.tech_table = self._make_table(["Group", "Technical Field", "Value", "Source"])
        self.tabs.addTab(self.tech_table, "Technical Info")

        # Tab 4: Verification Report
        self.verify_text = QTextEdit()
        self.verify_text.setReadOnly(True)
        self.tabs.addTab(self.verify_text, "Verification Report")

        layout.addWidget(self.tabs, 1)

    def _make_metric_card(self, label: str, value: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setStyleSheet(
            "background-color: #141E2B; border: 1px solid #223042; border-radius: 8px;"
        )
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(2)
        lbl = QLabel(label)
        lbl.setStyleSheet("color: #7D90A8; font-size: 11px; border: none;")
        val = QLabel(value)
        val.setStyleSheet("color: #F0FDF9; font-size: 14px; font-weight: 700; border: none;")
        v.addWidget(lbl)
        v.addWidget(val)
        return card, val

    def _make_table(self, headers: list[str]) -> QTableWidget:
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tbl.verticalHeader().setVisible(False)
        hdr = tbl.horizontalHeader()
        for i in range(len(headers)):
            mode = QHeaderView.ResizeMode.Stretch if i >= len(headers) - 2 else QHeaderView.ResizeMode.ResizeToContents
            hdr.setSectionResizeMode(i, mode)
        return tbl

    def show_record(self, record: QueueRecord | None) -> None:
        if record is None:
            self.title_label.setText("Select a file to inspect metadata")
            self.path_label.setText("Add images or videos to inspect removable tags vs technical info.")
            self.thumb.clear()
            self.thumb.setText("Preview")
            self._set_banner("Ready — drop files or click Add Files / Add Folder.", "#94A3B8", "#141E2B")
            self._metric_removed[1].setText("—")
            self._metric_remaining[1].setText("—")
            self._metric_size[1].setText("—")
            self._metric_time[1].setText("—")
            self.diff_table.setRowCount(0)
            self.removable_tree.clear()
            self.tech_table.setRowCount(0)
            self.verify_text.clear()
            return

        self.title_label.setText(record.file_path.name)
        self.path_label.setText(str(record.file_path))

        if record.thumbnail_bytes:
            pix = QPixmap()
            if pix.loadFromData(record.thumbnail_bytes):
                self.thumb.setPixmap(
                    pix.scaled(
                        60,
                        60,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        else:
            self.thumb.clear()
            self.thumb.setText(record.file_path.suffix.lstrip(".").upper()[:4] or "FILE")

        res = record.result
        ins = record.inspection

        if res is not None:
            self._render_result(res)
        elif ins is not None:
            self._render_pre_inspection(ins)
        else:
            self._set_banner("Inspecting file metadata…", "#38BDF8", "#0C2A3B")

    def _set_banner(self, text: str, fg: str, bg: str) -> None:
        self.banner.setText(text)
        self.banner.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {fg}55; "
            "border-radius: 8px; padding: 9px 12px; font-weight: 600;"
        )

    def _render_pre_inspection(self, ins) -> None:
        if not ins.format_info.is_supported:
            self._set_banner(
                ins.format_info.unsupported_reason or "Unsupported format.",
                "#F59E0B",
                "#33220B",
            )
        elif ins.errors:
            self._set_banner(f"Inspection error: {'; '.join(ins.errors)}", "#F87171", "#331418")
        else:
            self._set_banner(
                f"Pre-clean inspection: {ins.removable_count} removable optional field(s) found "
                f"({len(ins.mandatory_fields)} mandatory technical fields will be preserved).",
                "#2DD4BF",
                "#0F2E2E",
            )

        self._metric_removed[1].setText("0 (pending)")
        self._metric_remaining[1].setText(str(ins.removable_count + len(ins.unknown_fields)))
        self._metric_size[1].setText(format_bytes(ins.file_size))
        self._metric_time[1].setText("—")

        self._populate_removable_tree(ins.removable_fields + ins.unknown_fields)
        self._populate_tech_table(ins.mandatory_fields)
        self._populate_diff_pre(ins.removable_fields + ins.unknown_fields)
        self.verify_text.setPlainText(
            "File has not been cleaned yet.\nClick 'Remove All Metadata' to process and verify."
        )

    def _render_result(self, res) -> None:
        if res.cancelled:
            self._set_banner("Processing was cancelled before completion.", "#94A3B8", "#1E2530")
        elif res.verification_status == VerificationStatus.VERIFIED_CLEAN:
            self._set_banner(
                f"VERIFIED CLEAN — {res.removed_count} field(s) removed, 0 removable metadata remaining.",
                "#34D399",
                "#0B2E22",
            )
        elif res.verification_status == VerificationStatus.PARTIALLY_CLEAN:
            rem_total = len(res.remaining_removable) + len(res.remaining_unknown)
            self._set_banner(
                f"PARTIALLY CLEAN — {res.removed_count} removed, {rem_total} field(s) remain. "
                "See Verification Report for details.",
                "#FBBF24",
                "#33250B",
            )
        elif res.verification_status == VerificationStatus.UNSUPPORTED:
            self._set_banner(res.error or "Unsupported format.", "#F59E0B", "#33220B")
        else:
            self._set_banner(f"FAILED — {res.error or 'Verification failed.'}", "#F87171", "#331418")

        rem_total = len(res.remaining_removable) + len(res.remaining_unknown)
        self._metric_removed[1].setText(str(res.removed_count))
        self._metric_remaining[1].setText(str(rem_total))
        self._metric_size[1].setText(
            f"{format_bytes(res.size_before)} → {format_bytes(res.size_after)}"
        )
        self._metric_time[1].setText(f"{res.processing_seconds:.2f} s")

        # Diff table
        self.diff_table.setRowCount(0)
        for f in res.removed_fields:
            self._append_diff_row("REMOVED", f.subgroup or f.group, f.qualified_name, f.value, "—", "#34D399")
        for f in res.remaining_removable:
            self._append_diff_row("REMAINING", f.subgroup or f.group, f.qualified_name, f.value, f.value, "#FBBF24")
        for f in res.remaining_unknown:
            self._append_diff_row("UNKNOWN", "Unclassified", f.qualified_name, f.value, f.value, "#F59E0B")
        for f in res.retained_orientation:
            self._append_diff_row(
                "RETAINED (LOSSLESS)",
                "Orientation",
                f.qualified_name,
                f.value,
                f.value,
                "#38BDF8",
            )

        # Removable tree shows remaining (or before if failed)
        self._populate_removable_tree(res.remaining_removable + res.remaining_unknown)
        if res.after is not None:
            self._populate_tech_table(res.after.mandatory_fields)
        elif res.before is not None:
            self._populate_tech_table(res.before.mandatory_fields)

        # Verification report text
        lines = [
            f"Verification Result : {res.verification_status.value.upper()}",
            f"Processing Mode     : {res.mode.value.title()} Clean",
            f"Lossy Re-encode     : {'Yes' if res.used_lossy_reencode else 'No (Lossless)'}",
            f"Output File         : {res.output_path or 'None'}",
            f"File Size           : {format_bytes(res.size_before)} -> {format_bytes(res.size_after)} "
            f"(delta: {format_bytes(res.size_delta)})",
            f"Processing Time     : {res.processing_seconds:.2f} seconds",
            f"Removed Fields      : {res.removed_count}",
            f"Remaining Removable : {len(res.remaining_removable)}",
            f"Remaining Unknown   : {len(res.remaining_unknown)}",
            f"Playability Check   : {'PASS' if res.playability_ok else 'FAIL'} — {res.playability_details}",
            "",
            "Notes:",
        ]
        for note in res.verification_notes:
            lines.append(f"  • {note}")
        if res.error:
            lines.append(f"\nError:\n  {res.error}")
        self.verify_text.setPlainText("\n".join(lines))

    def _populate_diff_pre(self, fields: list[MetadataField]) -> None:
        self.diff_table.setRowCount(0)
        for f in fields:
            self._append_diff_row("FOUND", f.subgroup or f.group, f.qualified_name, f.value, "(pending)", "#94A3B8")

    def _append_diff_row(
        self, status: str, category: str, field_name: str, before_val: str, after_val: str, color_hex: str
    ) -> None:
        r = self.diff_table.rowCount()
        self.diff_table.insertRow(r)
        s_item = QTableWidgetItem(status)
        s_item.setForeground(QColor(color_hex))
        self.diff_table.setItem(r, 0, s_item)
        self.diff_table.setItem(r, 1, QTableWidgetItem(category))
        self.diff_table.setItem(r, 2, QTableWidgetItem(field_name))
        self.diff_table.setItem(r, 3, QTableWidgetItem(before_val))
        self.diff_table.setItem(r, 4, QTableWidgetItem(after_val))

    def _populate_removable_tree(self, fields: list[MetadataField]) -> None:
        self.removable_tree.clear()
        grouped: dict[str, list[MetadataField]] = defaultdict(list)
        for f in fields:
            grouped[f.subgroup or f.group or "Other"].append(f)

        for grp_name, items in sorted(grouped.items()):
            parent = QTreeWidgetItem([f"{grp_name} ({len(items)})", "", ""])
            parent.setForeground(0, QColor("#2DD4BF"))
            for f in items:
                child = QTreeWidgetItem([f.qualified_name, f.value, f.source])
                parent.addChild(child)
            self.removable_tree.addTopLevelItem(parent)
            parent.setExpanded(True)

    def _populate_tech_table(self, fields: list[MetadataField]) -> None:
        self.tech_table.setRowCount(0)
        for f in fields:
            r = self.tech_table.rowCount()
            self.tech_table.insertRow(r)
            self.tech_table.setItem(r, 0, QTableWidgetItem(f.group))
            self.tech_table.setItem(r, 1, QTableWidgetItem(f.tag))
            self.tech_table.setItem(r, 2, QTableWidgetItem(f.value))
            self.tech_table.setItem(r, 3, QTableWidgetItem(f.source))
