"""Cozy MetaClean Tab — Full metadata inspection, privacy scrubbing, and verification."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QDragEnterEvent, QDragLeaveEvent, QDropEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# Ensure parent root (containing `metaclean` package) is importable
_PARENT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PARENT_ROOT not in sys.path:
    sys.path.insert(0, _PARENT_ROOT)

from metaclean.core.cleaner import clean_file
from metaclean.core.formats import ALL_SUPPORTED_EXTENSIONS
from metaclean.core.inspector import inspect_file
from metaclean.core.models import (
    BatchSettings,
    CleanMode,
    CleanResult,
    InspectionReport,
    VerificationStatus,
)
from themes import CozyPalette


def _fmt_size(n: int) -> str:
    if n <= 0:
        return "0 B"
    if n < 1024:
        return f"{n} B"
    val = float(n)
    for unit in ("KB", "MB", "GB"):
        val /= 1024.0
        if val < 1024.0 or unit == "GB":
            return f"{val:.1f} {unit}" if val >= 10 else f"{val:.2f} {unit}"
    return f"{n} B"


def _reveal(path: Path) -> None:
    if not path.exists():
        return
    if os.name == "nt":
        subprocess.Popen(["explorer", f"/select,{path}"], creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class _ShieldGlyph(QWidget):
    def __init__(self, palette: CozyPalette, size: int = 44) -> None:
        super().__init__()
        self.pal = palette
        self.setFixedSize(size, size)

    def set_palette(self, palette: CozyPalette) -> None:
        self.pal = palette
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(self.pal.sage_bd), 1.5))
        p.setBrush(QColor(self.pal.sage_bg))
        p.drawRoundedRect(2, 2, w - 4, h - 4, 12, 12)

        # Clean shield + checkmark
        pen = QPen(QColor(self.pal.sage_fg), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        # Shield contour
        from PySide6.QtGui import QPainterPath
        path = QPainterPath()
        path.moveTo(w * 0.5, h * 0.20)
        path.lineTo(w * 0.76, h * 0.30)
        path.lineTo(w * 0.74, h * 0.54)
        path.quadTo(w * 0.68, h * 0.74, w * 0.50, h * 0.82)
        path.quadTo(w * 0.32, h * 0.74, w * 0.26, h * 0.54)
        path.lineTo(w * 0.24, h * 0.30)
        path.closeSubpath()
        p.drawPath(path)

        # Inner check
        p.drawLine(int(w * 0.38), int(h * 0.51), int(w * 0.47), int(h * 0.60))
        p.drawLine(int(w * 0.47), int(h * 0.60), int(w * 0.63), int(h * 0.42))
        p.end()


class _MetaSignals(QObject):
    inspected = Signal(str, object)     # key, InspectionReport
    progress = Signal(str, int)         # key, pct
    done = Signal(str, object)          # key, CleanResult
    batch_done = Signal()


class _InspectTask(QRunnable):
    def __init__(self, key: str, path: Path, sig: _MetaSignals) -> None:
        super().__init__()
        self.key = key
        self.path = path
        self.sig = sig
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            rep = inspect_file(self.path)
            self.sig.inspected.emit(self.key, rep)
        except Exception:
            pass


class _CleanTask(QRunnable):
    def __init__(self, key: str, path: Path, settings: BatchSettings, cancel_ev: threading.Event, sig: _MetaSignals, on_end) -> None:
        super().__init__()
        self.key = key
        self.path = path
        self.settings = settings
        self.cancel_ev = cancel_ev
        self.sig = sig
        self.on_end = on_end
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            res = clean_file(
                self.path,
                self.settings,
                cancel_event=self.cancel_ev,
                progress_callback=lambda p: self.sig.progress.emit(self.key, p),
            )
            self.sig.done.emit(self.key, res)
        finally:
            self.on_end()


class _MetaDropArea(QFrame):
    dropped = Signal(list)
    add_files_clicked = Signal()
    add_folder_clicked = Signal()

    def __init__(self, pal: CozyPalette) -> None:
        super().__init__()
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setProperty("dragActive", False)
        self.setMinimumHeight(88)

        row = QHBoxLayout(self)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(14)

        self.glyph = _ShieldGlyph(pal, 44)
        row.addWidget(self.glyph)

        tc = QVBoxLayout()
        tc.setSpacing(2)
        t = QLabel("Drop photos or videos to scrub hidden metadata")
        t.setStyleSheet("font-size: 14px; font-weight: 700; background: transparent;")
        s = QLabel("Removes GPS location, camera model, serials, device info & timestamps  •  JPG, PNG, WEBP, HEIC, AVIF, MP4, MKV, MOV")
        s.setObjectName("Muted")
        s.setStyleSheet("font-size: 11px;")
        tc.addWidget(t)
        tc.addWidget(s)
        row.addLayout(tc, 1)

        bf = QPushButton("+ Add Files")
        bf.setObjectName("AccentSoft")
        bf.setCursor(Qt.CursorShape.PointingHandCursor)
        bf.clicked.connect(self.add_files_clicked.emit)
        bd = QPushButton("Add Folder")
        bd.setCursor(Qt.CursorShape.PointingHandCursor)
        bd.clicked.connect(self.add_folder_clicked.emit)
        row.addWidget(bf)
        row.addWidget(bd)

    def apply_palette(self, pal: CozyPalette) -> None:
        self.glyph.set_palette(pal)

    def _set_active(self, active: bool) -> None:
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e: QDragEnterEvent) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_active(True)

    def dragLeaveEvent(self, e: QDragLeaveEvent) -> None:
        self._set_active(False)

    def dropEvent(self, e: QDropEvent) -> None:
        self._set_active(False)
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)


class _MetaRow(QWidget):
    remove_clicked = Signal(str)

    def __init__(self, key: str, path: Path, pal: CozyPalette) -> None:
        super().__init__()
        self.key = key
        self.path = path
        self.pal = pal
        self.output_path: Path | None = None
        self.report: InspectionReport | None = None
        self.result: CleanResult | None = None
        self.is_done = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 7)

        self.card = QFrame()
        self.card.setObjectName("RowCard")
        outer.addWidget(self.card)

        h = QHBoxLayout(self.card)
        h.setContentsMargins(11, 9, 11, 9)
        h.setSpacing(10)

        ext = path.suffix.lstrip(".").upper() or "FILE"
        self.ext_badge = QLabel(ext)
        self.ext_badge.setFixedSize(48, 26)
        self.ext_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(self.ext_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        mid = QVBoxLayout()
        mid.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.name_lbl = QLabel(path.name)
        self.name_lbl.setStyleSheet("font-weight: 700; font-size: 12px; background: transparent;")
        self.name_lbl.setToolTip(str(path))
        self.name_lbl.setMinimumWidth(60)
        self.name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.name_lbl, 1)

        self.tag_chip = QLabel("Scanning…")
        self.tag_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        top.addWidget(self.tag_chip)
        mid.addLayout(top)

        sz = _fmt_size(path.stat().st_size) if path.is_file() else "—"
        self.info_lbl = QLabel(f"{sz}  •  Click to inspect metadata")
        self.info_lbl.setObjectName("Muted")
        self.info_lbl.setStyleSheet("font-size: 11px;")
        mid.addWidget(self.info_lbl)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFixedHeight(5)
        mid.addWidget(self.bar)
        h.addLayout(mid, 1)

        self.status_lbl = QLabel("Ready")
        self.status_lbl.setFixedSize(88, 26)
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(self.status_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        self.btn_open = QPushButton("Open")
        self.btn_open.setObjectName("RowAction")
        self.btn_open.setFixedHeight(26)
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.clicked.connect(lambda: _reveal(self.output_path) if self.output_path else None)
        self.btn_open.setVisible(False)
        h.addWidget(self.btn_open, 0, Qt.AlignmentFlag.AlignVCenter)

        self.btn_rm = QPushButton("✕")
        self.btn_rm.setObjectName("RowRemove")
        self.btn_rm.setFixedSize(26, 26)
        self.btn_rm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rm.clicked.connect(lambda: self.remove_clicked.emit(self.key))
        h.addWidget(self.btn_rm, 0, Qt.AlignmentFlag.AlignVCenter)

        self._status_kind = "ready"
        self.apply_palette(pal)

    def _pill_css(self, fg: str, bg: str, bd: str) -> str:
        return (
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 7px; padding: 1px 6px; font-size: 10px; font-weight: 800;"
        )

    def apply_palette(self, pal: CozyPalette) -> None:
        self.pal = pal
        is_img = self.path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp", ".gif", ".avif"}
        if is_img:
            self.ext_badge.setStyleSheet(self._pill_css(pal.lav_fg, pal.lav_bg, pal.lav_bd))
        else:
            self.ext_badge.setStyleSheet(self._pill_css(pal.accent_soft_fg, pal.accent_soft_bg, pal.accent_soft_bd))
        self._refresh_badges()

    def _refresh_badges(self) -> None:
        p = self.pal
        if self.report is not None:
            rem = self.report.removable_count
            has_sens = any(f.is_sensitive for f in self.report.removable_fields)
            if rem == 0:
                self.tag_chip.setText("0 removable")
                self.tag_chip.setStyleSheet(self._pill_css(p.sage_fg, p.sage_bg, p.sage_bd))
            elif has_sens:
                self.tag_chip.setText(f"{rem} tags • Privacy!")
                self.tag_chip.setStyleSheet(self._pill_css(p.rose_fg, p.rose_bg, p.rose_bd))
            else:
                self.tag_chip.setText(f"{rem} tags")
                self.tag_chip.setStyleSheet(self._pill_css(p.honey_fg, p.honey_bg, p.honey_bd))
        else:
            self.tag_chip.setStyleSheet(self._pill_css(p.text_muted, p.card, p.border))

        if self._status_kind == "clean":
            self.status_lbl.setStyleSheet(self._pill_css(p.sage_fg, p.sage_bg, p.sage_bd))
        elif self._status_kind == "partial":
            self.status_lbl.setStyleSheet(self._pill_css(p.honey_fg, p.honey_bg, p.honey_bd))
        elif self._status_kind == "fail":
            self.status_lbl.setStyleSheet(self._pill_css(p.rose_fg, p.rose_bg, p.rose_bd))
        elif self._status_kind == "working":
            self.status_lbl.setStyleSheet(self._pill_css(p.accent_soft_fg, p.accent_soft_bg, p.accent_soft_bd))
        else:
            self.status_lbl.setStyleSheet(self._pill_css(p.text_muted, p.card, p.border))

    def set_report(self, rep: InspectionReport) -> None:
        self.report = rep
        sz = _fmt_size(rep.file_size)
        self.info_lbl.setText(f"{sz}  •  {rep.removable_count} removable tag(s) detected")
        self._refresh_badges()

    def set_progress(self, pct: int) -> None:
        self.bar.setValue(pct)
        self._status_kind = "working"
        self.status_lbl.setText(f"{pct}%")
        self._refresh_badges()

    def set_result(self, res: CleanResult) -> None:
        self.result = res
        if res.cancelled:
            self._status_kind = "ready"
            self.status_lbl.setText("Cancelled")
        elif res.verification_status == VerificationStatus.VERIFIED_CLEAN and res.output_path:
            self.is_done = True
            self.output_path = res.output_path
            self.bar.setValue(100)
            self._status_kind = "clean"
            self.status_lbl.setText("Verified ✓")
            self.info_lbl.setText(
                f"{res.output_path.name} ({_fmt_size(res.size_after)})  •  Removed {res.removed_count} tag(s)  •  {res.processing_seconds:.2f}s"
            )
            self.btn_open.setVisible(True)
        elif res.verification_status == VerificationStatus.PARTIALLY_CLEAN and res.output_path:
            self.is_done = True
            self.output_path = res.output_path
            self.bar.setValue(100)
            self._status_kind = "partial"
            self.status_lbl.setText("Partial")
            self.info_lbl.setText(f"Removed {res.removed_count} tag(s) • {len(res.remaining_removable)} remaining")
            self.btn_open.setVisible(True)
        else:
            self._status_kind = "fail"
            self.status_lbl.setText("Failed")
            self.info_lbl.setText((res.error or "Failed")[:90])
        self._refresh_badges()


class MetaCleanTab(QWidget):
    """All-in-one cozy MetaClean tab embedded inside CozyMedia Studio."""

    def __init__(self, pal: CozyPalette) -> None:
        super().__init__()
        self.pal = pal
        self.mode = CleanMode.LOSSLESS
        self.overwrite = False
        self.output_dir: Path | None = None
        self.last_output_dir: Path | None = None

        self.inspect_pool = QThreadPool(self)
        self.inspect_pool.setMaxThreadCount(3)
        self.clean_pool = QThreadPool(self)
        self.clean_pool.setMaxThreadCount(3)
        self.cancel_ev = threading.Event()
        self.sig = _MetaSignals(self)

        self._lock = threading.Lock()
        self._active = 0
        self._total = 0
        self._done_count = 0
        self._clean_ok = 0
        self._start_t = 0.0

        self._paths: dict[str, Path] = {}
        self._items: dict[str, QListWidgetItem] = {}
        self._rows: dict[str, _MetaRow] = {}
        self._selected_key: str | None = None

        self._build_ui()
        self._connect()
        self._refresh_stats()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # Page header
        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(1)
        t = QLabel("MetaClean Privacy Scrubber")
        t.setObjectName("PageTitle")
        s = QLabel("Inspect & permanently strip hidden EXIF, GPS, camera, device & creator metadata offline")
        s.setObjectName("Muted")
        s.setStyleSheet("font-size: 12px;")
        tc.addWidget(t)
        tc.addWidget(s)
        hdr.addLayout(tc)
        hdr.addStretch(1)

        self.pill_files = QLabel("0 Files")
        self.pill_tags = QLabel("0 Hidden Tags")
        hdr.addWidget(self.pill_files)
        hdr.addWidget(self.pill_tags)
        root.addLayout(hdr)

        # Drop zone
        self.drop = _MetaDropArea(self.pal)
        root.addWidget(self.drop)

        # Controls card
        ctrl = QFrame()
        ctrl.setObjectName("Card")
        cl = QVBoxLayout(ctrl)
        cl.setContentsMargins(15, 11, 15, 11)
        cl.setSpacing(9)

        r1 = QHBoxLayout()
        r1.setSpacing(10)
        ml = QLabel("Clean Mode")
        ml.setObjectName("Muted")
        ml.setStyleSheet("font-size: 12px; font-weight: 700;")
        r1.addWidget(ml)

        seg = QFrame()
        seg.setObjectName("SegmentWrap")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(3, 3, 3, 3)
        sh.setSpacing(3)
        self.btn_lossless = QPushButton("Lossless Clean")
        self.btn_lossless.setObjectName("SegBtn")
        self.btn_lossless.setCheckable(True)
        self.btn_lossless.setChecked(True)
        self.btn_lossless.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lossless.setToolTip("Strip metadata cleanly without re-encoding image/video quality")

        self.btn_deep = QPushButton("Deep Clean")
        self.btn_deep.setObjectName("SegBtn")
        self.btn_deep.setCheckable(True)
        self.btn_deep.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_deep.setToolTip("Rebuild containers/pixels for maximum privacy removal")

        grp = QButtonGroup(self)
        grp.setExclusive(True)
        grp.addButton(self.btn_lossless)
        grp.addButton(self.btn_deep)
        sh.addWidget(self.btn_lossless)
        sh.addWidget(self.btn_deep)
        r1.addWidget(seg)

        r1.addStretch(1)

        self.btn_overwrite = QPushButton("Safe Copy (_clean)")
        self.btn_overwrite.setObjectName("TogglePill")
        self.btn_overwrite.setCheckable(True)
        self.btn_overwrite.setChecked(False)
        self.btn_overwrite.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_overwrite.setToolTip("Toggle between saving a safe '_clean' copy vs overwriting original files")
        r1.addWidget(self.btn_overwrite)
        cl.addLayout(r1)

        hl = QFrame()
        hl.setObjectName("Hairline")
        cl.addWidget(hl)

        r2 = QHBoxLayout()
        r2.setSpacing(8)
        ol = QLabel("Output")
        ol.setObjectName("Muted")
        ol.setStyleSheet("font-size: 12px; font-weight: 700;")
        r2.addWidget(ol)
        self.out_edit = QLineEdit()
        self.out_edit.setReadOnly(True)
        self.out_edit.setPlaceholderText("Same folder as each source file (saves as filename_clean.ext)")
        r2.addWidget(self.out_edit, 1)
        self.btn_browse = QPushButton("Browse…")
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_same = QPushButton("Same Folder")
        self.btn_same.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open = QPushButton("Open Folder")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        r2.addWidget(self.btn_browse)
        r2.addWidget(self.btn_same)
        r2.addWidget(self.btn_open)
        cl.addLayout(r2)
        root.addWidget(ctrl)

        # Split Queue + Inspector Card
        main_card = QFrame()
        main_card.setObjectName("Card")
        mlay = QVBoxLayout(main_card)
        mlay.setContentsMargins(15, 11, 15, 11)
        mlay.setSpacing(8)

        qh = QHBoxLayout()
        self.q_lbl = QLabel("Privacy Queue (0)")
        self.q_lbl.setObjectName("SectionTitle")
        self.btn_clear_done = QPushButton("Clear Done")
        self.btn_clear_done.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear = QPushButton("Clear All")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        qh.addWidget(self.q_lbl)
        qh.addStretch(1)
        qh.addWidget(self.btn_clear_done)
        qh.addWidget(self.btn_clear)
        mlay.addLayout(qh)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)

        # Left: Queue stack
        self.stack = QStackedWidget()
        empty = QWidget()
        ev = QVBoxLayout(empty)
        ev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        et = QLabel("No files in MetaClean yet")
        et.setObjectName("Muted")
        et.setAlignment(Qt.AlignmentFlag.AlignCenter)
        et.setStyleSheet("font-size: 13px; font-weight: 700;")
        es = QLabel("Drop photos or videos above to scan for hidden GPS, camera, and EXIF tags")
        es.setObjectName("Faint")
        es.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es.setStyleSheet("font-size: 11px;")
        ev.addWidget(et)
        ev.addWidget(es)
        self.stack.addWidget(empty)

        self.list_widget = QListWidget()
        self.list_widget.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.stack.addWidget(self.list_widget)
        splitter.addWidget(self.stack)

        # Right: Metadata Inspector Well
        insp_well = QFrame()
        insp_well.setObjectName("SoftWell")
        insp_well.setMinimumWidth(250)
        il = QVBoxLayout(insp_well)
        il.setContentsMargins(12, 10, 12, 10)
        il.setSpacing(6)
        self.insp_title = QLabel("Metadata Inspector")
        self.insp_title.setStyleSheet("font-size: 12px; font-weight: 800; background: transparent;")
        self.insp_text = QTextEdit()
        self.insp_text.setReadOnly(True)
        self.insp_text.setPlaceholderText("Select any file on the left to inspect its hidden metadata tags before & after cleaning.")
        il.addWidget(self.insp_title)
        il.addWidget(self.insp_text, 1)
        splitter.addWidget(insp_well)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        mlay.addWidget(splitter, 1)
        root.addWidget(main_card, 1)

        # Footer
        foot = QHBoxLayout()
        foot.setSpacing(12)
        sc = QVBoxLayout()
        sc.setSpacing(4)
        self.status_lbl = QLabel("Ready — add photos or videos to scrub metadata")
        self.status_lbl.setObjectName("Muted")
        self.status_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        self.batch_bar = QProgressBar()
        self.batch_bar.setRange(0, 100)
        self.batch_bar.setValue(0)
        self.batch_bar.setFixedHeight(6)
        sc.addWidget(self.status_lbl)
        sc.addWidget(self.batch_bar)
        foot.addLayout(sc, 1)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("Danger")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setEnabled(False)

        self.btn_clean = QPushButton("Clean Metadata")
        self.btn_clean.setObjectName("SagePrimary")
        self.btn_clean.setCursor(Qt.CursorShape.PointingHandCursor)
        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_clean)
        root.addLayout(foot)

        self.apply_palette(self.pal)

    def _connect(self) -> None:
        self.drop.dropped.connect(self.add_paths)
        self.drop.add_files_clicked.connect(self._pick_files)
        self.drop.add_folder_clicked.connect(self._pick_folder)
        self.btn_lossless.clicked.connect(lambda: setattr(self, "mode", CleanMode.LOSSLESS))
        self.btn_deep.clicked.connect(lambda: setattr(self, "mode", CleanMode.DEEP))
        self.btn_overwrite.toggled.connect(self._on_overwrite_toggled)
        self.btn_browse.clicked.connect(self._pick_out)
        self.btn_same.clicked.connect(self._reset_out)
        self.btn_open.clicked.connect(self._open_out)
        self.btn_clear_done.clicked.connect(self._clear_done)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_clean.clicked.connect(self._start)
        self.btn_cancel.clicked.connect(self._cancel)
        self.list_widget.currentItemChanged.connect(self._on_selection_changed)

        self.sig.inspected.connect(self._on_inspected)
        self.sig.progress.connect(self._on_progress)
        self.sig.done.connect(self._on_done)
        self.sig.batch_done.connect(self._on_batch_done)

    def apply_palette(self, pal: CozyPalette) -> None:
        self.pal = pal
        self.drop.apply_palette(pal)
        self.pill_files.setStyleSheet(
            f"background-color: {pal.sage_bg}; color: {pal.sage_fg}; border: 1px solid {pal.sage_bd}; "
            "border-radius: 9px; padding: 4px 10px; font-size: 11px; font-weight: 800;"
        )
        self.pill_tags.setStyleSheet(
            f"background-color: {pal.honey_bg}; color: {pal.honey_fg}; border: 1px solid {pal.honey_bd}; "
            "border-radius: 9px; padding: 4px 10px; font-size: 11px; font-weight: 800;"
        )
        for row in self._rows.values():
            row.apply_palette(pal)
        if self._selected_key:
            self._render_inspector(self._selected_key)

    def _on_overwrite_toggled(self, checked: bool) -> None:
        self.overwrite = checked
        self.btn_overwrite.setText("⚠ Overwrite Originals" if checked else "Safe Copy (_clean)")

    def _pick_files(self) -> None:
        pats = " ".join(f"*{ext}" for ext in sorted(ALL_SUPPORTED_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Photos or Videos for MetaClean", "", f"Images & Videos ({pats});;All Files (*.*)"
        )
        if files:
            self.add_paths([Path(f) for f in files])

    def _pick_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Folder to Scrub")
        if d:
            self.add_paths([Path(d)])

    def add_paths(self, paths: list[Path]) -> None:
        expanded: list[Path] = []
        for p in paths:
            if p.is_dir():
                expanded.extend(sorted(x for x in p.rglob("*") if x.is_file()))
            elif p.is_file():
                expanded.append(p)

        added = 0
        skipped = 0
        for p in expanded:
            if p.suffix.lower() not in ALL_SUPPORTED_EXTENSIONS:
                skipped += 1
                continue
            res = p.resolve()
            key = str(res)
            if key in self._paths:
                continue
            self._paths[key] = res
            item = QListWidgetItem(self.list_widget)
            item.setData(Qt.ItemDataRole.UserRole, key)
            row = _MetaRow(key, res, self.pal)
            row.remove_clicked.connect(self._remove)
            item.setSizeHint(QSize(0, 82))
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, row)
            self._items[key] = item
            self._rows[key] = row
            added += 1
            self.inspect_pool.start(_InspectTask(key, res, self.sig))

        if added and self.list_widget.currentRow() < 0 and self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        self._refresh_stats()
        if skipped:
            self.status_lbl.setText(f"Added {added} file(s) • Skipped {skipped} unsupported file(s)")
        elif added:
            self.status_lbl.setText(f"Added {added} file(s) — scanning hidden metadata…")

    def _refresh_stats(self) -> None:
        total = len(self._paths)
        total_tags = sum(r.report.removable_count for r in self._rows.values() if r.report)
        self.pill_files.setText(f"{total} File{'s' if total != 1 else ''}")
        self.pill_tags.setText(f"{total_tags} Hidden Tag{'s' if total_tags != 1 else ''}")
        self.q_lbl.setText(f"Privacy Queue ({total})")
        self.stack.setCurrentIndex(1 if total > 0 else 0)
        if self._active == 0:
            self.btn_clean.setText(f"Clean {total} File{'s' if total != 1 else ''}" if total else "Clean Metadata")
            self.btn_clean.setEnabled(total > 0)
            self.btn_clear.setEnabled(total > 0)
            self.btn_clear_done.setEnabled(any(r.is_done for r in self._rows.values()))

    def _on_selection_changed(self, current: QListWidgetItem | None, _prev) -> None:
        if current is None:
            self._selected_key = None
            self.insp_text.clear()
            return
        key = current.data(Qt.ItemDataRole.UserRole)
        self._selected_key = key
        self._render_inspector(key)

    def _render_inspector(self, key: str) -> None:
        row = self._rows.get(key)
        if row is None:
            return
        p = self.pal
        self.insp_title.setText(f"Inspector — {row.path.name}")
        lines: list[str] = []

        if row.result and row.result.verification_status == VerificationStatus.VERIFIED_CLEAN:
            lines.append(
                f"<div style='color:{p.sage_fg}; font-weight:700; margin-bottom:8px;'>"
                f"✓ VERIFIED CLEAN — Removed {row.result.removed_count} hidden tag(s)</div>"
            )
            if row.result.removed_fields:
                lines.append(f"<div style='color:{p.text_muted}; font-weight:700;'>Removed Tags:</div>")
                for f in row.result.removed_fields[:40]:
                    val = (f.value or "")[:60]
                    lines.append(
                        f"<div style='font-size:11px; color:{p.text_muted};'>"
                        f"<b style='color:{p.text};'>{f.tag}</b>: {val}</div>"
                    )
        elif row.report is not None:
            rem = row.report.removable_fields
            if not rem:
                lines.append(f"<div style='color:{p.sage_fg}; font-weight:700;'>✓ No removable personal metadata detected!</div>")
            else:
                sens = [f for f in rem if f.is_sensitive]
                if sens:
                    lines.append(
                        f"<div style='color:{p.rose_fg}; font-weight:700; margin-bottom:6px;'>"
                        f"⚠ {len(sens)} Sensitive Privacy Tag(s) (GPS / Device / Author):</div>"
                    )
                    for f in sens[:25]:
                        lines.append(
                            f"<div style='font-size:11px; color:{p.rose_fg};'>• <b>{f.tag}</b>: {(f.value or '')[:55]}</div>"
                        )
                others = [f for f in rem if not f.is_sensitive]
                if others:
                    lines.append(
                        f"<div style='color:{p.honey_fg}; font-weight:700; margin-top:8px; margin-bottom:4px;'>"
                        f"Other Removable Tags ({len(others)}):</div>"
                    )
                    for f in others[:35]:
                        lines.append(
                            f"<div style='font-size:11px; color:{p.text_muted};'>• <b style='color:{p.text};'>{f.tag}</b>: {(f.value or '')[:55]}</div>"
                        )
        else:
            lines.append(f"<div style='color:{p.text_muted};'>Scanning file metadata…</div>")

        self.insp_text.setHtml("".join(lines))

    def _remove(self, key: str) -> None:
        if self._active > 0:
            return
        self._paths.pop(key, None)
        self._rows.pop(key, None)
        item = self._items.pop(key, None)
        if item is not None:
            self.list_widget.takeItem(self.list_widget.row(item))
        if self._selected_key == key:
            self._selected_key = None
            self.insp_text.clear()
        self._refresh_stats()

    def _clear_done(self) -> None:
        if self._active > 0:
            return
        for k in [k for k, r in self._rows.items() if r.is_done]:
            self._remove(k)

    def _clear(self) -> None:
        if self._active > 0:
            return
        self.list_widget.clear()
        self._paths.clear()
        self._items.clear()
        self._rows.clear()
        self._selected_key = None
        self.insp_text.clear()
        self.batch_bar.setValue(0)
        self.status_lbl.setText("Ready — add photos or videos to scrub metadata")
        self._refresh_stats()

    def _pick_out(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select MetaClean Output Folder")
        if d:
            self.output_dir = Path(d)
            self.out_edit.setText(d)

    def _reset_out(self) -> None:
        self.output_dir = None
        self.out_edit.clear()

    def _open_out(self) -> None:
        target = self.output_dir or self.last_output_dir
        if not target and self._paths:
            target = next(iter(self._paths.values())).parent
        if target and target.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _start(self) -> None:
        if self._active > 0 or not self._paths:
            return
        if self.overwrite:
            reply = QMessageBox.warning(
                self,
                "Overwrite Originals?",
                "Overwrite mode will replace your original files in place. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.cancel_ev.clear()
        items = list(self._paths.items())
        with self._lock:
            self._active = len(items)
        self._total = len(items)
        self._done_count = 0
        self._clean_ok = 0
        self._start_t = time.monotonic()

        self.batch_bar.setValue(2)
        self.btn_clean.setEnabled(False)
        self.btn_clear.setEnabled(False)
        self.btn_clear_done.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.status_lbl.setText(f"Cleaning metadata 0 / {self._total}…")

        settings = BatchSettings(
            mode=self.mode,
            output_dir=self.output_dir,
            overwrite_originals=self.overwrite,
        )
        for key, path in items:
            self.clean_pool.start(_CleanTask(key, path, settings, self.cancel_ev, self.sig, self._one_done))

    def _cancel(self) -> None:
        self.cancel_ev.set()
        self.clean_pool.clear()
        self.btn_cancel.setEnabled(False)
        self.status_lbl.setText("Cancelling MetaClean…")

    def _one_done(self) -> None:
        done = False
        with self._lock:
            self._active = max(0, self._active - 1)
            done = self._active == 0
        if done:
            self.sig.batch_done.emit()

    def _on_inspected(self, key: str, rep: InspectionReport) -> None:
        row = self._rows.get(key)
        if row:
            row.set_report(rep)
        if self._selected_key == key:
            self._render_inspector(key)
        self._refresh_stats()

    def _on_progress(self, key: str, pct: int) -> None:
        row = self._rows.get(key)
        if row:
            row.set_progress(pct)

    def _on_done(self, key: str, res: CleanResult) -> None:
        row = self._rows.get(key)
        if row:
            row.set_result(res)
        self._done_count += 1
        if res.verification_status in (VerificationStatus.VERIFIED_CLEAN, VerificationStatus.PARTIALLY_CLEAN):
            self._clean_ok += 1
        if res.output_path:
            self.last_output_dir = res.output_path.parent
        if self._selected_key == key:
            self._render_inspector(key)
        if self._total > 0:
            self.batch_bar.setValue(int((self._done_count / self._total) * 100))
            self.status_lbl.setText(f"Cleaning {self._done_count} / {self._total}…")

    def _on_batch_done(self) -> None:
        elapsed = time.monotonic() - self._start_t
        self.btn_cancel.setEnabled(False)
        self._refresh_stats()
        if self.cancel_ev.is_set():
            self.status_lbl.setText(f"Cancelled • {self._clean_ok} / {self._total} cleaned")
        else:
            self.batch_bar.setValue(100)
            self.status_lbl.setText(f"Done! Verified clean: {self._clean_ok} / {self._total} in {elapsed:.2f}s")

    def shutdown(self) -> None:
        self.cancel_ev.set()
        self.clean_pool.clear()
        self.inspect_pool.clear()
        self.clean_pool.waitForDone(2500)
