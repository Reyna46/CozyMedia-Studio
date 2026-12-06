"""Cozy Download & AI Voice Extractor Tab (yt-dlp + FFmpeg + Demucs HTDemucs)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from converter import resolve_ffmpeg_tool
from themes import CozyPalette


def _fmt_bytes(n: float | int | None) -> str:
    if not n or n <= 0:
        return "0 B"
    val = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.2f} PB"


def _fmt_eta(seconds: float | int | None) -> str:
    if seconds is None or seconds < 0:
        return "--:--"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def _win_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _find_demucs_cmd() -> list[str] | None:
    """Resolve Demucs CLI or a Python interpreter with demucs installed (works in frozen EXE too)."""
    exe = shutil.which("demucs")
    if exe:
        return [exe]
    if not getattr(sys, "frozen", False):
        try:
            import importlib.util
            if importlib.util.find_spec("demucs") is not None:
                return [sys.executable, "-m", "demucs"]
        except Exception:
            pass
    for py_name in ("python", "python3"):
        py_exe = shutil.which(py_name)
        if py_exe:
            try:
                chk = subprocess.run(
                    [py_exe, "-c", "import demucs"],
                    capture_output=True,
                    timeout=5,
                    creationflags=_win_flags(),
                )
                if chk.returncode == 0:
                    return [py_exe, "-m", "demucs"]
            except Exception:
                pass
    return None


def _find_ytdlp_cli() -> str | None:
    return shutil.which("yt-dlp")


def _has_ytdlp_python() -> bool:
    try:
        import yt_dlp  # noqa: F401
        return True
    except ImportError:
        return False


def _detect_cuda() -> bool:
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        pass
    py_exe = shutil.which("python")
    if py_exe:
        try:
            r = subprocess.run(
                [py_exe, "-c", "import torch; print(int(torch.cuda.is_available()))"],
                capture_output=True,
                text=True,
                timeout=6,
                creationflags=_win_flags(),
            )
            return r.returncode == 0 and r.stdout.strip() == "1"
        except Exception:
            pass
    return False


def _env_with_ffmpeg() -> dict[str, str]:
    env = os.environ.copy()
    try:
        ff_dir = str(resolve_ffmpeg_tool("ffmpeg").parent)
        env["PATH"] = ff_dir + os.pathsep + env.get("PATH", "")
    except Exception:
        pass
    return env


# ── Background Workers ───────────────────────────────────────────────────────

class _WarmupWorker(QThread):
    diagnostics_ready = Signal(dict)

    def run(self) -> None:
        has_ff = False
        try:
            resolve_ffmpeg_tool("ffmpeg")
            has_ff = True
        except Exception:
            pass

        has_yt = _has_ytdlp_python() or bool(_find_ytdlp_cli())
        has_demucs = _find_demucs_cmd() is not None
        has_cuda = _detect_cuda() if has_demucs else False
        self.diagnostics_ready.emit({
            "ffmpeg": has_ff,
            "yt_dlp": has_yt,
            "demucs": has_demucs,
            "cuda": has_cuda,
        })


class _DownloadWorker(QThread):
    progress = Signal(float, str, str)
    finished_ok = Signal(str, int)
    error = Signal(str)
    cancelled = Signal(str)

    def __init__(self, url: str, output_dir: Path, mode: str, quality: str) -> None:
        super().__init__()
        self.url = url
        self.output_dir = Path(output_dir)
        self.mode = mode
        self.quality = quality
        self.is_cancelled = False
        self._proc: subprocess.Popen | None = None

    def cancel(self) -> None:
        self.is_cancelled = True
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def _ffmpeg_dir(self) -> str | None:
        try:
            return str(resolve_ffmpeg_tool("ffmpeg").parent)
        except Exception:
            return None

    def run(self) -> None:
        if _has_ytdlp_python():
            self._run_python_api()
        else:
            cli = _find_ytdlp_cli()
            if cli:
                self._run_cli(cli)
            else:
                self.error.emit("yt-dlp is not installed.\nInstall it with: python -m pip install -U yt-dlp")

    def _run_python_api(self) -> None:
        import yt_dlp
        from yt_dlp.utils import DownloadCancelled

        def progress_hook(data: dict) -> None:
            if self.is_cancelled:
                raise DownloadCancelled("Download cancelled by user.")
            status = data.get("status")
            if status == "downloading":
                downloaded = data.get("downloaded_bytes", 0)
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                speed = data.get("speed")
                eta = data.get("eta")
                pct = min(99.9, (downloaded / total) * 100.0) if total and total > 0 else 0.0
                pct_str = f"{pct:.1f}%" if total else "--%"
                detail = (
                    f"{_fmt_bytes(downloaded)} / {_fmt_bytes(total) if total else 'Unknown'}  •  "
                    f"Speed: {_fmt_bytes(speed) + '/s' if speed else '--'}  •  ETA: {_fmt_eta(eta)}"
                )
                self.progress.emit(pct, f"Downloading: {pct_str}", detail)
            elif status == "finished":
                total = data.get("total_bytes") or data.get("downloaded_bytes") or 0
                self.progress.emit(99.0, "Finalizing stream…", f"Downloaded {_fmt_bytes(total)} • Merging…")

        def pp_hook(data: dict) -> None:
            if self.is_cancelled:
                raise DownloadCancelled("Download cancelled by user.")
            if data.get("status") == "started":
                pp = data.get("postprocessor", "")
                msg = "Converting audio to MP3 / WAV…" if "ExtractAudio" in pp else "Merging video & audio with FFmpeg…"
                self.progress.emit(99.0, msg, "Finalizing output file…")

        try:
            ydl_opts: dict = {
                "outtmpl": str(self.output_dir / "%(title).130B [%(id)s].%(ext)s"),
                "noplaylist": True,
                "quiet": True,
                "no_warnings": True,
                "overwrites": False,
                "windowsfilenames": True,
                "retries": 10,
                "fragment_retries": 10,
                "concurrent_fragment_downloads": 4,
                "progress_hooks": [progress_hook],
                "postprocessor_hooks": [pp_hook],
            }
            ff_dir = self._ffmpeg_dir()
            if ff_dir:
                ydl_opts["ffmpeg_location"] = ff_dir

            if "Audio" in self.mode:
                ydl_opts["format"] = "bestaudio/best"
                if "MP3" in self.mode:
                    br = "192" if "192" in self.quality else ("128" if "128" in self.quality else "320")
                    ydl_opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": br}]
                elif "WAV" in self.mode:
                    ydl_opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}]
            else:
                if "1080p" in self.quality:
                    ydl_opts["format"] = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
                elif "720p" in self.quality:
                    ydl_opts["format"] = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
                elif "480p" in self.quality:
                    ydl_opts["format"] = "bestvideo[height<=480]+bestaudio/best[height<=480]/best"
                elif "360p" in self.quality:
                    ydl_opts["format"] = "bestvideo[height<=360]+bestaudio/best[height<=360]/best"
                else:
                    ydl_opts["format"] = "bestvideo+bestaudio/best"
                ydl_opts["merge_output_format"] = "mp4"

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(self.url, download=True)
                if not info or "entries" in info:
                    raise RuntimeError("Playlist detected. Please provide a direct single-video URL.")
                out_file = self._locate_file(info, ydl)

            self.finished_ok.emit(str(out_file), out_file.stat().st_size)
        except DownloadCancelled:
            self.cancelled.emit("Download cancelled by user.")
        except Exception as exc:
            self.error.emit(f"Download failed:\n{exc}")

    def _locate_file(self, info: dict, ydl) -> Path:
        for cand in (info.get("_filename"), info.get("filepath")):
            if cand and Path(cand).is_file() and Path(cand).stat().st_size > 0:
                return Path(cand)
        for item in info.get("requested_downloads") or []:
            p = item.get("filepath") or item.get("_filename")
            if p and Path(p).is_file() and Path(p).stat().st_size > 0:
                return Path(p)
        prepared = Path(ydl.prepare_filename(info))
        exts = [".mp3", ".m4a", ".wav", ".opus"] if "MP3" in self.mode else (
            [".wav", ".flac", ".mp3"] if "WAV" in self.mode else [".mp4", ".mkv", ".webm", ".mov"]
        )
        for ext in exts:
            c = prepared.with_suffix(ext)
            if c.is_file() and c.stat().st_size > 0:
                return c
        if prepared.is_file() and prepared.stat().st_size > 0:
            return prepared
        vid = str(info.get("id") or "")
        if vid:
            matches = [p for p in self.output_dir.iterdir() if p.is_file() and f"[{vid}]" in p.name and p.stat().st_size > 0]
            if matches:
                return max(matches, key=lambda p: p.stat().st_mtime)
        raise FileNotFoundError("Download completed, but output file could not be located on disk.")

    def _run_cli(self, cli: str) -> None:
        """Fallback using system yt-dlp.exe CLI with live progress parsing."""
        before_files = {p.resolve() for p in self.output_dir.iterdir() if p.is_file()}
        cmd = [
            cli,
            "--no-playlist",
            "--windows-filenames",
            "--newline",
            "--retries", "10",
            "--fragment-retries", "10",
            "-N", "4",
            "-o", str(self.output_dir / "%(title).130B [%(id)s].%(ext)s"),
            "--print", "after_move:COZY_OUT:%(filepath)s",
        ]
        ff_dir = self._ffmpeg_dir()
        if ff_dir:
            cmd.extend(["--ffmpeg-location", ff_dir])

        if "Audio" in self.mode:
            cmd.extend(["-f", "bestaudio/best", "-x"])
            if "MP3" in self.mode:
                br = "192K" if "192" in self.quality else ("128K" if "128" in self.quality else "320K")
                cmd.extend(["--audio-format", "mp3", "--audio-quality", br])
            else:
                cmd.extend(["--audio-format", "wav"])
        else:
            if "1080p" in self.quality:
                fmt = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
            elif "720p" in self.quality:
                fmt = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
            elif "480p" in self.quality:
                fmt = "bestvideo[height<=480]+bestaudio/best[height<=480]/best"
            elif "360p" in self.quality:
                fmt = "bestvideo[height<=360]+bestaudio/best[height<=360]/best"
            else:
                fmt = "bestvideo+bestaudio/best"
            cmd.extend(["-f", fmt, "--merge-output-format", "mp4"])

        cmd.append(self.url)

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=_env_with_ffmpeg(),
                creationflags=_win_flags(),
            )
            found_path: Path | None = None
            last_err: list[str] = []
            pct_re = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%\s+of\s+(\S+)\s+at\s+(\S+)\s+ETA\s+(\S+)")
            pct_simple = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")

            assert self._proc.stdout is not None
            for raw in self._proc.stdout:
                if self.is_cancelled:
                    self._proc.terminate()
                    break
                line = raw.strip()
                if not line:
                    continue
                if line.startswith("COZY_OUT:"):
                    cand = Path(line.split("COZY_OUT:", 1)[1].strip())
                    if cand.is_file():
                        found_path = cand
                elif "[Merger]" in line or "[ExtractAudio]" in line:
                    self.progress.emit(99.0, "Finalizing with FFmpeg…", line)
                else:
                    m = pct_re.search(line)
                    if m:
                        pct = min(99.5, float(m.group(1)))
                        self.progress.emit(pct, f"Downloading: {pct:.1f}%", f"Size: {m.group(2)}  •  Speed: {m.group(3)}  •  ETA: {m.group(4)}")
                    else:
                        ms = pct_simple.search(line)
                        if ms:
                            pct = min(99.5, float(ms.group(1)))
                            self.progress.emit(pct, f"Downloading: {pct:.1f}%", line)
                        elif "ERROR:" in line:
                            last_err.append(line)

            rc = self._proc.wait()
            self._proc = None
            if self.is_cancelled:
                self.cancelled.emit("Download cancelled by user.")
                return
            if rc != 0:
                self.error.emit("\n".join(last_err) or f"yt-dlp exited with code {rc}")
                return

            if found_path is None:
                after_files = [p for p in self.output_dir.iterdir() if p.is_file() and p.resolve() not in before_files and p.stat().st_size > 0]
                if after_files:
                    found_path = max(after_files, key=lambda p: p.stat().st_mtime)
            if found_path is None or not found_path.is_file():
                self.error.emit("Download completed, but output file could not be located.")
                return
            self.finished_ok.emit(str(found_path), found_path.stat().st_size)
        except Exception as exc:
            if self.is_cancelled:
                self.cancelled.emit("Download cancelled by user.")
            else:
                self.error.emit(f"Download failed:\n{exc}")


class _ExtractionWorker(QThread):
    """Audio extraction (FFmpeg) + AI Vocal/Instrumental separation (Demucs HTDemucs)."""

    progress = Signal(float, str, str)
    finished_ok = Signal(str, int)
    error = Signal(str)
    cancelled = Signal(str)

    def __init__(self, source_path: Path, output_path: Path, mode: str) -> None:
        super().__init__()
        self.source_path = Path(source_path)
        self.output_path = Path(output_path)
        self.mode = mode  # "audio", "vocals", "instrumental"
        self.is_cancelled = False
        self._proc: subprocess.Popen | None = None

    def cancel(self) -> None:
        self.is_cancelled = True
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def _run_cmd(self, cmd: list[str], label: str) -> None:
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=_env_with_ffmpeg(),
            creationflags=_win_flags(),
        )
        buf = ""
        err_tail: list[str] = []
        assert self._proc.stderr is not None
        while True:
            ch = self._proc.stderr.read(1)
            if not ch:
                break
            if ch in ("\r", "\n"):
                line = buf.strip()
                buf = ""
                if line:
                    err_tail.append(line)
                    if len(err_tail) > 10:
                        err_tail.pop(0)
                    m = re.search(r"(\d{1,3})%", line)
                    if m:
                        pct = min(99.0, float(m.group(1)))
                        self.progress.emit(pct, f"{label}: {int(pct)}%", line)
            else:
                buf += ch

        rc = self._proc.wait()
        self._proc = None
        if self.is_cancelled:
            raise RuntimeError("Cancelled by user.")
        if rc != 0:
            raise RuntimeError(f"{label} failed (code {rc}):\n" + "\n".join(err_tail[-4:]))

    def run(self) -> None:
        try:
            ffmpeg = str(resolve_ffmpeg_tool("ffmpeg"))
            if self.mode == "audio":
                self.progress.emit(25.0, "Fast FFmpeg Extraction…", "Extracting audio track to 320 kbps MP3…")
                self._run_cmd(
                    [ffmpeg, "-y", "-i", str(self.source_path), "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-b:a", "320k", str(self.output_path)],
                    "Extracting Audio",
                )
            else:
                demucs_base = _find_demucs_cmd()
                if not demucs_base:
                    raise RuntimeError("Demucs AI is not installed.\nInstall it with: python -m pip install demucs")

                with tempfile.TemporaryDirectory(prefix="cozy_demucs_") as td:
                    root = Path(td)
                    temp_wav = root / "input.wav"
                    sep_dir = root / "separated"

                    self.progress.emit(10.0, "Preparing audio for AI…", "Converting to 44.1 kHz stereo WAV…")
                    self._run_cmd(
                        [ffmpeg, "-y", "-i", str(self.source_path), "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(temp_wav)],
                        "Preparing Audio",
                    )

                    has_cuda = _detect_cuda()
                    device = "cuda" if has_cuda else "cpu"
                    dev_name = "NVIDIA CUDA GPU" if has_cuda else "Multi-core CPU"
                    stem_lbl = "Vocals" if self.mode == "vocals" else "Instrumental"
                    self.progress.emit(20.0, f"AI Separating {stem_lbl} ({dev_name})…", "Running HTDemucs deep neural network…")

                    demucs_cmd = [
                        *demucs_base,
                        "-n", "htdemucs",
                        "--two-stems=vocals",
                        "-d", device,
                        "-o", str(sep_dir),
                        str(temp_wav),
                    ]
                    if not has_cuda:
                        demucs_cmd.extend(["-j", "2"])

                    self._run_cmd(demucs_cmd, f"AI Separating {stem_lbl}")

                    stem_name = "vocals.wav" if self.mode == "vocals" else "no_vocals.wav"
                    stem_wav = sep_dir / "htdemucs" / "input" / stem_name
                    if not stem_wav.exists():
                        raise RuntimeError(f"AI model finished, but {stem_name} was not generated.")

                    self.progress.emit(92.0, f"Encoding {stem_lbl} MP3 (320 kbps)…", "Saving final audio file…")
                    self._run_cmd(
                        [ffmpeg, "-y", "-i", str(stem_wav), "-c:a", "libmp3lame", "-b:a", "320k", str(self.output_path)],
                        "Encoding MP3",
                    )

            if not self.output_path.is_file():
                raise RuntimeError("Output audio file was not created.")
            self.finished_ok.emit(str(self.output_path), self.output_path.stat().st_size)

        except Exception as exc:
            if self.is_cancelled:
                self.cancelled.emit("Audio extraction cancelled by user.")
            else:
                self.error.emit(f"Extraction failed:\n{exc}")


# ── Main Cozy Tab Widget ─────────────────────────────────────────────────────

class DownloaderVoiceTab(QWidget):
    """Cozy Video Downloader (1000+ sites) & AI Voice/Instrumental Extractor tab."""

    send_to_converter = Signal(Path)
    send_to_metaclean = Signal(Path)

    def __init__(self, pal: CozyPalette) -> None:
        super().__init__()
        self.pal = pal
        self.last_saved_file: Path | None = None
        self.worker: QThread | None = None
        self._warmup: _WarmupWorker | None = None

        dl_dir = Path.home() / "Downloads"
        self.default_folder = str(dl_dir if dl_dir.exists() else Path.home())

        self._build_ui()
        self._connect()
        self.apply_palette(pal)
        QTimer.singleShot(80, self._start_warmup)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # Page header
        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(1)
        t = QLabel("Downloader & AI Voice Extractor")
        t.setObjectName("PageTitle")
        s = QLabel("1000+ sites (YouTube, TikTok, IG, FB…)  •  MP3/WAV Extract  •  AI Vocals & Instrumental")
        s.setObjectName("Muted")
        s.setStyleSheet("font-size: 12px;")
        tc.addWidget(t)
        tc.addWidget(s)
        hdr.addLayout(tc)
        hdr.addStretch(1)

        self.diag_pill = QLabel("Checking tools…")
        hdr.addWidget(self.diag_pill)
        root.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 6, 0)
        bl.setSpacing(12)

        # ── Card 1: Video & Audio Downloader ─────────────────────────────────
        c1 = QFrame()
        c1.setObjectName("Card")
        v1 = QVBoxLayout(c1)
        v1.setContentsMargins(16, 13, 16, 13)
        v1.setSpacing(9)

        t1 = QLabel("⬇  1. Video & Audio Downloader (1000+ Sites)")
        t1.setObjectName("SectionTitle")
        v1.addWidget(t1)

        # URL Row
        r_url = QHBoxLayout()
        r_url.setSpacing(8)
        lbl_u = QLabel("Media URL")
        lbl_u.setObjectName("Muted")
        lbl_u.setFixedWidth(68)
        lbl_u.setStyleSheet("font-size: 12px; font-weight: 700;")
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste YouTube, TikTok, Facebook, Instagram, or audio link here…")
        self.btn_paste = QPushButton("Paste")
        self.btn_paste.setObjectName("AccentSoft")
        self.btn_paste.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_url = QPushButton("Clear")
        self.btn_clear_url.setCursor(Qt.CursorShape.PointingHandCursor)
        r_url.addWidget(lbl_u)
        r_url.addWidget(self.url_input, 1)
        r_url.addWidget(self.btn_paste)
        r_url.addWidget(self.btn_clear_url)
        v1.addLayout(r_url)

        # Format & Quality Row
        r_fq = QHBoxLayout()
        r_fq.setSpacing(8)
        lbl_f = QLabel("Format")
        lbl_f.setObjectName("Muted")
        lbl_f.setFixedWidth(68)
        lbl_f.setStyleSheet("font-size: 12px; font-weight: 700;")
        self.fmt_combo = QComboBox()
        self.fmt_combo.addItems(["Video (MP4)", "Audio (MP3)", "Audio (WAV)"])

        lbl_q = QLabel("Quality")
        lbl_q.setObjectName("Muted")
        lbl_q.setStyleSheet("font-size: 12px; font-weight: 700; margin-left: 8px;")
        self.qty_combo = QComboBox()
        self.qty_combo.addItems(["Best Quality", "1080p FHD", "720p HD", "480p SD", "360p"])

        r_fq.addWidget(lbl_f)
        r_fq.addWidget(self.fmt_combo, 1)
        r_fq.addWidget(lbl_q)
        r_fq.addWidget(self.qty_combo, 1)
        v1.addLayout(r_fq)

        # Save-to Folder Row
        r_dir = QHBoxLayout()
        r_dir.setSpacing(8)
        lbl_d = QLabel("Save To")
        lbl_d.setObjectName("Muted")
        lbl_d.setFixedWidth(68)
        lbl_d.setStyleSheet("font-size: 12px; font-weight: 700;")
        self.folder_input = QLineEdit(self.default_folder)
        self.btn_browse_dir = QPushButton("Browse…")
        self.btn_browse_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_dir = QPushButton("Open Folder")
        self.btn_open_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        r_dir.addWidget(lbl_d)
        r_dir.addWidget(self.folder_input, 1)
        r_dir.addWidget(self.btn_browse_dir)
        r_dir.addWidget(self.btn_open_dir)
        v1.addLayout(r_dir)

        # Download Buttons
        r_dl = QHBoxLayout()
        r_dl.setSpacing(8)
        self.btn_download = QPushButton("Start Download")
        self.btn_download.setObjectName("Primary")
        self.btn_download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel_dl = QPushButton("Cancel")
        self.btn_cancel_dl.setObjectName("Danger")
        self.btn_cancel_dl.setFixedWidth(106)
        self.btn_cancel_dl.setEnabled(False)
        self.btn_cancel_dl.setCursor(Qt.CursorShape.PointingHandCursor)
        r_dl.addWidget(self.btn_download, 1)
        r_dl.addWidget(self.btn_cancel_dl)
        v1.addLayout(r_dl)
        bl.addWidget(c1)

        # ── Card 2: Audio & AI Voice Extraction ──────────────────────────────
        c2 = QFrame()
        c2.setObjectName("Card")
        v2 = QVBoxLayout(c2)
        v2.setContentsMargins(16, 13, 16, 13)
        v2.setSpacing(9)

        t2 = QLabel("🎙  2. Audio & AI Vocal / Instrumental Extraction")
        t2.setObjectName("SectionTitle")
        v2.addWidget(t2)

        r_src = QHBoxLayout()
        r_src.setSpacing(8)
        lbl_s = QLabel("Source File")
        lbl_s.setObjectName("Muted")
        lbl_s.setFixedWidth(68)
        lbl_s.setStyleSheet("font-size: 12px; font-weight: 700;")
        self.file_input = QLineEdit()
        self.file_input.setPlaceholderText("Select local video/audio — or auto-filled right after downloading above…")
        self.btn_browse_file = QPushButton("Browse…")
        self.btn_browse_file.setObjectName("AccentSoft")
        self.btn_browse_file.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_src = QPushButton("Play")
        self.btn_play_src.setEnabled(False)
        self.btn_play_src.setCursor(Qt.CursorShape.PointingHandCursor)
        r_src.addWidget(lbl_s)
        r_src.addWidget(self.file_input, 1)
        r_src.addWidget(self.btn_browse_file)
        r_src.addWidget(self.btn_play_src)
        v2.addLayout(r_src)

        # Mode segmented pills (3 modes!)
        seg = QFrame()
        seg.setObjectName("SegmentWrap")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(4, 4, 4, 4)
        sh.setSpacing(4)

        self.btn_mode_audio = QPushButton("⚡ Extract All Audio (320k MP3)")
        self.btn_mode_vocals = QPushButton("🎤 Vocals Only (AI Demucs)")
        self.btn_mode_inst = QPushButton("🎹 Instrumental Only (AI Demucs)")
        self.ext_group = QButtonGroup(self)
        self.ext_group.setExclusive(True)
        for btn in (self.btn_mode_audio, self.btn_mode_vocals, self.btn_mode_inst):
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.ext_group.addButton(btn)
            sh.addWidget(btn, 1)
        self.btn_mode_audio.setChecked(True)
        v2.addWidget(seg)

        r_ex = QHBoxLayout()
        r_ex.setSpacing(8)
        self.btn_extract = QPushButton("Extract Audio / Vocals")
        self.btn_extract.setObjectName("SagePrimary")
        self.btn_extract.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel_ex = QPushButton("Cancel")
        self.btn_cancel_ex.setObjectName("Danger")
        self.btn_cancel_ex.setFixedWidth(106)
        self.btn_cancel_ex.setEnabled(False)
        self.btn_cancel_ex.setCursor(Qt.CursorShape.PointingHandCursor)
        r_ex.addWidget(self.btn_extract, 1)
        r_ex.addWidget(self.btn_cancel_ex)
        v2.addLayout(r_ex)
        bl.addWidget(c2)

        # ── Card 3: Live Progress & Results Dashboard ────────────────────────
        c3 = QFrame()
        c3.setObjectName("Card")
        v3 = QVBoxLayout(c3)
        v3.setContentsMargins(16, 13, 16, 13)
        v3.setSpacing(8)

        self.status_title = QLabel("Ready")
        self.status_title.setStyleSheet("font-size: 14px; font-weight: 800; background: transparent;")
        v3.addWidget(self.status_title)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(8)
        v3.addWidget(self.progress_bar)

        self.details_lbl = QLabel("Idle  •  Paste a link to download or pick a local file to isolate vocals")
        self.details_lbl.setObjectName("Muted")
        self.details_lbl.setStyleSheet("font-size: 11px;")
        v3.addWidget(self.details_lbl)

        res_row = QHBoxLayout()
        res_row.setSpacing(8)
        self.btn_reveal = QPushButton("Reveal in Explorer")
        self.btn_reveal.setEnabled(False)
        self.btn_reveal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_res = QPushButton("Play Result")
        self.btn_play_res.setEnabled(False)
        self.btn_play_res.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_conv = QPushButton("→ Video Converter")
        self.btn_send_conv.setObjectName("SubtleBtn")
        self.btn_send_conv.setEnabled(False)
        self.btn_send_conv.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_meta = QPushButton("→ MetaClean")
        self.btn_send_meta.setObjectName("SubtleBtn")
        self.btn_send_meta.setEnabled(False)
        self.btn_send_meta.setCursor(Qt.CursorShape.PointingHandCursor)

        res_row.addWidget(self.btn_reveal)
        res_row.addWidget(self.btn_play_res)
        res_row.addWidget(self.btn_send_conv)
        res_row.addWidget(self.btn_send_meta)
        res_row.addStretch(1)
        v3.addLayout(res_row)
        bl.addWidget(c3)
        bl.addStretch(1)

        scroll.setWidget(body)
        root.addWidget(scroll, 1)

    def _connect(self) -> None:
        self.btn_paste.clicked.connect(self._paste_url)
        self.btn_clear_url.clicked.connect(self.url_input.clear)
        self.fmt_combo.currentTextChanged.connect(self._on_fmt_changed)
        self.btn_browse_dir.clicked.connect(self._browse_folder)
        self.btn_open_dir.clicked.connect(self._open_folder)
        self.btn_download.clicked.connect(self._start_download)
        self.btn_cancel_dl.clicked.connect(self._cancel_active)

        self.btn_browse_file.clicked.connect(self._browse_file)
        self.btn_play_src.clicked.connect(self._play_src)
        self.btn_extract.clicked.connect(self._start_extract)
        self.btn_cancel_ex.clicked.connect(self._cancel_active)

        self.btn_reveal.clicked.connect(self._reveal_res)
        self.btn_play_res.clicked.connect(self._play_res)
        self.btn_send_conv.clicked.connect(lambda: self.send_to_converter.emit(self.last_saved_file) if self.last_saved_file else None)
        self.btn_send_meta.clicked.connect(lambda: self.send_to_metaclean.emit(self.last_saved_file) if self.last_saved_file else None)

    def apply_palette(self, pal: CozyPalette) -> None:
        self.pal = pal
        self.diag_pill.setStyleSheet(
            f"background-color: {pal.card}; color: {pal.text_muted}; border: 1px solid {pal.border}; "
            "border-radius: 9px; padding: 4px 10px; font-size: 11px; font-weight: 700;"
        )

    def _start_warmup(self) -> None:
        self._warmup = _WarmupWorker(self)
        self._warmup.diagnostics_ready.connect(self._on_diag)
        self._warmup.start()

    def _on_diag(self, info: dict) -> None:
        parts = [
            f"FFmpeg {'✓' if info.get('ffmpeg') else '✗'}",
            f"yt-dlp {'✓' if info.get('yt_dlp') else '✗'}",
            f"Demucs {'CUDA ⚡' if info.get('cuda') else ('CPU ✓' if info.get('demucs') else '✗')}",
        ]
        self.diag_pill.setText("  •  ".join(parts))

    def _on_fmt_changed(self, text: str) -> None:
        self.qty_combo.clear()
        if "Video" in text:
            self.qty_combo.addItems(["Best Quality", "1080p FHD", "720p HD", "480p SD", "360p"])
        elif "MP3" in text:
            self.qty_combo.addItems(["320 kbps (High Quality)", "192 kbps (Standard)", "128 kbps (Light)"])
        else:
            self.qty_combo.addItems(["Lossless WAV (Studio Quality)"])

    def _paste_url(self) -> None:
        txt = QApplication.clipboard().text().strip()
        if txt:
            self.url_input.setText(txt)

    def _browse_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Download Folder", self.folder_input.text())
        if d:
            self.folder_input.setText(d)

    def _open_folder(self) -> None:
        folder = Path(self.folder_input.text()).expanduser()
        if folder.exists():
            os.startfile(str(folder)) if os.name == "nt" else subprocess.Popen(["xdg-open", str(folder)])

    def _browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Media File",
            "",
            "Media Files (*.mp4 *.mov *.mkv *.avi *.webm *.mp3 *.wav *.flac *.m4a *.aac *.ogg);;All Files (*.*)",
        )
        if path:
            self.file_input.setText(path)
            self.btn_play_src.setEnabled(True)

    def _play_src(self) -> None:
        p = Path(self.file_input.text().strip())
        if p.is_file() and os.name == "nt":
            os.startfile(str(p))

    def _reveal_res(self) -> None:
        if self.last_saved_file and self.last_saved_file.is_file() and os.name == "nt":
            subprocess.Popen(["explorer", f"/select,{self.last_saved_file}"], creationflags=_win_flags())

    def _play_res(self) -> None:
        if self.last_saved_file and self.last_saved_file.is_file() and os.name == "nt":
            os.startfile(str(self.last_saved_file))

    def _set_busy(self, busy: bool, kind: str = "download") -> None:
        self.btn_download.setEnabled(not busy)
        self.btn_extract.setEnabled(not busy)
        self.btn_cancel_dl.setEnabled(busy and kind == "download")
        self.btn_cancel_ex.setEnabled(busy and kind == "extract")
        has_file = bool(self.last_saved_file and self.last_saved_file.is_file())
        self.btn_reveal.setEnabled((not busy) and has_file)
        self.btn_play_res.setEnabled((not busy) and has_file)
        self.btn_send_conv.setEnabled((not busy) and has_file)
        self.btn_send_meta.setEnabled((not busy) and has_file)

    def _cancel_active(self) -> None:
        if self.worker and self.worker.isRunning():
            self.status_title.setText("Cancelling operation…")
            self.details_lbl.setText("Stopping background task cleanly…")
            self.worker.cancel()

    def _start_download(self) -> None:
        url = self.url_input.text().strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            QMessageBox.warning(self, "Invalid URL", "Please enter a valid http:// or https:// media link.")
            return
        out_dir = Path(self.folder_input.text()).expanduser()
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            QMessageBox.critical(self, "Folder Error", f"Cannot access download folder:\n{e}")
            return

        self._set_busy(True, "download")
        self.progress_bar.setValue(0)
        self.status_title.setText("Initializing download…")
        self.details_lbl.setText("Connecting to server…")

        w = _DownloadWorker(url, out_dir, self.fmt_combo.currentText(), self.qty_combo.currentText())
        w.progress.connect(self._on_progress)
        w.finished_ok.connect(self._on_dl_done)
        w.error.connect(self._on_error)
        w.cancelled.connect(self._on_cancelled)
        self.worker = w
        w.start()

    def _on_dl_done(self, filepath: str, size_bytes: int) -> None:
        p = Path(filepath)
        self.last_saved_file = p
        self.progress_bar.setValue(100)
        self.file_input.setText(str(p))
        self.btn_play_src.setEnabled(True)
        self._set_busy(False)
        self.status_title.setText("✓ Download Completed!")
        self.details_lbl.setText(f"Saved: {p.name}  •  {_fmt_bytes(size_bytes)}  •  Ready to extract vocals or convert")

    def _start_extract(self) -> None:
        src = Path(self.file_input.text().strip())
        if not src.is_file():
            QMessageBox.warning(self, "Source Required", "Please select a local video or audio file first.")
            return

        if self.btn_mode_vocals.isChecked():
            mode, suffix = "vocals", "_vocals.mp3"
        elif self.btn_mode_inst.isChecked():
            mode, suffix = "instrumental", "_instrumental.mp3"
        else:
            mode, suffix = "audio", "_audio.mp3"

        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save Extracted Audio", str(src.parent / f"{src.stem}{suffix}"), "MP3 Audio (*.mp3);;All Files (*.*)"
        )
        if not out_path:
            return

        self._set_busy(True, "extract")
        self.progress_bar.setValue(0)
        self.status_title.setText("Starting extraction…")
        self.details_lbl.setText("Preparing audio pipeline…")

        w = _ExtractionWorker(src, Path(out_path), mode)
        w.progress.connect(self._on_progress)
        w.finished_ok.connect(self._on_ex_done)
        w.error.connect(self._on_error)
        w.cancelled.connect(self._on_cancelled)
        self.worker = w
        w.start()

    def _on_ex_done(self, filepath: str, size_bytes: int) -> None:
        p = Path(filepath)
        self.last_saved_file = p
        self.progress_bar.setValue(100)
        self._set_busy(False)
        self.status_title.setText("✓ Extraction Completed!")
        self.details_lbl.setText(f"Saved: {p.name}  •  {_fmt_bytes(size_bytes)}")

    def _on_progress(self, pct: float, title: str, detail: str) -> None:
        if pct >= 0:
            self.progress_bar.setValue(int(pct))
        self.status_title.setText(title)
        self.details_lbl.setText(detail)

    def _on_error(self, msg: str) -> None:
        self.progress_bar.setValue(0)
        self._set_busy(False)
        self.status_title.setText("Operation Failed")
        self.details_lbl.setText(msg.splitlines()[0][:110])
        QMessageBox.critical(self, "Error", msg)

    def _on_cancelled(self, msg: str) -> None:
        self.progress_bar.setValue(0)
        self._set_busy(False)
        self.status_title.setText("Cancelled")
        self.details_lbl.setText(msg)

    def shutdown(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(1500)
