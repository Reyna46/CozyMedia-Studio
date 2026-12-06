"""CozyMedia Studio — Cozy All-in-One Video Converter, MetaClean & Quick Tools."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

# Ensure parent directory (for `metaclean`) is on sys.path
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
if str(_HERE.parent) not in sys.path:
    sys.path.insert(0, str(_HERE.parent))

from converter import (
    CONCRETE_TARGET_FORMATS,
    SUPPORTED_INPUT_EXTS,
    AudioMode,
    ConvertMode,
    ConvertOptions,
    ConvertResult,
    FpsPreset,
    MediaInfo,
    QualityPreset,
    ResolutionPreset,
    TargetFormat,
    VideoCodec,
    convert_file,
    inspect_media,
    is_supported_video,
    resolve_target_format,
)
from downloader_tab import DownloaderVoiceTab
from metaclean_tab import MetaCleanTab
from themes import CREAM_LATTE, FIRESIDE_DARK, CozyPalette, build_stylesheet, set_win_titlebar_dark
from tools_tab import QuickToolsTab


def _resolve_asset(rel_name: str) -> Path | None:
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        roots.extend([exe_dir, exe_dir / "_internal"])
    roots.append(_HERE)
    for root in roots:
        cand = root / "assets" / rel_name
        if cand.is_file():
            return cand
    return None


def _combo_enum(combo: QComboBox, enum_cls, default):
    val = combo.currentData()
    if isinstance(val, enum_cls):
        return val
    if isinstance(val, str):
        try:
            return enum_cls(val)
        except ValueError:
            pass
    return default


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


def _reveal_in_explorer(path: Path) -> None:
    if not path.exists():
        return
    if os.name == "nt":
        subprocess.Popen(["explorer", f"/select,{path}"], creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


def _ext_colors(ext_upper: str, pal: CozyPalette) -> tuple[str, str, str]:
    if ext_upper == "MKV":
        return pal.sage_fg, pal.sage_bg, pal.sage_bd
    if ext_upper == "MP4":
        return pal.sky_fg, pal.sky_bg, pal.sky_bd
    if ext_upper == "MOV":
        return pal.lav_fg, pal.lav_bg, pal.lav_bd
    if ext_upper in ("WEBM", "GIF"):
        return pal.accent_soft_fg, pal.accent_soft_bg, pal.accent_soft_bd
    if ext_upper == "AVI":
        return pal.honey_fg, pal.honey_bg, pal.honey_bd
    return pal.text_muted, pal.card, pal.border


class _Signals(QObject):
    probed = Signal(str, object)
    progress = Signal(str, int, str)
    done = Signal(str, object)
    batch_done = Signal()


class _ProbeTask(QRunnable):
    def __init__(self, key: str, path: Path, sig: _Signals) -> None:
        super().__init__()
        self.key = key
        self.path = path
        self.sig = sig
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            info = inspect_media(self.path)
            self.sig.probed.emit(self.key, info)
        except Exception:
            pass


class _ConvertTask(QRunnable):
    def __init__(self, key: str, path: Path, out_dir: Path | None, options: ConvertOptions, cancel_ev: threading.Event, sig: _Signals, on_end) -> None:
        super().__init__()
        self.key = key
        self.path = path
        self.out_dir = out_dir
        self.options = options
        self.cancel_ev = cancel_ev
        self.sig = sig
        self.on_end = on_end
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            res = convert_file(
                self.path,
                output_dir=self.out_dir,
                options=self.options,
                cancel_event=self.cancel_ev,
                detail_callback=lambda pct, spd: self.sig.progress.emit(self.key, pct, spd),
            )
            self.sig.done.emit(self.key, res)
        finally:
            self.on_end()


class _CozySwapGlyph(QWidget):
    def __init__(self, pal: CozyPalette, size: int = 44) -> None:
        super().__init__()
        self.pal = pal
        self.setFixedSize(size, size)

    def set_palette(self, pal: CozyPalette) -> None:
        self.pal = pal
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.setPen(QPen(QColor(self.pal.accent_soft_bd), 1.5))
        p.setBrush(QColor(self.pal.accent_soft_bg))
        p.drawRoundedRect(2, 2, w - 4, h - 4, 12, 12)

        pen1 = QPen(QColor(self.pal.accent), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen1)
        p.drawLine(13, 16, 30, 16)
        p.drawLine(25, 11, 30, 16)
        p.drawLine(25, 21, 30, 16)

        pen2 = QPen(QColor(self.pal.sage_fg), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen2)
        p.drawLine(31, 28, 14, 28)
        p.drawLine(19, 23, 14, 28)
        p.drawLine(19, 33, 14, 28)
        p.end()


class _DropArea(QFrame):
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

        self.glyph = _CozySwapGlyph(pal, 44)
        row.addWidget(self.glyph)

        tc = QVBoxLayout()
        tc.setSpacing(2)
        t = QLabel("Drop your videos here")
        t.setStyleSheet("font-size: 14px; font-weight: 700; background: transparent;")
        s = QLabel("MKV, MP4, MOV, WEBM, AVI, WMV, FLV, M4V, TS  •  Convert to video, GIF, or audio")
        s.setObjectName("Muted")
        s.setStyleSheet("font-size: 11px;")
        tc.addWidget(t)
        tc.addWidget(s)
        row.addLayout(tc, 1)

        bf = QPushButton("+ Add Videos")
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


def _make_chip(text: str, fg: str, bg: str, bd: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    lbl.setStyleSheet(
        f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
        "border-radius: 6px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
    )
    return lbl


class _RowWidget(QWidget):
    remove_clicked = Signal(str)
    target_changed = Signal(str)

    def __init__(self, key: str, path: Path, initial_target: TargetFormat, pal: CozyPalette) -> None:
        super().__init__()
        self.key = key
        self.path = path
        self.pal = pal
        self.output_path: Path | None = None
        self.is_done = False
        self._media_info: MediaInfo | None = None
        self._status_kind = "ready"
        self._status_text = "Ready"

        self.src_ext = path.suffix.lstrip(".").upper()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 8)

        self.card = QFrame()
        self.card.setObjectName("RowCard")
        outer.addWidget(self.card)

        h = QHBoxLayout(self.card)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(10)

        dir_wrap = QHBoxLayout()
        dir_wrap.setSpacing(5)
        self.src_badge = QLabel(self.src_ext)
        self.src_badge.setFixedSize(48, 28)
        self.src_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)

        arrow_lbl = QLabel("→")
        arrow_lbl.setObjectName("Faint")
        arrow_lbl.setStyleSheet("font-weight: 800; font-size: 13px;")

        self.fmt_combo = QComboBox()
        self.fmt_combo.setObjectName("RowFmtCombo")
        self.fmt_combo.setFixedHeight(28)
        self.fmt_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fmt_combo.setToolTip("Change output format for this file")
        for tf in CONCRETE_TARGET_FORMATS:
            self.fmt_combo.addItem(tf.short_label, tf.value)
        self.set_target_format(initial_target, emit=False)
        self.fmt_combo.currentIndexChanged.connect(lambda _: self.target_changed.emit(self.key))

        dir_wrap.addWidget(self.src_badge)
        dir_wrap.addWidget(arrow_lbl)
        dir_wrap.addWidget(self.fmt_combo)
        h.addLayout(dir_wrap)

        mid = QVBoxLayout()
        mid.setSpacing(4)

        top_line = QHBoxLayout()
        top_line.setSpacing(6)
        self.name_lbl = QLabel(path.name)
        self.name_lbl.setStyleSheet("font-weight: 700; font-size: 13px; background: transparent;")
        self.name_lbl.setToolTip(str(path))
        self.name_lbl.setMinimumWidth(70)
        self.name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top_line.addWidget(self.name_lbl, 1)

        self.chips_wrap = QWidget(self.card)
        self.chips_wrap.setStyleSheet("background: transparent;")
        self.chips_wrap.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.chips_layout = QHBoxLayout(self.chips_wrap)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(4)
        top_line.addWidget(self.chips_wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        mid.addLayout(top_line)

        self.info_lbl = QLabel("Ready to convert")
        self.info_lbl.setObjectName("Muted")
        self.info_lbl.setStyleSheet("font-size: 11px;")
        mid.addWidget(self.info_lbl)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFixedHeight(6)
        mid.addWidget(self.bar)
        h.addLayout(mid, 1)

        self.status_lbl = QLabel("Ready")
        self.status_lbl.setFixedSize(92, 28)
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(self.status_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        self.btn_reveal = QPushButton("Open")
        self.btn_reveal.setObjectName("RowAction")
        self.btn_reveal.setFixedHeight(28)
        self.btn_reveal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reveal.clicked.connect(lambda: _reveal_in_explorer(self.output_path) if self.output_path else None)
        self.btn_reveal.setVisible(False)
        h.addWidget(self.btn_reveal, 0, Qt.AlignmentFlag.AlignVCenter)

        self.btn_rm = QPushButton("✕")
        self.btn_rm.setObjectName("RowRemove")
        self.btn_rm.setFixedSize(28, 28)
        self.btn_rm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rm.clicked.connect(lambda: self.remove_clicked.emit(self.key))
        h.addWidget(self.btn_rm, 0, Qt.AlignmentFlag.AlignVCenter)

        self.apply_palette(pal)

    def target_format(self) -> TargetFormat:
        return _combo_enum(self.fmt_combo, TargetFormat, TargetFormat.MP4)

    def set_target_format(self, fmt: TargetFormat, *, emit: bool = True) -> None:
        resolved = resolve_target_format(self.path, fmt) or TargetFormat.MP4
        idx = self.fmt_combo.findData(resolved.value)
        if idx >= 0:
            self.fmt_combo.blockSignals(not emit)
            self.fmt_combo.setCurrentIndex(idx)
            self.fmt_combo.blockSignals(False)

    def set_locked(self, locked: bool) -> None:
        self.fmt_combo.setEnabled(not locked)
        self.btn_rm.setEnabled(not locked)

    def apply_palette(self, pal: CozyPalette) -> None:
        self.pal = pal
        fg, bg, bd = _ext_colors(self.src_ext, pal)
        self.src_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 7px; font-size: 10px; font-weight: 800;"
        )
        self._rebuild_chips()
        self._apply_status_style()

    def _apply_status_style(self) -> None:
        p = self.pal
        if self._status_kind == "done":
            fg, bg, bd = p.sage_fg, p.sage_bg, p.sage_bd
            self.bar.setStyleSheet(
                f"QProgressBar {{ background-color: {p.bar_bg}; border: none; border-radius: 4px; color: transparent; }}"
                f"QProgressBar::chunk {{ background: {p.sage_fg}; border-radius: 4px; }}"
            )
        elif self._status_kind == "fail":
            fg, bg, bd = p.rose_fg, p.rose_bg, p.rose_bd
            self.bar.setStyleSheet(
                f"QProgressBar {{ background-color: {p.bar_bg}; border: none; border-radius: 4px; color: transparent; }}"
                f"QProgressBar::chunk {{ background: {p.rose_fg}; border-radius: 4px; }}"
            )
        elif self._status_kind == "working":
            fg, bg, bd = p.accent_soft_fg, p.accent_soft_bg, p.accent_soft_bd
            self.bar.setStyleSheet("")
        else:
            fg, bg, bd = p.text_muted, p.card, p.border
            self.bar.setStyleSheet("")
        self.status_lbl.setText(self._status_text)
        self.status_lbl.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 8px; padding: 0px 6px; font-size: 11px; font-weight: 700;"
        )

    def _rebuild_chips(self) -> None:
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        p = self.pal
        chips: list[QLabel] = []
        info = self._media_info
        if info is None:
            sz = _fmt_size(self.path.stat().st_size) if self.path.is_file() else "—"
            chips.append(_make_chip(sz, p.text_muted, p.card, p.border))
        else:
            if info.resolution_label:
                chips.append(_make_chip(info.resolution_label, p.sky_fg, p.sky_bg, p.sky_bd))
            if info.vcodec:
                chips.append(_make_chip(info.vcodec.upper(), p.text_muted, p.card, p.border))
            if info.acodec:
                chips.append(_make_chip(info.acodec.upper(), p.text_muted, p.card, p.border))
            if info.duration_label:
                chips.append(_make_chip(info.duration_label, p.text_muted, p.card, p.border))
            if info.subtitle_streams > 0:
                chips.append(_make_chip(f"{info.subtitle_streams} SUB", p.honey_fg, p.honey_bg, p.honey_bd))
            chips.append(_make_chip(_fmt_size(info.file_size), p.text_muted, p.card, p.border))

        for ch in chips:
            ch.setParent(self.chips_wrap)
            self.chips_layout.addWidget(ch)
            ch.show()

    def set_media_info(self, info: MediaInfo) -> None:
        self._media_info = info
        self._rebuild_chips()

    def reset_for_run(self) -> None:
        self.is_done = False
        self.output_path = None
        self.btn_reveal.setVisible(False)
        self.bar.setValue(0)
        self.info_lbl.setText("Queued…")
        self._status_kind = "ready"
        self._status_text = "Queued"
        self._apply_status_style()

    def set_progress(self, pct: int, speed: str) -> None:
        self.bar.setValue(pct)
        self._status_kind = "working"
        self._status_text = f"{pct}% • {speed}" if speed else f"{pct}%"
        self.info_lbl.setText(f"Converting… {speed}" if speed else "Converting…")
        self._apply_status_style()

    def set_result(self, res: ConvertResult) -> None:
        if res.cancelled:
            self._status_kind = "ready"
            self._status_text = "Cancelled"
            self.info_lbl.setText("Cancelled by user")
        elif res.success and res.output_path:
            self.is_done = True
            self.output_path = res.output_path
            self.bar.setValue(100)
            self._status_kind = "done"
            self._status_text = "Done ✓"
            out_sz = _fmt_size(res.output_path.stat().st_size)
            self.info_lbl.setText(f"{res.output_path.name} ({out_sz})  •  {res.note}  •  {res.elapsed_seconds:.2f}s")
            self.btn_reveal.setVisible(True)
        else:
            self._status_kind = "fail"
            self._status_text = "Failed"
            err = (res.error or "Conversion failed").replace("\n", " ").strip()
            self.info_lbl.setText(err[:100] + ("…" if len(err) > 100 else ""))
            self.info_lbl.setToolTip(err)
        self._apply_status_style()


class ConverterTab(QWidget):
    """Cozy Multi-Format Video & Audio Converter tab."""

    def __init__(self, pal: CozyPalette) -> None:
        super().__init__()
        self.pal = pal
        self.global_target = TargetFormat.AUTO
        self.mode = ConvertMode.LOSSLESS
        self.video_codec = VideoCodec.AUTO
        self.quality = QualityPreset.HIGH
        self.resolution = ResolutionPreset.ORIGINAL
        self.fps = FpsPreset.ORIGINAL
        self.audio_mode = AudioMode.AUTO
        self.keep_subtitles = True
        self.strip_metadata = False
        self.output_dir: Path | None = None
        self.last_output_dir: Path | None = None

        self.convert_pool = QThreadPool(self)
        self.convert_pool.setMaxThreadCount(2)
        self.probe_pool = QThreadPool(self)
        self.probe_pool.setMaxThreadCount(4)

        self.cancel_ev = threading.Event()
        self.sig = _Signals(self)
        self._lock = threading.Lock()
        self._active = 0
        self._batch_total = 0
        self._batch_finished = 0
        self._batch_ok = 0
        self._batch_start = 0.0

        self._paths: dict[str, Path] = {}
        self._items: dict[str, QListWidgetItem] = {}
        self._rows: dict[str, _RowWidget] = {}

        self._build_ui()
        self._connect()
        self.apply_palette(pal)
        self._refresh_stats()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # Page header
        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(1)
        t = QLabel("Video & Audio Converter")
        t.setObjectName("PageTitle")
        s = QLabel("Instant lossless remux or custom encode — MKV, MP4, MOV, WEBM, AVI, GIF, MP3 & WAV")
        s.setObjectName("Muted")
        s.setStyleSheet("font-size: 12px;")
        tc.addWidget(t)
        tc.addWidget(s)
        hdr.addLayout(tc)
        hdr.addStretch(1)

        self.pill_count = QLabel("0 Videos")
        self.pill_targets = QLabel("Auto Format")
        self.pill_size = QLabel("0 B")
        hdr.addWidget(self.pill_count)
        hdr.addWidget(self.pill_targets)
        hdr.addWidget(self.pill_size)
        root.addLayout(hdr)

        # Drop zone
        self.drop = _DropArea(self.pal)
        root.addWidget(self.drop)

        # Controls card
        settings_card = QFrame()
        settings_card.setObjectName("Card")
        sc_lay = QVBoxLayout(settings_card)
        sc_lay.setContentsMargins(15, 11, 15, 11)
        sc_lay.setSpacing(9)

        # Row 1: Convert To + Mode + Subtitles + Strip Meta
        r1 = QHBoxLayout()
        r1.setSpacing(9)

        fl = QLabel("Convert To")
        fl.setObjectName("Muted")
        fl.setStyleSheet("font-size: 12px; font-weight: 700;")
        r1.addWidget(fl)

        self.global_fmt_combo = QComboBox()
        self.global_fmt_combo.setMinimumWidth(155)
        for tf in TargetFormat:
            self.global_fmt_combo.addItem(tf.label, tf.value)
        r1.addWidget(self.global_fmt_combo)

        seg_wrap = QFrame()
        seg_wrap.setObjectName("SegmentWrap")
        seg_h = QHBoxLayout(seg_wrap)
        seg_h.setContentsMargins(3, 3, 3, 3)
        seg_h.setSpacing(3)

        self.btn_fast = QPushButton("Fast Lossless")
        self.btn_fast.setObjectName("SegBtn")
        self.btn_fast.setCheckable(True)
        self.btn_fast.setChecked(True)
        self.btn_fast.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_reenc = QPushButton("Custom Encode")
        self.btn_reenc.setObjectName("SegBtn")
        self.btn_reenc.setCheckable(True)
        self.btn_reenc.setCursor(Qt.CursorShape.PointingHandCursor)

        grp = QButtonGroup(self)
        grp.setExclusive(True)
        grp.addButton(self.btn_fast)
        grp.addButton(self.btn_reenc)
        seg_h.addWidget(self.btn_fast)
        seg_h.addWidget(self.btn_reenc)
        r1.addWidget(seg_wrap)

        r1.addStretch(1)

        self.chk_subs = QPushButton("✓ Subtitles")
        self.chk_subs.setObjectName("TogglePill")
        self.chk_subs.setCheckable(True)
        self.chk_subs.setChecked(True)
        self.chk_subs.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_subs.toggled.connect(lambda c: self.chk_subs.setText("✓ Subtitles" if c else "Subtitles"))
        r1.addWidget(self.chk_subs)

        self.chk_meta = QPushButton("Strip Meta")
        self.chk_meta.setObjectName("TogglePill")
        self.chk_meta.setCheckable(True)
        self.chk_meta.setChecked(False)
        self.chk_meta.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_meta.setToolTip("Also scrub metadata tags while converting")
        self.chk_meta.toggled.connect(lambda c: self.chk_meta.setText("✓ Strip Meta" if c else "Strip Meta"))
        r1.addWidget(self.chk_meta)
        sc_lay.addLayout(r1)

        l1 = QFrame()
        l1.setObjectName("Hairline")
        sc_lay.addWidget(l1)

        # Row 2: Custom Encoding
        r2 = QHBoxLayout()
        r2.setSpacing(7)

        def _lbl(text: str) -> QLabel:
            l = QLabel(text)
            l.setObjectName("Muted")
            l.setStyleSheet("font-size: 11px; font-weight: 700;")
            return l

        r2.addWidget(_lbl("Codec"))
        self.codec_combo = QComboBox()
        self.codec_combo.setMinimumWidth(104)
        for lbl, e in [("Auto", VideoCodec.AUTO), ("H.264", VideoCodec.H264), ("H.265", VideoCodec.HEVC), ("VP9", VideoCodec.VP9)]:
            self.codec_combo.addItem(lbl, e.value)
        r2.addWidget(self.codec_combo)

        r2.addWidget(_lbl("Quality"))
        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(124)
        for lbl, e in [("High (18)", QualityPreset.HIGH), ("Balanced (21)", QualityPreset.BALANCED), ("Compact (24)", QualityPreset.COMPACT), ("Small (28)", QualityPreset.SMALL)]:
            self.quality_combo.addItem(lbl, e.value)
        r2.addWidget(self.quality_combo)

        r2.addWidget(_lbl("Size"))
        self.res_combo = QComboBox()
        self.res_combo.setMinimumWidth(92)
        for lbl, e in [("Original", ResolutionPreset.ORIGINAL), ("4K", ResolutionPreset.UHD_4K), ("1080p", ResolutionPreset.FHD_1080), ("720p", ResolutionPreset.HD_720), ("480p", ResolutionPreset.SD_480)]:
            self.res_combo.addItem(lbl, e.value)
        r2.addWidget(self.res_combo)

        r2.addWidget(_lbl("FPS"))
        self.fps_combo = QComboBox()
        self.fps_combo.setMinimumWidth(82)
        for lbl, e in [("Original", FpsPreset.ORIGINAL), ("60 fps", FpsPreset.FPS_60), ("30 fps", FpsPreset.FPS_30), ("24 fps", FpsPreset.FPS_24)]:
            self.fps_combo.addItem(lbl, e.value)
        r2.addWidget(self.fps_combo)

        r2.addWidget(_lbl("Audio"))
        self.audio_combo = QComboBox()
        self.audio_combo.setMinimumWidth(98)
        for lbl, e in [("Auto", AudioMode.AUTO), ("AAC 192k", AudioMode.AAC_192), ("MP3 192k", AudioMode.MP3_192), ("Mute", AudioMode.MUTE)]:
            self.audio_combo.addItem(lbl, e.value)
        r2.addWidget(self.audio_combo)

        r2.addStretch(1)
        self.btn_reset_opts = QPushButton("Reset")
        self.btn_reset_opts.setObjectName("SubtleBtn")
        self.btn_reset_opts.setCursor(Qt.CursorShape.PointingHandCursor)
        r2.addWidget(self.btn_reset_opts)
        sc_lay.addLayout(r2)

        l2 = QFrame()
        l2.setObjectName("Hairline")
        sc_lay.addWidget(l2)

        # Row 3: Output Folder
        r3 = QHBoxLayout()
        r3.setSpacing(8)
        ol = QLabel("Output")
        ol.setObjectName("Muted")
        ol.setStyleSheet("font-size: 12px; font-weight: 700;")
        r3.addWidget(ol)
        self.out_edit = QLineEdit()
        self.out_edit.setReadOnly(True)
        self.out_edit.setPlaceholderText("Same folder as each source file (auto-numbered so originals stay safe)")
        r3.addWidget(self.out_edit, 1)
        self.btn_browse = QPushButton("Browse…")
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_same = QPushButton("Same Folder")
        self.btn_same.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open = QPushButton("Open Folder")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        r3.addWidget(self.btn_browse)
        r3.addWidget(self.btn_same)
        r3.addWidget(self.btn_open)
        sc_lay.addLayout(r3)
        root.addWidget(settings_card)

        # Queue Card
        queue_card = QFrame()
        queue_card.setObjectName("Card")
        qc_lay = QVBoxLayout(queue_card)
        qc_lay.setContentsMargins(15, 11, 15, 11)
        qc_lay.setSpacing(8)

        qh = QHBoxLayout()
        self.q_label = QLabel("Conversion Queue (0)")
        self.q_label.setObjectName("SectionTitle")
        hint = QLabel("Change target format per file directly on each row")
        hint.setObjectName("Faint")
        hint.setStyleSheet("font-size: 11px;")
        self.btn_clear_done = QPushButton("Clear Done")
        self.btn_clear_done.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear = QPushButton("Clear All")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        qh.addWidget(self.q_label)
        qh.addSpacing(8)
        qh.addWidget(hint)
        qh.addStretch(1)
        qh.addWidget(self.btn_clear_done)
        qh.addWidget(self.btn_clear)
        qc_lay.addLayout(qh)

        self.queue_stack = QStackedWidget()
        empty_w = QWidget()
        ev = QVBoxLayout(empty_w)
        ev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        et = QLabel("Your cozy queue is empty")
        et.setObjectName("Muted")
        et.setAlignment(Qt.AlignmentFlag.AlignCenter)
        et.setStyleSheet("font-size: 13px; font-weight: 700;")
        es = QLabel("Drop videos anywhere in this window, or press Ctrl+O")
        es.setObjectName("Faint")
        es.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es.setStyleSheet("font-size: 11px;")
        ev.addWidget(et)
        ev.addWidget(es)
        self.queue_stack.addWidget(empty_w)

        self.list_widget = QListWidget()
        self.list_widget.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.queue_stack.addWidget(self.list_widget)
        qc_lay.addWidget(self.queue_stack, 1)
        root.addWidget(queue_card, 1)

        # Footer
        foot = QHBoxLayout()
        foot.setSpacing(12)
        stat_col = QVBoxLayout()
        stat_col.setSpacing(4)
        self.status_lbl = QLabel("Ready — add videos and pick your format")
        self.status_lbl.setObjectName("Muted")
        self.status_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        self.batch_bar = QProgressBar()
        self.batch_bar.setRange(0, 100)
        self.batch_bar.setValue(0)
        self.batch_bar.setFixedHeight(6)
        stat_col.addWidget(self.status_lbl)
        stat_col.addWidget(self.batch_bar)
        foot.addLayout(stat_col, 1)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("Danger")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setEnabled(False)

        self.btn_convert = QPushButton("Convert All")
        self.btn_convert.setObjectName("Primary")
        self.btn_convert.setCursor(Qt.CursorShape.PointingHandCursor)
        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_convert)
        root.addLayout(foot)

    def _connect(self) -> None:
        self.drop.dropped.connect(self.add_paths)
        self.drop.add_files_clicked.connect(self.pick_files)
        self.drop.add_folder_clicked.connect(self.pick_folder)

        self.global_fmt_combo.currentIndexChanged.connect(self._on_global_format_changed)
        self.btn_fast.clicked.connect(lambda: self._set_mode(ConvertMode.LOSSLESS))
        self.btn_reenc.clicked.connect(lambda: self._set_mode(ConvertMode.REENCODE))
        self.chk_subs.toggled.connect(lambda c: setattr(self, "keep_subtitles", c))
        self.chk_meta.toggled.connect(lambda c: setattr(self, "strip_metadata", c))

        for combo in (self.codec_combo, self.quality_combo, self.res_combo, self.fps_combo, self.audio_combo):
            combo.currentIndexChanged.connect(self._on_custom_option_changed)
        self.btn_reset_opts.clicked.connect(self._reset_custom_options)

        self.btn_browse.clicked.connect(self._pick_out)
        self.btn_same.clicked.connect(self._reset_out)
        self.btn_open.clicked.connect(self._open_out)
        self.btn_clear_done.clicked.connect(self._clear_done)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_convert.clicked.connect(self.start_batch)
        self.btn_cancel.clicked.connect(self.cancel_batch)

        self.sig.probed.connect(self._on_probed)
        self.sig.progress.connect(self._on_progress)
        self.sig.done.connect(self._on_done)
        self.sig.batch_done.connect(self._on_batch_done)

    def apply_palette(self, pal: CozyPalette) -> None:
        self.pal = pal
        self.drop.apply_palette(pal)
        self.pill_count.setStyleSheet(
            f"background-color: {pal.accent_soft_bg}; color: {pal.accent_soft_fg}; border: 1px solid {pal.accent_soft_bd}; "
            "border-radius: 9px; padding: 4px 10px; font-size: 11px; font-weight: 800;"
        )
        self.pill_targets.setStyleSheet(
            f"background-color: {pal.sky_bg}; color: {pal.sky_fg}; border: 1px solid {pal.sky_bd}; "
            "border-radius: 9px; padding: 4px 10px; font-size: 11px; font-weight: 800;"
        )
        self.pill_size.setStyleSheet(
            f"background-color: {pal.card}; color: {pal.text_muted}; border: 1px solid {pal.border}; "
            "border-radius: 9px; padding: 4px 10px; font-size: 11px; font-weight: 700;"
        )
        for row in self._rows.values():
            row.apply_palette(pal)

    def _on_global_format_changed(self, _idx: int) -> None:
        fmt = _combo_enum(self.global_fmt_combo, TargetFormat, TargetFormat.AUTO)
        self.global_target = fmt
        if self._active == 0:
            for row in self._rows.values():
                row.set_target_format(fmt, emit=False)
        self._refresh_stats()

    def _set_mode(self, mode: ConvertMode) -> None:
        self.mode = mode
        self.btn_fast.setChecked(mode == ConvertMode.LOSSLESS)
        self.btn_reenc.setChecked(mode == ConvertMode.REENCODE)

    def _on_custom_option_changed(self, _idx: int) -> None:
        self.video_codec = _combo_enum(self.codec_combo, VideoCodec, VideoCodec.AUTO)
        self.quality = _combo_enum(self.quality_combo, QualityPreset, QualityPreset.HIGH)
        self.resolution = _combo_enum(self.res_combo, ResolutionPreset, ResolutionPreset.ORIGINAL)
        self.fps = _combo_enum(self.fps_combo, FpsPreset, FpsPreset.ORIGINAL)
        self.audio_mode = _combo_enum(self.audio_combo, AudioMode, AudioMode.AUTO)
        if (
            self.video_codec != VideoCodec.AUTO
            or self.resolution != ResolutionPreset.ORIGINAL
            or self.fps != FpsPreset.ORIGINAL
            or self.quality != QualityPreset.HIGH
        ):
            self._set_mode(ConvertMode.REENCODE)

    def _reset_custom_options(self) -> None:
        for c in (self.codec_combo, self.quality_combo, self.res_combo, self.fps_combo, self.audio_combo):
            c.blockSignals(True)
            c.setCurrentIndex(0)
            c.blockSignals(False)
        self.video_codec = VideoCodec.AUTO
        self.quality = QualityPreset.HIGH
        self.resolution = ResolutionPreset.ORIGINAL
        self.fps = FpsPreset.ORIGINAL
        self.audio_mode = AudioMode.AUTO
        self._set_mode(ConvertMode.LOSSLESS)
        self.status_lbl.setText("Reset encoding options to Fast Lossless defaults")

    def pick_files(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_INPUT_EXTS))
        files, _ = QFileDialog.getOpenFileNames(self, "Select Video Files", "", f"Video Files ({patterns});;All Files (*.*)")
        if files:
            self.add_paths([Path(f) for f in files])

    def pick_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Folder Containing Videos")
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
            if not is_supported_video(p):
                skipped += 1
                continue
            res = p.resolve()
            key = str(res)
            if key in self._paths:
                continue
            self._paths[key] = res
            item = QListWidgetItem(self.list_widget)
            row = _RowWidget(key, res, self.global_target, self.pal)
            row.remove_clicked.connect(self._remove)
            row.target_changed.connect(lambda _k: self._refresh_stats())
            item.setSizeHint(QSize(0, 86))
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, row)
            self._items[key] = item
            self._rows[key] = row
            added += 1
            self.probe_pool.start(_ProbeTask(key, res, self.sig))

        self._refresh_stats()
        if skipped:
            self.status_lbl.setText(f"Added {added} video(s) • Skipped {skipped} unsupported file(s)")
        elif added:
            self.status_lbl.setText(f"Added {added} video(s) — ready to convert")

    def _refresh_stats(self) -> None:
        total = len(self._paths)
        total_bytes = sum(p.stat().st_size for p in self._paths.values() if p.is_file())
        self.pill_count.setText(f"{total} Video{'s' if total != 1 else ''}")
        self.pill_size.setText(_fmt_size(total_bytes))

        if total == 0:
            self.pill_targets.setText(self.global_target.label)
        else:
            counts: dict[str, int] = {}
            for r in self._rows.values():
                lbl = r.target_format().short_label
                counts[lbl] = counts.get(lbl, 0) + 1
            parts = [f"{cnt} → {fmt}" for fmt, cnt in list(counts.items())[:3]]
            if len(counts) > 3:
                parts.append(f"+{len(counts) - 3}")
            self.pill_targets.setText("  •  ".join(parts))

        self.q_label.setText(f"Conversion Queue ({total})")
        self.queue_stack.setCurrentIndex(1 if total > 0 else 0)
        if self._active == 0:
            self.btn_convert.setText(f"Convert {total} File{'s' if total != 1 else ''}" if total else "Convert All")
            self.btn_convert.setEnabled(total > 0)
            self.btn_clear.setEnabled(total > 0)
            self.btn_clear_done.setEnabled(any(r.is_done for r in self._rows.values()))

    def _remove(self, key: str) -> None:
        if self._active > 0:
            return
        self._paths.pop(key, None)
        self._rows.pop(key, None)
        item = self._items.pop(key, None)
        if item is not None:
            self.list_widget.takeItem(self.list_widget.row(item))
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
        self.batch_bar.setValue(0)
        self.status_lbl.setText("Ready — add videos and pick your format")
        self._refresh_stats()

    def _pick_out(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Output Folder")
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

    def _set_locked(self, locked: bool) -> None:
        for w in (
            self.global_fmt_combo, self.btn_fast, self.btn_reenc, self.chk_subs, self.chk_meta,
            self.codec_combo, self.quality_combo, self.res_combo, self.fps_combo, self.audio_combo,
            self.btn_reset_opts, self.btn_browse, self.btn_same,
        ):
            w.setEnabled(not locked)
        for row in self._rows.values():
            row.set_locked(locked)

    def start_batch(self) -> None:
        if self._active > 0:
            return
        if not self._paths:
            QMessageBox.information(self, "Empty Queue", "Add at least one video file first.")
            return

        self.cancel_ev.clear()
        items = list(self._paths.items())
        with self._lock:
            self._active = len(items)
        self._batch_total = len(items)
        self._batch_finished = 0
        self._batch_ok = 0
        self._batch_start = time.monotonic()

        self.batch_bar.setValue(2)
        self.btn_convert.setEnabled(False)
        self.btn_clear.setEnabled(False)
        self.btn_clear_done.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self._set_locked(True)
        self.status_lbl.setText(f"Converting 0 / {self._batch_total} file(s)…")

        for key, path in items:
            row = self._rows.get(key)
            row_fmt = row.target_format() if row else self.global_target
            if row:
                row.reset_for_run()
            opts = ConvertOptions(
                target_format=row_fmt,
                mode=self.mode,
                video_codec=self.video_codec,
                quality=self.quality,
                resolution=self.resolution,
                fps=self.fps,
                audio_mode=self.audio_mode,
                keep_subtitles=self.keep_subtitles,
                strip_metadata=self.strip_metadata,
            )
            self.convert_pool.start(_ConvertTask(key, path, self.output_dir, opts, self.cancel_ev, self.sig, self._one_done))

    def cancel_batch(self) -> None:
        if self._active == 0:
            return
        self.cancel_ev.set()
        self.convert_pool.clear()
        self.btn_cancel.setEnabled(False)
        self.status_lbl.setText("Cancelling active conversions…")

    def _one_done(self) -> None:
        done = False
        with self._lock:
            self._active = max(0, self._active - 1)
            done = self._active == 0
        if done:
            self.sig.batch_done.emit()

    def _on_probed(self, key: str, info: MediaInfo) -> None:
        row = self._rows.get(key)
        if row:
            row.set_media_info(info)

    def _on_progress(self, key: str, pct: int, speed: str) -> None:
        row = self._rows.get(key)
        if row:
            row.set_progress(pct, speed)
        if self._batch_total > 0:
            total_pct = sum(r.bar.value() for r in self._rows.values())
            self.batch_bar.setValue(min(99, int(total_pct / self._batch_total)))

    def _on_done(self, key: str, res: ConvertResult) -> None:
        row = self._rows.get(key)
        if row:
            row.set_result(res)
        self._batch_finished += 1
        if res.success:
            self._batch_ok += 1
        if res.output_path:
            self.last_output_dir = res.output_path.parent
        if self._batch_total > 0:
            self.batch_bar.setValue(int((self._batch_finished / self._batch_total) * 100))
            self.status_lbl.setText(f"Converting {self._batch_finished} / {self._batch_total} file(s)…")

    def _on_batch_done(self) -> None:
        elapsed = time.monotonic() - self._batch_start
        self.btn_cancel.setEnabled(False)
        self._set_locked(False)
        self._refresh_stats()
        if self.cancel_ev.is_set():
            self.status_lbl.setText(f"Cancelled • {self._batch_ok} / {self._batch_total} completed")
        else:
            self.batch_bar.setValue(100)
            self.status_lbl.setText(f"Done! Converted {self._batch_ok} / {self._batch_total} file(s) in {elapsed:.2f}s")

    def shutdown(self) -> None:
        self.cancel_ev.set()
        self.convert_pool.clear()
        self.probe_pool.clear()
        self.convert_pool.waitForDone(2500)


class MainWindow(QMainWindow):
    """CozyMedia Studio — Unified Video Converter + MetaClean + Quick Tools."""

    def __init__(self) -> None:
        super().__init__()
        self.pal: CozyPalette = FIRESIDE_DARK
        self.setWindowTitle("CozyMedia Studio — Video Converter & MetaClean")
        self.resize(1120, 760)
        self.setMinimumSize(940, 640)
        self.setAcceptDrops(True)

        icon_path = _resolve_asset("mkvmp4.ico") or _resolve_asset("mkvmp4.png")
        if icon_path:
            self.setWindowIcon(QIcon(str(icon_path)))

        self._build_ui()
        self._install_shortcuts()
        self.apply_theme(FIRESIDE_DARK)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        set_win_titlebar_dark(self, self.pal.is_dark)

    def _build_ui(self) -> None:
        root_w = QWidget()
        self.setCentralWidget(root_w)
        outer = QHBoxLayout(root_w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Cozy Left Sidebar ────────────────────────────────────
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(14, 18, 14, 16)
        sl.setSpacing(6)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(38, 38)
        png = _resolve_asset("mkvmp4.png")
        if png:
            logo.setPixmap(QPixmap(str(png)).scaled(38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        brand_row.addWidget(logo)

        bt = QVBoxLayout()
        bt.setSpacing(0)
        b_name = QLabel("CozyMedia")
        b_name.setStyleSheet("font-size: 16px; font-weight: 800; background: transparent;")
        b_sub = QLabel("All-in-One Studio")
        b_sub.setObjectName("Muted")
        b_sub.setStyleSheet("font-size: 11px;")
        bt.addWidget(b_name)
        bt.addWidget(b_sub)
        brand_row.addLayout(bt)
        sl.addLayout(brand_row)
        sl.addSpacing(14)

        sec_lbl = QLabel("WORKSPACE")
        sec_lbl.setObjectName("Faint")
        sec_lbl.setStyleSheet("font-size: 10px; font-weight: 800; letter-spacing: 1px; padding-left: 6px;")
        sl.addWidget(sec_lbl)

        self.nav_conv = QPushButton("🎬   Video Converter")
        self.nav_dl = QPushButton("⬇   Download && Voice")
        self.nav_meta = QPushButton("🛡   MetaClean")
        self.nav_tools = QPushButton("✂   Quick Tools")

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for idx, btn in enumerate((self.nav_conv, self.nav_dl, self.nav_meta, self.nav_tools)):
            btn.setObjectName("NavBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(btn, idx)
            sl.addWidget(btn)
        self.nav_conv.setChecked(True)
        self.nav_group.idClicked.connect(self._switch_page)

        sl.addStretch(1)

        # Cozy Theme Toggle Card
        theme_lbl = QLabel("APPEARANCE")
        theme_lbl.setObjectName("Faint")
        theme_lbl.setStyleSheet("font-size: 10px; font-weight: 800; letter-spacing: 1px; padding-left: 6px;")
        sl.addWidget(theme_lbl)

        self.btn_theme = QPushButton("☀   Cream Latte")
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.setToolTip("Switch between Cozy Fireside Dark and Warm Cream Latte Light themes")
        self.btn_theme.clicked.connect(self.toggle_theme)
        sl.addWidget(self.btn_theme)
        sl.addSpacing(6)

        self.offline_pill = QLabel("●  100% Offline • Local")
        self.offline_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(self.offline_pill)
        outer.addWidget(sidebar)

        # ── Main Content Stack ───────────────────────────────────
        content_wrap = QWidget()
        cl = QVBoxLayout(content_wrap)
        cl.setContentsMargins(20, 16, 20, 16)

        self.pages = QStackedWidget()
        self.conv_tab = ConverterTab(self.pal)
        self.dl_tab = DownloaderVoiceTab(self.pal)
        self.meta_tab = MetaCleanTab(self.pal)
        self.tools_tab = QuickToolsTab(self.pal)
        self.pages.addWidget(self.conv_tab)
        self.pages.addWidget(self.dl_tab)
        self.pages.addWidget(self.meta_tab)
        self.pages.addWidget(self.tools_tab)
        self.dl_tab.send_to_converter.connect(self._send_to_converter)
        self.dl_tab.send_to_metaclean.connect(self._send_to_metaclean)
        cl.addWidget(self.pages)
        outer.addWidget(content_wrap, 1)

    def _switch_page(self, idx: int) -> None:
        self.pages.setCurrentIndex(idx)

    def _send_to_converter(self, path: Path) -> None:
        self.nav_conv.setChecked(True)
        self._switch_page(0)
        self.conv_tab.add_paths([path])

    def _send_to_metaclean(self, path: Path) -> None:
        self.nav_meta.setChecked(True)
        self._switch_page(2)
        self.meta_tab.add_paths([path])

    def apply_theme(self, pal: CozyPalette) -> None:
        self.pal = pal
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(pal))
        set_win_titlebar_dark(self, pal.is_dark)
        self.btn_theme.setText("☀   Cream Latte" if pal.is_dark else "🌙   Fireside Dark")
        self.offline_pill.setStyleSheet(
            f"background-color: {pal.sage_bg}; color: {pal.sage_fg}; border: 1px solid {pal.sage_bd}; "
            "border-radius: 9px; padding: 5px 8px; font-size: 11px; font-weight: 700;"
        )
        self.conv_tab.apply_palette(pal)
        self.dl_tab.apply_palette(pal)
        self.meta_tab.apply_palette(pal)
        self.tools_tab.apply_palette(pal)

    def toggle_theme(self) -> None:
        self.apply_theme(CREAM_LATTE if self.pal.is_dark else FIRESIDE_DARK)

    def _install_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+1"), self, lambda: (self.nav_conv.setChecked(True), self._switch_page(0)))
        QShortcut(QKeySequence("Ctrl+2"), self, lambda: (self.nav_dl.setChecked(True), self._switch_page(1)))
        QShortcut(QKeySequence("Ctrl+3"), self, lambda: (self.nav_meta.setChecked(True), self._switch_page(2)))
        QShortcut(QKeySequence("Ctrl+4"), self, lambda: (self.nav_tools.setChecked(True), self._switch_page(3)))
        QShortcut(QKeySequence("Ctrl+O"), self, self._shortcut_open)
        QShortcut(QKeySequence("Ctrl+T"), self, self.toggle_theme)

    def _shortcut_open(self) -> None:
        idx = self.pages.currentIndex()
        if idx == 0:
            self.conv_tab.pick_files()
        elif idx == 1:
            self.dl_tab._browse_file()
        elif idx == 2:
            self.meta_tab._pick_files()

    def dragEnterEvent(self, e: QDragEnterEvent) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent) -> None:
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if not paths:
            return
        idx = self.pages.currentIndex()
        if idx == 1 and paths[0].is_file():
            self.dl_tab.file_input.setText(str(paths[0]))
            self.dl_tab.btn_play_src.setEnabled(True)
        elif idx == 2:
            self.meta_tab.add_paths(paths)
        else:
            self.conv_tab.add_paths(paths)

    def closeEvent(self, e) -> None:
        self.conv_tab.shutdown()
        self.dl_tab.shutdown()
        self.meta_tab.shutdown()
        self.tools_tab.shutdown()
        super().closeEvent(e)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("CozyMedia Studio")
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
