"""Cozy Quick Tools Tab — Trim/Speed/Rotate, Target-MB Video Compressor, and Frame Snapshot."""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from converter import (
    SUPPORTED_INPUT_EXTS,
    ConvertResult,
    compress_to_target_mb,
    extract_snapshot,
    inspect_media,
    parse_timestamp,
    trim_video,
)
from themes import CozyPalette


def _fmt_size(n: int) -> str:
    if n <= 0:
        return "0 B"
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


class _ToolSig(QObject):
    progress = Signal(int)
    done = Signal(object)


class _ToolJob(QRunnable):
    def __init__(self, fn, sig: _ToolSig) -> None:
        super().__init__()
        self.fn = fn
        self.sig = sig
        self.setAutoDelete(True)

    def run(self) -> None:
        res = self.fn(lambda p: self.sig.progress.emit(p))
        self.sig.done.emit(res)


class QuickToolsTab(QWidget):
    """Three cozy utility cards: Trim/Speed/Rotate, Compress to Target MB, and Snapshot Grabber."""

    def __init__(self, pal: CozyPalette) -> None:
        super().__init__()
        self.pal = pal
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.cancel_ev = threading.Event()

        self._trim_path: Path | None = None
        self._trim_out: Path | None = None
        self._comp_path: Path | None = None
        self._comp_out: Path | None = None
        self._snap_path: Path | None = None
        self._snap_out: Path | None = None

        self._trim_sig = _ToolSig(self)
        self._comp_sig = _ToolSig(self)
        self._snap_sig = _ToolSig(self)

        self._build_ui()
        self._connect()

    def _video_filter(self) -> str:
        pats = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_INPUT_EXTS))
        return f"Video Files ({pats});;All Files (*.*)"

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # Page header
        hdr = QVBoxLayout()
        hdr.setSpacing(1)
        t = QLabel("Quick Video Tools")
        t.setObjectName("PageTitle")
        s = QLabel("Handy everyday tools — trim clips, change speed/rotation, compress to target MB, or grab crisp thumbnails")
        s.setObjectName("Muted")
        s.setStyleSheet("font-size: 12px;")
        hdr.addWidget(t)
        hdr.addWidget(s)
        root.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 6, 0)
        bl.setSpacing(14)

        # ── Card 1: Trim, Speed & Rotate ─────────────────────────────────────
        c1 = QFrame()
        c1.setObjectName("Card")
        v1 = QVBoxLayout(c1)
        v1.setContentsMargins(16, 14, 16, 14)
        v1.setSpacing(10)

        h1 = QHBoxLayout()
        t1 = QLabel("✂  Trim, Speed & Rotate")
        t1.setObjectName("SectionTitle")
        self.trim_meta = QLabel("Pick a video to cut, speed up/slow down, or rotate")
        self.trim_meta.setObjectName("Muted")
        self.trim_meta.setStyleSheet("font-size: 11px;")
        h1.addWidget(t1)
        h1.addSpacing(8)
        h1.addWidget(self.trim_meta, 1)
        v1.addLayout(h1)

        r1a = QHBoxLayout()
        r1a.setSpacing(8)
        self.trim_edit = QLineEdit()
        self.trim_edit.setReadOnly(True)
        self.trim_edit.setPlaceholderText("Choose a video file…")
        self.btn_trim_pick = QPushButton("Choose Video…")
        self.btn_trim_pick.setObjectName("AccentSoft")
        self.btn_trim_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        r1a.addWidget(self.trim_edit, 1)
        r1a.addWidget(self.btn_trim_pick)
        v1.addLayout(r1a)

        r1b = QHBoxLayout()
        r1b.setSpacing(8)
        r1b.addWidget(QLabel("Start"))
        self.in_start = QLineEdit()
        self.in_start.setPlaceholderText("00:00")
        self.in_start.setFixedWidth(78)
        r1b.addWidget(self.in_start)

        r1b.addWidget(QLabel("End"))
        self.in_end = QLineEdit()
        self.in_end.setPlaceholderText("End")
        self.in_end.setFixedWidth(78)
        r1b.addWidget(self.in_end)

        r1b.addWidget(QLabel("Speed"))
        self.speed_combo = QComboBox()
        for lbl, val in [("0.5x", 0.5), ("0.75x", 0.75), ("1x Normal", 1.0), ("1.25x", 1.25), ("1.5x", 1.5), ("2x", 2.0)]:
            self.speed_combo.addItem(lbl, val)
        self.speed_combo.setCurrentIndex(2)
        r1b.addWidget(self.speed_combo)

        r1b.addWidget(QLabel("Rotate"))
        self.rot_combo = QComboBox()
        for lbl, deg in [("None", 0), ("90° CW", 90), ("180°", 180), ("90° CCW", 270)]:
            self.rot_combo.addItem(lbl, deg)
        r1b.addWidget(self.rot_combo)

        self.chk_trim_meta = QPushButton("✓ Clean Meta")
        self.chk_trim_meta.setObjectName("TogglePill")
        self.chk_trim_meta.setCheckable(True)
        self.chk_trim_meta.setChecked(True)
        self.chk_trim_meta.setCursor(Qt.CursorShape.PointingHandCursor)
        r1b.addWidget(self.chk_trim_meta)
        r1b.addStretch(1)
        v1.addLayout(r1b)

        r1c = QHBoxLayout()
        r1c.setSpacing(10)
        self.trim_bar = QProgressBar()
        self.trim_bar.setRange(0, 100)
        self.trim_bar.setFixedHeight(6)
        self.trim_status = QLabel("Ready")
        self.trim_status.setObjectName("Muted")
        self.trim_status.setStyleSheet("font-size: 11px;")
        tc1 = QVBoxLayout()
        tc1.setSpacing(3)
        tc1.addWidget(self.trim_status)
        tc1.addWidget(self.trim_bar)
        r1c.addLayout(tc1, 1)

        self.btn_trim_open = QPushButton("Open Output")
        self.btn_trim_open.setVisible(False)
        self.btn_trim_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_trim_run = QPushButton("Export Edited Clip")
        self.btn_trim_run.setObjectName("Primary")
        self.btn_trim_run.setCursor(Qt.CursorShape.PointingHandCursor)
        r1c.addWidget(self.btn_trim_open)
        r1c.addWidget(self.btn_trim_run)
        v1.addLayout(r1c)
        bl.addWidget(c1)

        # ── Card 2: Compress to Target MB ────────────────────────────────────
        c2 = QFrame()
        c2.setObjectName("Card")
        v2 = QVBoxLayout(c2)
        v2.setContentsMargins(16, 14, 16, 14)
        v2.setSpacing(10)

        h2 = QHBoxLayout()
        t2 = QLabel("📦  Compress to Target Size (MB)")
        t2.setObjectName("SectionTitle")
        self.comp_meta = QLabel("Shrink any video to fit Discord, WhatsApp, or Email limits")
        self.comp_meta.setObjectName("Muted")
        self.comp_meta.setStyleSheet("font-size: 11px;")
        h2.addWidget(t2)
        h2.addSpacing(8)
        h2.addWidget(self.comp_meta, 1)
        v2.addLayout(h2)

        r2a = QHBoxLayout()
        r2a.setSpacing(8)
        self.comp_edit = QLineEdit()
        self.comp_edit.setReadOnly(True)
        self.comp_edit.setPlaceholderText("Choose a video file to compress…")
        self.btn_comp_pick = QPushButton("Choose Video…")
        self.btn_comp_pick.setObjectName("AccentSoft")
        self.btn_comp_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        r2a.addWidget(self.comp_edit, 1)
        r2a.addWidget(self.btn_comp_pick)
        v2.addLayout(r2a)

        r2b = QHBoxLayout()
        r2b.setSpacing(8)
        r2b.addWidget(QLabel("Target MB"))
        self.spin_mb = QDoubleSpinBox()
        self.spin_mb.setDecimals(1)
        self.spin_mb.setRange(1.0, 2000.0)
        self.spin_mb.setValue(10.0)
        self.spin_mb.setSuffix(" MB")
        self.spin_mb.setFixedWidth(112)
        r2b.addWidget(self.spin_mb)

        for lbl, mb in [("8 MB · Discord", 8.0), ("16 MB · WhatsApp", 16.0), ("25 MB · Email", 25.0), ("50 MB", 50.0)]:
            b = QPushButton(lbl)
            b.setObjectName("SubtleBtn")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, v=mb: self.spin_mb.setValue(v))
            r2b.addWidget(b)

        r2b.addStretch(1)
        self.chk_comp_meta = QPushButton("✓ Clean Meta")
        self.chk_comp_meta.setObjectName("TogglePill")
        self.chk_comp_meta.setCheckable(True)
        self.chk_comp_meta.setChecked(True)
        self.chk_comp_meta.setCursor(Qt.CursorShape.PointingHandCursor)
        r2b.addWidget(self.chk_comp_meta)
        v2.addLayout(r2b)

        r2c = QHBoxLayout()
        r2c.setSpacing(10)
        self.comp_bar = QProgressBar()
        self.comp_bar.setRange(0, 100)
        self.comp_bar.setFixedHeight(6)
        self.comp_status = QLabel("Ready")
        self.comp_status.setObjectName("Muted")
        self.comp_status.setStyleSheet("font-size: 11px;")
        tc2 = QVBoxLayout()
        tc2.setSpacing(3)
        tc2.addWidget(self.comp_status)
        tc2.addWidget(self.comp_bar)
        r2c.addLayout(tc2, 1)

        self.btn_comp_open = QPushButton("Open Output")
        self.btn_comp_open.setVisible(False)
        self.btn_comp_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_comp_run = QPushButton("Compress Video")
        self.btn_comp_run.setObjectName("Primary")
        self.btn_comp_run.setCursor(Qt.CursorShape.PointingHandCursor)
        r2c.addWidget(self.btn_comp_open)
        r2c.addWidget(self.btn_comp_run)
        v2.addLayout(r2c)
        bl.addWidget(c2)

        # ── Card 3: Frame Snapshot Grabber ───────────────────────────────────
        c3 = QFrame()
        c3.setObjectName("Card")
        v3 = QVBoxLayout(c3)
        v3.setContentsMargins(16, 14, 16, 14)
        v3.setSpacing(10)

        h3 = QHBoxLayout()
        t3 = QLabel("🖼  Frame Snapshot / Thumbnail Grabber")
        t3.setObjectName("SectionTitle")
        self.snap_meta = QLabel("Extract a crisp full-resolution PNG or JPG frame at any timestamp")
        self.snap_meta.setObjectName("Muted")
        self.snap_meta.setStyleSheet("font-size: 11px;")
        h3.addWidget(t3)
        h3.addSpacing(8)
        h3.addWidget(self.snap_meta, 1)
        v3.addLayout(h3)

        r3a = QHBoxLayout()
        r3a.setSpacing(8)
        self.snap_edit = QLineEdit()
        self.snap_edit.setReadOnly(True)
        self.snap_edit.setPlaceholderText("Choose a video file…")
        self.btn_snap_pick = QPushButton("Choose Video…")
        self.btn_snap_pick.setObjectName("AccentSoft")
        self.btn_snap_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        r3a.addWidget(self.snap_edit, 1)
        r3a.addWidget(self.btn_snap_pick)
        v3.addLayout(r3a)

        r3b = QHBoxLayout()
        r3b.setSpacing(8)
        r3b.addWidget(QLabel("Timestamp"))
        self.in_snap_ts = QLineEdit()
        self.in_snap_ts.setPlaceholderText("Auto (middle)")
        self.in_snap_ts.setFixedWidth(110)
        r3b.addWidget(self.in_snap_ts)

        r3b.addWidget(QLabel("Format"))
        self.snap_fmt = QComboBox()
        self.snap_fmt.addItem("PNG (Lossless)", "png")
        self.snap_fmt.addItem("JPG (Compact)", "jpg")
        r3b.addWidget(self.snap_fmt)
        r3b.addStretch(1)

        self.snap_preview = QLabel()
        self.snap_preview.setFixedSize(96, 54)
        self.snap_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.snap_preview.setVisible(False)
        r3b.addWidget(self.snap_preview)

        self.btn_snap_open = QPushButton("Open Image")
        self.btn_snap_open.setVisible(False)
        self.btn_snap_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_snap_run = QPushButton("Grab Frame")
        self.btn_snap_run.setObjectName("Primary")
        self.btn_snap_run.setCursor(Qt.CursorShape.PointingHandCursor)
        r3b.addWidget(self.btn_snap_open)
        r3b.addWidget(self.btn_snap_run)
        v3.addLayout(r3b)

        self.snap_status = QLabel("Ready")
        self.snap_status.setObjectName("Muted")
        self.snap_status.setStyleSheet("font-size: 11px;")
        v3.addWidget(self.snap_status)
        bl.addWidget(c3)
        bl.addStretch(1)

        scroll.setWidget(body)
        root.addWidget(scroll, 1)

    def _connect(self) -> None:
        self.btn_trim_pick.clicked.connect(self._pick_trim)
        self.btn_trim_run.clicked.connect(self._run_trim)
        self.btn_trim_open.clicked.connect(lambda: _reveal(self._trim_out) if self._trim_out else None)
        self._trim_sig.progress.connect(self.trim_bar.setValue)
        self._trim_sig.done.connect(self._on_trim_done)

        self.btn_comp_pick.clicked.connect(self._pick_comp)
        self.btn_comp_run.clicked.connect(self._run_comp)
        self.btn_comp_open.clicked.connect(lambda: _reveal(self._comp_out) if self._comp_out else None)
        self._comp_sig.progress.connect(self.comp_bar.setValue)
        self._comp_sig.done.connect(self._on_comp_done)

        self.btn_snap_pick.clicked.connect(self._pick_snap)
        self.btn_snap_run.clicked.connect(self._run_snap)
        self.btn_snap_open.clicked.connect(lambda: _reveal(self._snap_out) if self._snap_out else None)
        self._snap_sig.done.connect(self._on_snap_done)

    def apply_palette(self, pal: CozyPalette) -> None:
        self.pal = pal

    def _pick_trim(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Select Video to Edit", "", self._video_filter())
        if not f:
            return
        self._trim_path = Path(f)
        self.trim_edit.setText(f)
        try:
            info = inspect_media(self._trim_path)
            self.trim_meta.setText(f"{info.resolution_label}  •  Duration {info.duration_label}  •  {_fmt_size(info.file_size)}")
            self.in_end.setPlaceholderText(info.duration_label or "End")
        except Exception:
            pass

    def _run_trim(self) -> None:
        if not self._trim_path:
            self._pick_trim()
            if not self._trim_path:
                return
        path = self._trim_path
        start_s = parse_timestamp(self.in_start.text())
        end_s = parse_timestamp(self.in_end.text())
        speed = float(self.speed_combo.currentData() or 1.0)
        rot = int(self.rot_combo.currentData() or 0)
        clean_m = self.chk_trim_meta.isChecked()

        self.btn_trim_run.setEnabled(False)
        self.btn_trim_open.setVisible(False)
        self.trim_bar.setValue(4)
        self.trim_status.setText("Processing video…")

        self.pool.start(_ToolJob(
            lambda cb: trim_video(path, start_sec=start_s, end_sec=end_s, speed=speed, rotate_deg=rot, strip_metadata=clean_m, cancel_event=self.cancel_ev, progress_callback=cb),
            self._trim_sig,
        ))

    def _on_trim_done(self, res: ConvertResult) -> None:
        self.btn_trim_run.setEnabled(True)
        if res.success and res.output_path:
            self._trim_out = res.output_path
            self.trim_bar.setValue(100)
            self.trim_status.setText(f"✓ Saved {res.output_path.name} ({_fmt_size(res.output_path.stat().st_size)}) • {res.note} • {res.elapsed_seconds:.2f}s")
            self.btn_trim_open.setVisible(True)
        else:
            self.trim_status.setText(f"Failed: {res.error}")

    def _pick_comp(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Select Video to Compress", "", self._video_filter())
        if not f:
            return
        self._comp_path = Path(f)
        self.comp_edit.setText(f)
        try:
            info = inspect_media(self._comp_path)
            self.comp_meta.setText(f"Original: {_fmt_size(info.file_size)}  •  {info.resolution_label}  •  {info.duration_label}")
        except Exception:
            pass

    def _run_comp(self) -> None:
        if not self._comp_path:
            self._pick_comp()
            if not self._comp_path:
                return
        path = self._comp_path
        mb = float(self.spin_mb.value())
        clean_m = self.chk_comp_meta.isChecked()

        self.btn_comp_run.setEnabled(False)
        self.btn_comp_open.setVisible(False)
        self.comp_bar.setValue(4)
        self.comp_status.setText(f"Compressing to ~{mb:g} MB…")

        self.pool.start(_ToolJob(
            lambda cb: compress_to_target_mb(path, mb, strip_metadata=clean_m, cancel_event=self.cancel_ev, progress_callback=cb),
            self._comp_sig,
        ))

    def _on_comp_done(self, res: ConvertResult) -> None:
        self.btn_comp_run.setEnabled(True)
        if res.success and res.output_path:
            self._comp_out = res.output_path
            self.comp_bar.setValue(100)
            before = _fmt_size(res.input_path.stat().st_size)
            after = _fmt_size(res.output_path.stat().st_size)
            self.comp_status.setText(f"✓ {res.output_path.name}  ({before} → {after})  •  {res.elapsed_seconds:.2f}s")
            self.btn_comp_open.setVisible(True)
        else:
            self.comp_status.setText(f"Failed: {res.error}")

    def _pick_snap(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Select Video for Snapshot", "", self._video_filter())
        if not f:
            return
        self._snap_path = Path(f)
        self.snap_edit.setText(f)
        try:
            info = inspect_media(self._snap_path)
            self.snap_meta.setText(f"{info.resolution_label}  •  Duration {info.duration_label}")
        except Exception:
            pass

    def _run_snap(self) -> None:
        if not self._snap_path:
            self._pick_snap()
            if not self._snap_path:
                return
        path = self._snap_path
        ts = parse_timestamp(self.in_snap_ts.text())
        fmt = str(self.snap_fmt.currentData() or "png")
        self.btn_snap_run.setEnabled(False)
        self.snap_status.setText("Extracting frame…")

        self.pool.start(_ToolJob(
            lambda _cb: extract_snapshot(path, ts, img_format=fmt),
            self._snap_sig,
        ))

    def _on_snap_done(self, res: ConvertResult) -> None:
        self.btn_snap_run.setEnabled(True)
        if res.success and res.output_path:
            self._snap_out = res.output_path
            self.snap_status.setText(f"✓ Saved {res.output_path.name} ({_fmt_size(res.output_path.stat().st_size)}) • {res.note}")
            pix = QPixmap(str(res.output_path)).scaled(96, 54, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.snap_preview.setPixmap(pix)
            self.snap_preview.setVisible(True)
            self.btn_snap_open.setVisible(True)
        else:
            self.snap_status.setText(f"Failed: {res.error}")

    def shutdown(self) -> None:
        self.cancel_ev.set()
        self.pool.clear()
        self.pool.waitForDone(2000)
