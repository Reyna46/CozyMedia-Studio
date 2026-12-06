"""Multi-format video & audio converter using bundled FFmpeg/FFprobe."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable


SUPPORTED_INPUT_EXTS = frozenset({
    ".mkv", ".mp4", ".mov", ".avi", ".webm", ".wmv", ".flv",
    ".m4v", ".ts", ".mts", ".m2ts", ".mpg", ".mpeg", ".3gp", ".ogv",
})


class TargetFormat(str, Enum):
    AUTO = "auto"       # MKV -> MP4, MP4 -> MKV, other -> MP4
    MP4 = "mp4"
    MKV = "mkv"
    MOV = "mov"
    WEBM = "webm"
    AVI = "avi"
    GIF = "gif"
    MP3 = "mp3"
    WAV = "wav"

    @property
    def extension(self) -> str:
        return f".{self.value}"

    @property
    def label(self) -> str:
        return {
            TargetFormat.AUTO: "Auto (MKV ↔ MP4)",
            TargetFormat.MP4: "MP4",
            TargetFormat.MKV: "MKV",
            TargetFormat.MOV: "MOV",
            TargetFormat.WEBM: "WEBM",
            TargetFormat.AVI: "AVI",
            TargetFormat.GIF: "GIF (Animated)",
            TargetFormat.MP3: "MP3 (Audio)",
            TargetFormat.WAV: "WAV (Audio)",
        }[self]

    @property
    def short_label(self) -> str:
        return "AUTO" if self == TargetFormat.AUTO else self.value.upper()

    @property
    def is_audio_only(self) -> bool:
        return self in (TargetFormat.MP3, TargetFormat.WAV)


CONCRETE_TARGET_FORMATS: tuple[TargetFormat, ...] = (
    TargetFormat.MP4,
    TargetFormat.MKV,
    TargetFormat.MOV,
    TargetFormat.WEBM,
    TargetFormat.AVI,
    TargetFormat.GIF,
    TargetFormat.MP3,
    TargetFormat.WAV,
)


class ConvertMode(str, Enum):
    LOSSLESS = "lossless"       # Fast stream copy when container-compatible
    REENCODE = "reencode"       # Custom / Universal re-encode


class VideoCodec(str, Enum):
    AUTO = "auto"
    H264 = "h264"
    HEVC = "hevc"
    VP9 = "vp9"


class QualityPreset(str, Enum):
    HIGH = "high"               # CRF 18
    BALANCED = "balanced"       # CRF 21
    COMPACT = "compact"         # CRF 24
    SMALL = "small"             # CRF 28

    @property
    def crf(self) -> str:
        return {
            QualityPreset.HIGH: "18",
            QualityPreset.BALANCED: "21",
            QualityPreset.COMPACT: "24",
            QualityPreset.SMALL: "28",
        }[self]

    @property
    def vp9_crf(self) -> str:
        return {
            QualityPreset.HIGH: "24",
            QualityPreset.BALANCED: "30",
            QualityPreset.COMPACT: "34",
            QualityPreset.SMALL: "38",
        }[self]


class ResolutionPreset(str, Enum):
    ORIGINAL = "original"
    UHD_4K = "2160"
    FHD_1080 = "1080"
    HD_720 = "720"
    SD_480 = "480"

    @property
    def height(self) -> int | None:
        if self == ResolutionPreset.ORIGINAL:
            return None
        return int(self.value)


class FpsPreset(str, Enum):
    ORIGINAL = "original"
    FPS_60 = "60"
    FPS_30 = "30"
    FPS_24 = "24"

    @property
    def value_int(self) -> int | None:
        if self == FpsPreset.ORIGINAL:
            return None
        return int(self.value)


class AudioMode(str, Enum):
    AUTO = "auto"
    AAC_192 = "aac"
    MP3_192 = "mp3"
    MUTE = "mute"


@dataclass
class ConvertOptions:
    target_format: TargetFormat = TargetFormat.AUTO
    mode: ConvertMode = ConvertMode.LOSSLESS
    video_codec: VideoCodec = VideoCodec.AUTO
    quality: QualityPreset = QualityPreset.HIGH
    resolution: ResolutionPreset = ResolutionPreset.ORIGINAL
    fps: FpsPreset = FpsPreset.ORIGINAL
    audio_mode: AudioMode = AudioMode.AUTO
    keep_subtitles: bool = True
    strip_metadata: bool = False
    overwrite: bool = False


@dataclass
class MediaInfo:
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float | None = None
    vcodec: str | None = None
    acodec: str | None = None
    video_stream_index: int | None = None
    audio_streams: int = 0
    subtitle_streams: int = 0
    mp4_text_subtitle_indices: list[int] = field(default_factory=list)
    file_size: int = 0

    @property
    def resolution_label(self) -> str:
        if self.width <= 0 or self.height <= 0:
            return ""
        h = min(self.width, self.height) if self.width < self.height else self.height
        if h >= 2100:
            return "4K"
        if h >= 1400:
            return "1440p"
        if h >= 1000:
            return "1080p"
        if h >= 700:
            return "720p"
        if h >= 460:
            return "480p"
        return f"{self.width}×{self.height}"

    @property
    def duration_label(self) -> str:
        if self.duration <= 0:
            return ""
        total = int(round(self.duration))
        hrs, rem = divmod(total, 3600)
        mins, secs = divmod(rem, 60)
        if hrs > 0:
            return f"{hrs}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"


@dataclass
class ConvertResult:
    input_path: Path
    output_path: Path | None
    direction: str              # e.g. "MKV → MP4", "MOV → WEBM"
    success: bool
    cancelled: bool = False
    used_reencode: bool = False
    note: str = ""
    elapsed_seconds: float = 0.0
    error: str | None = None


MP4_SAFE_VIDEO_CODECS = frozenset({"h264", "hevc", "mpeg4", "av1", "vp9", "mpeg2video"})
MP4_SAFE_AUDIO_CODECS = frozenset({"aac", "mp3", "ac3", "eac3", "alac", "opus"})
MOV_SAFE_VIDEO_CODECS = frozenset({"h264", "hevc", "prores", "mpeg4", "mjpeg"})
MOV_SAFE_AUDIO_CODECS = frozenset({"aac", "mp3", "ac3", "alac", "pcm_s16le", "pcm_s24le", "pcm_s16be"})
WEBM_SAFE_VIDEO_CODECS = frozenset({"vp8", "vp9", "av1"})
WEBM_SAFE_AUDIO_CODECS = frozenset({"opus", "vorbis"})
AVI_SAFE_VIDEO_CODECS = frozenset({"mpeg4", "msmpeg4v3", "mjpeg", "h264"})
AVI_SAFE_AUDIO_CODECS = frozenset({"mp3", "ac3", "pcm_s16le"})
MP4_TEXT_SUB_CODECS = frozenset({"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"})


def resolve_ffmpeg_tool(name: str) -> Path:
    """Find bundled ffmpeg.exe or ffprobe.exe with offline priority."""
    exe_name = f"{name}.exe" if os.name == "nt" else name
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        roots.extend([exe_dir, exe_dir / "_internal"])
    here = Path(__file__).resolve().parent
    roots.extend([here, here.parent])

    for root in roots:
        for rel in (f"vendor/ffmpeg/{exe_name}", f"ffmpeg/{exe_name}", exe_name):
            cand = root / rel
            if cand.is_file():
                return cand.resolve()

    which = shutil.which(name)
    if which:
        return Path(which).resolve()
    raise FileNotFoundError(f"Could not find {exe_name} in bundled vendor/ffmpeg or PATH.")


def _win_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _parse_fps(rate_str: str | None) -> float | None:
    if not rate_str or rate_str in ("0/0", "N/A"):
        return None
    if "/" in rate_str:
        parts = rate_str.split("/", 1)
        try:
            num, den = float(parts[0]), float(parts[1])
            if den > 0 and num > 0:
                val = num / den
                return val if val <= 240.0 else None
        except ValueError:
            return None
    try:
        val = float(rate_str)
        return val if 0 < val <= 240.0 else None
    except ValueError:
        return None


def inspect_media(file_path: Path) -> MediaInfo:
    """Inspect video/audio/subtitle metadata via ffprobe."""
    ffprobe = resolve_ffmpeg_tool("ffprobe")
    cmd = [
        str(ffprobe),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_win_flags(),
        timeout=30,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"FFprobe failed on {file_path.name}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout)
    fmt = data.get("format") or {}
    duration = float(fmt.get("duration") or 0.0)
    size = file_path.stat().st_size if file_path.is_file() else int(fmt.get("size") or 0)

    info = MediaInfo(duration=duration, file_size=size)
    for s in data.get("streams") or []:
        ctype = s.get("codec_type")
        cname = (s.get("codec_name") or "").lower()
        disp = s.get("disposition") or {}
        idx = s.get("index")
        if ctype == "video" and not disp.get("attached_pic") and info.vcodec is None:
            info.vcodec = cname or None
            info.width = int(s.get("width") or 0)
            info.height = int(s.get("height") or 0)
            info.fps = _parse_fps(s.get("avg_frame_rate")) or _parse_fps(s.get("r_frame_rate"))
            if isinstance(idx, int):
                info.video_stream_index = idx
        elif ctype == "audio":
            info.audio_streams += 1
            if info.acodec is None:
                info.acodec = cname or None
        elif ctype == "subtitle":
            info.subtitle_streams += 1
            if cname in MP4_TEXT_SUB_CODECS and isinstance(idx, int):
                info.mp4_text_subtitle_indices.append(idx)
    return info


def probe_media(file_path: Path) -> tuple[float, str | None, str | None]:
    """Return (duration_seconds, video_codec, audio_codec) via ffprobe."""
    info = inspect_media(file_path)
    return info.duration, info.vcodec, info.acodec


def is_supported_video(input_path: Path) -> bool:
    return input_path.suffix.lower() in SUPPORTED_INPUT_EXTS


def resolve_target_format(input_path: Path, requested: TargetFormat = TargetFormat.AUTO) -> TargetFormat | None:
    if not is_supported_video(input_path):
        return None
    if requested != TargetFormat.AUTO:
        return requested
    ext = input_path.suffix.lower()
    if ext == ".mkv":
        return TargetFormat.MP4
    if ext == ".mp4":
        return TargetFormat.MKV
    return TargetFormat.MP4


def get_target_extension(input_path: Path, requested: TargetFormat = TargetFormat.AUTO) -> str | None:
    fmt = resolve_target_format(input_path, requested)
    return fmt.extension if fmt is not None else None


def resolve_output_path(
    input_path: Path,
    output_dir: Path | None = None,
    *,
    target_format: TargetFormat = TargetFormat.AUTO,
    overwrite: bool = False,
) -> Path:
    fmt = resolve_target_format(input_path, target_format)
    if fmt is None:
        raise ValueError(f"Unsupported file type '{input_path.suffix}'.")
    target_ext = fmt.extension
    folder = output_dir if output_dir is not None else input_path.parent
    folder.mkdir(parents=True, exist_ok=True)

    same_ext_same_dir = (
        input_path.suffix.lower() == target_ext and folder.resolve() == input_path.parent.resolve()
    )
    base_stem = f"{input_path.stem}_converted" if same_ext_same_dir else input_path.stem
    candidate = folder / f"{base_stem}{target_ext}"
    if overwrite and candidate.resolve() != input_path.resolve():
        return candidate
    counter = 2
    while candidate.exists():
        candidate = folder / f"{base_stem}_{counter}{target_ext}"
        counter += 1
    return candidate


_SPEED_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)x\s*$")


def _safe_codecs_for(fmt: TargetFormat) -> tuple[frozenset[str] | None, frozenset[str] | None]:
    if fmt == TargetFormat.MP4:
        return MP4_SAFE_VIDEO_CODECS, MP4_SAFE_AUDIO_CODECS
    if fmt == TargetFormat.MOV:
        return MOV_SAFE_VIDEO_CODECS, MOV_SAFE_AUDIO_CODECS
    if fmt == TargetFormat.WEBM:
        return WEBM_SAFE_VIDEO_CODECS, WEBM_SAFE_AUDIO_CODECS
    if fmt == TargetFormat.AVI:
        return AVI_SAFE_VIDEO_CODECS, AVI_SAFE_AUDIO_CODECS
    # MKV accepts practically everything
    return None, None


def _append_video_encode_args(
    args: list[str],
    fmt: TargetFormat,
    codec: VideoCodec,
    quality: QualityPreset,
    notes: list[str],
) -> None:
    chosen = codec
    if fmt == TargetFormat.WEBM:
        chosen = VideoCodec.VP9
    elif fmt == TargetFormat.AVI and chosen in (VideoCodec.AUTO, VideoCodec.VP9):
        chosen = VideoCodec.H264
    elif chosen == VideoCodec.AUTO:
        chosen = VideoCodec.H264
    elif chosen == VideoCodec.VP9 and fmt not in (TargetFormat.WEBM, TargetFormat.MKV, TargetFormat.MP4):
        chosen = VideoCodec.H264

    if chosen == VideoCodec.VP9:
        args.extend([
            "-c:v", "libvpx-vp9",
            "-crf", quality.vp9_crf,
            "-b:v", "0",
            "-deadline", "realtime",
            "-cpu-used", "4",
            "-pix_fmt", "yuv420p",
        ])
        notes.append(f"VP9 CRF {quality.vp9_crf}")
    elif chosen == VideoCodec.HEVC:
        args.extend(["-c:v", "libx265", "-crf", str(int(quality.crf) + 3), "-preset", "fast", "-pix_fmt", "yuv420p"])
        if fmt in (TargetFormat.MP4, TargetFormat.MOV):
            args.extend(["-tag:v", "hvc1"])
        notes.append(f"HEVC CRF {int(quality.crf) + 3}")
    else:
        args.extend(["-c:v", "libx264", "-crf", quality.crf, "-preset", "fast", "-pix_fmt", "yuv420p"])
        notes.append(f"H.264 CRF {quality.crf}")


def convert_file(
    input_path: Path,
    *,
    output_dir: Path | None = None,
    target_format: TargetFormat = TargetFormat.AUTO,
    mode: ConvertMode = ConvertMode.LOSSLESS,
    video_codec: VideoCodec = VideoCodec.AUTO,
    quality: QualityPreset = QualityPreset.HIGH,
    resolution: ResolutionPreset = ResolutionPreset.ORIGINAL,
    fps: FpsPreset = FpsPreset.ORIGINAL,
    audio_mode: AudioMode = AudioMode.AUTO,
    keep_subtitles: bool = True,
    strip_metadata: bool = False,
    overwrite: bool = False,
    options: ConvertOptions | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
    detail_callback: Callable[[int, str], None] | None = None,
) -> ConvertResult:
    """Convert video/audio between supported formats with progress, speed, and cancellation."""
    if options is not None:
        target_format = options.target_format
        mode = options.mode
        video_codec = options.video_codec
        quality = options.quality
        resolution = options.resolution
        fps = options.fps
        audio_mode = options.audio_mode
        keep_subtitles = options.keep_subtitles
        strip_metadata = options.strip_metadata
        overwrite = options.overwrite

    path = Path(input_path)
    start = time.monotonic()
    resolved_fmt = resolve_target_format(path, target_format)
    if resolved_fmt is None:
        return ConvertResult(
            input_path=path,
            output_path=None,
            direction="Unsupported",
            success=False,
            error=f"Unsupported extension '{path.suffix}'.",
        )

    src_label = path.suffix.lstrip(".").upper()
    direction = f"{src_label} → {resolved_fmt.short_label}"

    if cancel_event is not None and cancel_event.is_set():
        return ConvertResult(path, None, direction, False, cancelled=True, error="Cancelled.")

    try:
        info = inspect_media(path)
    except Exception as exc:
        return ConvertResult(path, None, direction, False, error=str(exc), elapsed_seconds=time.monotonic() - start)

    duration = info.duration
    vcodec = info.vcodec
    acodec = info.acodec

    out_path = resolve_output_path(path, output_dir, target_format=resolved_fmt, overwrite=overwrite)
    ffmpeg = resolve_ffmpeg_tool("ffmpeg")

    video_map = f"0:{info.video_stream_index}" if info.video_stream_index is not None else "0:v:0"
    args: list[str] = [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-i", str(path)]

    used_reencode = False
    notes: list[str] = []

    # ── Case 1: Audio extraction (MP3 / WAV) ─────────────────────────────────
    if resolved_fmt.is_audio_only:
        if info.audio_streams == 0:
            return ConvertResult(
                input_path=path,
                output_path=None,
                direction=direction,
                success=False,
                error="Source video has no audio track to extract.",
                elapsed_seconds=time.monotonic() - start,
            )
        args.extend(["-vn", "-map", "0:a:0"])
        used_reencode = True
        if resolved_fmt == TargetFormat.MP3:
            args.extend(["-c:a", "libmp3lame", "-b:a", "192k"])
            notes.append("MP3 192k Audio")
        else:
            args.extend(["-c:a", "pcm_s16le"])
            notes.append("WAV PCM Audio")

    # ── Case 2: Animated GIF ─────────────────────────────────────────────────
    elif resolved_fmt == TargetFormat.GIF:
        gif_fps = fps.value_int or 12
        gif_h = resolution.height or 480
        vf = (
            f"fps={gif_fps},scale=-1:min(ih\\,{gif_h}):flags=lanczos,"
            "split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer"
        )
        args.extend(["-map", video_map, "-an", "-vf", vf])
        used_reencode = True
        notes.append(f"GIF {gif_h}p {gif_fps}fps")

    # ── Case 3: Video container conversion (MP4 / MKV / MOV / WEBM / AVI) ────
    else:
        args.extend(["-map", video_map])
        if audio_mode != AudioMode.MUTE:
            args.extend(["-map", "0:a?"])

        vf_filters: list[str] = []
        if resolution.height is not None:
            vf_filters.append(f"scale=-2:{resolution.height}")
        if fps.value_int is not None:
            vf_filters.append(f"fps={fps.value_int}")

        must_reencode_video = (
            mode == ConvertMode.REENCODE
            or bool(vf_filters)
            or video_codec != VideoCodec.AUTO
        )

        safe_v, safe_a = _safe_codecs_for(resolved_fmt)

        # Video stream decision
        if must_reencode_video:
            if vf_filters:
                args.extend(["-vf", ",".join(vf_filters)])
            _append_video_encode_args(args, resolved_fmt, video_codec, quality, notes)
            used_reencode = True
            if resolution.height is not None:
                notes.append(f"{resolution.height}p")
            if fps.value_int is not None:
                notes.append(f"{fps.value_int}fps")
        elif safe_v is None or (vcodec and vcodec in safe_v):
            args.extend(["-c:v", "copy"])
            if vcodec == "hevc" and resolved_fmt in (TargetFormat.MP4, TargetFormat.MOV):
                args.extend(["-tag:v", "hvc1"])
        else:
            _append_video_encode_args(args, resolved_fmt, VideoCodec.AUTO, quality, notes)
            used_reencode = True

        # Audio stream decision
        if audio_mode == AudioMode.MUTE:
            args.append("-an")
            notes.append("Muted")
        elif acodec:
            if audio_mode == AudioMode.AAC_192 and resolved_fmt != TargetFormat.WEBM:
                args.extend(["-c:a", "aac", "-b:a", "192k"])
                used_reencode = True
                notes.append("AAC")
            elif audio_mode == AudioMode.MP3_192 and resolved_fmt != TargetFormat.WEBM:
                args.extend(["-c:a", "libmp3lame", "-b:a", "192k"])
                used_reencode = True
                notes.append("MP3")
            elif mode == ConvertMode.REENCODE:
                if resolved_fmt == TargetFormat.WEBM:
                    args.extend(["-c:a", "libopus", "-b:a", "128k"])
                    notes.append("Opus")
                elif resolved_fmt == TargetFormat.AVI:
                    args.extend(["-c:a", "libmp3lame", "-b:a", "192k"])
                    notes.append("MP3")
                else:
                    args.extend(["-c:a", "aac", "-b:a", "192k"])
                    notes.append("AAC")
                used_reencode = True
            elif safe_a is None or acodec in safe_a:
                args.extend(["-c:a", "copy"])
            else:
                if resolved_fmt == TargetFormat.WEBM:
                    args.extend(["-c:a", "libopus", "-b:a", "128k"])
                    notes.append(f"Audio {acodec}→Opus")
                elif resolved_fmt == TargetFormat.AVI:
                    args.extend(["-c:a", "libmp3lame", "-b:a", "192k"])
                    notes.append(f"Audio {acodec}→MP3")
                else:
                    args.extend(["-c:a", "aac", "-b:a", "192k"])
                    notes.append(f"Audio {acodec}→AAC")
                used_reencode = True

        if not notes:
            notes.append("Lossless stream copy")

        # Subtitle handling
        if keep_subtitles and info.subtitle_streams > 0:
            if resolved_fmt == TargetFormat.MKV:
                args.extend(["-map", "0:s?", "-c:s", "copy"])
                notes.append(f"{info.subtitle_streams} sub(s)")
            elif resolved_fmt in (TargetFormat.MP4, TargetFormat.MOV) and info.mp4_text_subtitle_indices:
                for s_idx in info.mp4_text_subtitle_indices:
                    args.extend(["-map", f"0:{s_idx}"])
                args.extend(["-c:s", "mov_text"])
                notes.append(f"{len(info.mp4_text_subtitle_indices)} sub(s)")

        if resolved_fmt in (TargetFormat.MP4, TargetFormat.MOV):
            args.extend(["-movflags", "+faststart"])

    if strip_metadata:
        args.extend(["-map_metadata", "-1", "-map_chapters", "-1"])
        notes.append("Meta cleaned")

    args.extend(["-progress", "pipe:1", "-nostats", str(out_path)])

    duration_us = int(duration * 1_000_000)
    if progress_callback:
        progress_callback(2)
    if detail_callback:
        detail_callback(2, "")

    proc = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        creationflags=_win_flags(),
    )

    stderr_buf: list[str] = []

    def _read_out() -> None:
        assert proc.stdout is not None
        last_pct = 2
        last_speed = ""
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").strip()
            if line.startswith("speed="):
                raw_spd = line.split("=", 1)[1].strip()
                m = _SPEED_RE.match(raw_spd)
                if m:
                    last_speed = f"{float(m.group(1)):.1f}x"
            elif duration_us > 0 and line.startswith("out_time_us="):
                try:
                    cur = int(line.split("=", 1)[1])
                    pct = max(2, min(98, int((cur / duration_us) * 96) + 2))
                    if pct != last_pct:
                        last_pct = pct
                        if progress_callback:
                            progress_callback(pct)
                        if detail_callback:
                            detail_callback(pct, last_speed)
                except ValueError:
                    pass
        proc.stdout.close()

    def _read_err() -> None:
        assert proc.stderr is not None
        stderr_buf.append(proc.stderr.read().decode("utf-8", errors="replace"))
        proc.stderr.close()

    t1 = threading.Thread(target=_read_out, daemon=True)
    t2 = threading.Thread(target=_read_err, daemon=True)
    t1.start()
    t2.start()

    cancelled = False
    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
            break
        time.sleep(0.05)

    t1.join(timeout=3)
    t2.join(timeout=3)

    if cancelled:
        out_path.unlink(missing_ok=True)
        return ConvertResult(
            input_path=path,
            output_path=None,
            direction=direction,
            success=False,
            cancelled=True,
            error="Cancelled by user.",
            elapsed_seconds=time.monotonic() - start,
        )

    if proc.returncode != 0 or not out_path.is_file() or out_path.stat().st_size == 0:
        out_path.unlink(missing_ok=True)
        err_msg = "".join(stderr_buf).strip() or f"FFmpeg exited with code {proc.returncode}"
        return ConvertResult(
            input_path=path,
            output_path=None,
            direction=direction,
            success=False,
            error=err_msg,
            elapsed_seconds=time.monotonic() - start,
        )

    if progress_callback:
        progress_callback(100)
    if detail_callback:
        detail_callback(100, "")

    return ConvertResult(
        input_path=path,
        output_path=out_path,
        direction=direction,
        success=True,
        used_reencode=used_reencode,
        note=" • ".join(notes),
        elapsed_seconds=time.monotonic() - start,
    )


def parse_timestamp(text: str) -> float | None:
    """Parse 'SS', 'MM:SS', or 'HH:MM:SS(.ms)' into seconds."""
    cleaned = text.strip()
    if not cleaned:
        return None
    parts = cleaned.split(":")
    try:
        if len(parts) == 1:
            val = float(parts[0])
        elif len(parts) == 2:
            val = int(parts[0]) * 60 + float(parts[1])
        elif len(parts) == 3:
            val = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        else:
            return None
    except ValueError:
        return None
    return val if val >= 0 else None


def _unique_path(folder: Path, stem: str, ext: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    cand = folder / f"{stem}{ext}"
    idx = 2
    while cand.exists():
        cand = folder / f"{stem}_{idx}{ext}"
        idx += 1
    return cand


def _run_ffmpeg_with_progress(
    args: list[str],
    out_path: Path,
    duration_sec: float,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> tuple[bool, bool, str]:
    """Run ffmpeg args and return (success, cancelled, error_text)."""
    duration_us = int(max(0.1, duration_sec) * 1_000_000)
    if progress_callback:
        progress_callback(4)

    proc = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        creationflags=_win_flags(),
    )
    stderr_buf: list[str] = []

    def _read_out() -> None:
        assert proc.stdout is not None
        last_pct = 4
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").strip()
            if progress_callback and duration_us > 0 and line.startswith("out_time_us="):
                try:
                    cur = int(line.split("=", 1)[1])
                    pct = max(4, min(98, int((cur / duration_us) * 94) + 4))
                    if pct != last_pct:
                        last_pct = pct
                        progress_callback(pct)
                except ValueError:
                    pass
        proc.stdout.close()

    def _read_err() -> None:
        assert proc.stderr is not None
        stderr_buf.append(proc.stderr.read().decode("utf-8", errors="replace"))
        proc.stderr.close()

    t1 = threading.Thread(target=_read_out, daemon=True)
    t2 = threading.Thread(target=_read_err, daemon=True)
    t1.start()
    t2.start()

    cancelled = False
    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
            break
        time.sleep(0.05)

    t1.join(timeout=3)
    t2.join(timeout=3)

    if cancelled:
        out_path.unlink(missing_ok=True)
        return False, True, "Cancelled by user."

    if proc.returncode != 0 or not out_path.is_file() or out_path.stat().st_size == 0:
        out_path.unlink(missing_ok=True)
        err = "".join(stderr_buf).strip() or f"FFmpeg exited with code {proc.returncode}"
        return False, False, err

    if progress_callback:
        progress_callback(100)
    return True, False, ""


def trim_video(
    input_path: Path,
    *,
    start_sec: float | None = None,
    end_sec: float | None = None,
    speed: float = 1.0,
    rotate_deg: int = 0,
    strip_metadata: bool = False,
    output_dir: Path | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> ConvertResult:
    """Trim, change speed (0.5x-2.0x), and/or rotate (0/90/180/270) a video."""
    path = Path(input_path)
    t0 = time.monotonic()
    try:
        info = inspect_media(path)
    except Exception as exc:
        return ConvertResult(path, None, "Trim & Edit", False, error=str(exc), elapsed_seconds=time.monotonic() - t0)

    s = max(0.0, start_sec or 0.0)
    e = end_sec if (end_sec is not None and end_sec > s) else info.duration
    clip_dur = max(0.1, (e - s) / max(0.25, speed))

    folder = output_dir if output_dir is not None else path.parent
    needs_filter = abs(speed - 1.0) > 1e-3 or rotate_deg in (90, 180, 270)
    ext = ".mp4" if needs_filter else path.suffix.lower()
    out_path = _unique_path(folder, f"{path.stem}_edited", ext)

    ffmpeg = resolve_ffmpeg_tool("ffmpeg")
    args = [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error"]
    if s > 0:
        args.extend(["-ss", f"{s:.3f}"])
    args.extend(["-i", str(path)])
    if end_sec is not None and end_sec > s:
        args.extend(["-t", f"{end_sec - s:.3f}"])

    notes: list[str] = []
    if s > 0 or (end_sec is not None and end_sec < info.duration):
        notes.append(f"Trim {s:.1f}s–{e:.1f}s")

    if not needs_filter:
        args.extend(["-map", "0:v:0", "-map", "0:a?", "-c", "copy"])
        notes.append("Fast lossless cut")
    else:
        vf: list[str] = []
        if rotate_deg == 90:
            vf.append("transpose=1")
            notes.append("Rotate 90°")
        elif rotate_deg == 180:
            vf.append("transpose=1,transpose=1")
            notes.append("Rotate 180°")
        elif rotate_deg == 270:
            vf.append("transpose=2")
            notes.append("Rotate 270°")
        if abs(speed - 1.0) > 1e-3:
            vf.append(f"setpts={1.0 / speed:.5f}*PTS")
            notes.append(f"Speed {speed:g}x")

        args.extend(["-map", "0:v:0", "-vf", ",".join(vf), "-c:v", "libx264", "-crf", "20", "-preset", "fast", "-pix_fmt", "yuv420p"])
        if info.audio_streams > 0:
            args.extend(["-map", "0:a:0"])
            if abs(speed - 1.0) > 1e-3:
                atempo = max(0.5, min(2.0, speed))
                args.extend(["-af", f"atempo={atempo:.4f}", "-c:a", "aac", "-b:a", "192k"])
            else:
                args.extend(["-c:a", "aac", "-b:a", "192k"])

    if strip_metadata:
        args.extend(["-map_metadata", "-1", "-map_chapters", "-1"])
    if ext == ".mp4":
        args.extend(["-movflags", "+faststart"])
    args.extend(["-progress", "pipe:1", "-nostats", str(out_path)])

    ok, cancelled, err = _run_ffmpeg_with_progress(args, out_path, clip_dur, cancel_event, progress_callback)
    return ConvertResult(
        input_path=path,
        output_path=out_path if ok else None,
        direction="Trim & Edit",
        success=ok,
        cancelled=cancelled,
        used_reencode=needs_filter,
        note=" • ".join(notes) or "Edited",
        elapsed_seconds=time.monotonic() - t0,
        error=err or None,
    )


def compress_to_target_mb(
    input_path: Path,
    target_mb: float,
    *,
    strip_metadata: bool = False,
    output_dir: Path | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> ConvertResult:
    """Compress a video cleanly to fit within target_mb megabytes (MP4 H.264 + AAC)."""
    path = Path(input_path)
    t0 = time.monotonic()
    if target_mb <= 0.5:
        return ConvertResult(path, None, "Compress", False, error="Target size must be > 0.5 MB.")

    try:
        info = inspect_media(path)
    except Exception as exc:
        return ConvertResult(path, None, "Compress", False, error=str(exc), elapsed_seconds=time.monotonic() - t0)

    duration = max(1.0, info.duration)
    # 92% budget for container overhead safety
    total_kbps = (target_mb * 8192.0 * 0.92) / duration
    audio_kbps = 96.0 if total_kbps < 500 else 128.0
    if info.audio_streams == 0:
        audio_kbps = 0.0
    video_kbps = max(150, int(total_kbps - audio_kbps))

    folder = output_dir if output_dir is not None else path.parent
    out_path = _unique_path(folder, f"{path.stem}_{int(round(target_mb))}mb", ".mp4")
    ffmpeg = resolve_ffmpeg_tool("ffmpeg")

    args = [
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(path),
        "-map", "0:v:0",
        "-c:v", "libx264",
        "-b:v", f"{video_kbps}k",
        "-maxrate", f"{int(video_kbps * 1.25)}k",
        "-bufsize", f"{int(video_kbps * 2)}k",
        "-preset", "fast",
        "-pix_fmt", "yuv420p",
    ]
    if info.audio_streams > 0:
        args.extend(["-map", "0:a:0", "-c:a", "aac", "-b:a", f"{int(audio_kbps)}k"])
    if strip_metadata:
        args.extend(["-map_metadata", "-1", "-map_chapters", "-1"])
    args.extend(["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(out_path)])

    ok, cancelled, err = _run_ffmpeg_with_progress(args, out_path, duration, cancel_event, progress_callback)
    return ConvertResult(
        input_path=path,
        output_path=out_path if ok else None,
        direction=f"Compress → {target_mb:g} MB",
        success=ok,
        cancelled=cancelled,
        used_reencode=True,
        note=f"Target {target_mb:g} MB ({video_kbps} kbps)",
        elapsed_seconds=time.monotonic() - t0,
        error=err or None,
    )


def extract_snapshot(
    input_path: Path,
    timestamp_sec: float | None = None,
    *,
    img_format: str = "png",
    output_dir: Path | None = None,
) -> ConvertResult:
    """Extract a crisp frame snapshot (PNG or JPG) at timestamp_sec (defaults to midpoint)."""
    path = Path(input_path)
    t0 = time.monotonic()
    try:
        info = inspect_media(path)
    except Exception as exc:
        return ConvertResult(path, None, "Snapshot", False, error=str(exc), elapsed_seconds=time.monotonic() - t0)

    ts = timestamp_sec if timestamp_sec is not None else max(0.0, info.duration * 0.5)
    ts = min(ts, max(0.0, info.duration - 0.05))
    ext = ".jpg" if img_format.lower() in ("jpg", "jpeg") else ".png"
    folder = output_dir if output_dir is not None else path.parent
    out_path = _unique_path(folder, f"{path.stem}_frame_{int(round(ts))}s", ext)
    ffmpeg = resolve_ffmpeg_tool("ffmpeg")

    args = [
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{ts:.3f}",
        "-i", str(path),
        "-frames:v", "1",
        "-q:v", "2",
        str(out_path),
    ]
    proc = subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_win_flags(), timeout=30
    )
    ok = proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0
    return ConvertResult(
        input_path=path,
        output_path=out_path if ok else None,
        direction=f"Frame → {ext.lstrip('.').upper()}",
        success=ok,
        used_reencode=True,
        note=f"Captured at {ts:.1f}s",
        elapsed_seconds=time.monotonic() - t0,
        error=None if ok else (proc.stderr.strip() or "Snapshot extraction failed."),
    )
