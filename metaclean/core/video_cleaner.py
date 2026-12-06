"""Format-aware video metadata removal engine (Lossless Clean & Deep Clean)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from metaclean.core.models import CleanMode, InspectionReport
from metaclean.core.tools import CancelledError, ToolResolver, get_tool_resolver, run_subprocess


def clean_video(
    input_path: Path,
    output_path: Path,
    report: InspectionReport,
    mode: CleanMode,
    *,
    resolver: ToolResolver | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> bool:
    """Clean video metadata into output_path. Returns True if lossy re-encoding occurred."""
    resolver = resolver or get_tool_resolver()
    fmt = report.format_info.canonical_name
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Video cleaning cancelled.")

    if not report.video_streams and not report.audio_streams:
        raise RuntimeError(f"No valid video or audio streams found in {input_path.name}.")

    if mode == CleanMode.LOSSLESS:
        _run_ffmpeg_clean(
            input_path,
            output_path,
            report,
            fmt,
            deep=False,
            resolver=resolver,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
        return False

    _run_ffmpeg_clean(
        input_path,
        output_path,
        report,
        fmt,
        deep=True,
        resolver=resolver,
        cancel_event=cancel_event,
        progress_callback=progress_callback,
    )
    return True


def _build_stream_maps(report: InspectionReport) -> list[str]:
    """Map only real video and audio streams (excluding attached_pic, data, attachments)."""
    maps: list[str] = []
    for vs in report.video_streams:
        maps.extend(["-map", f"0:{vs['index']}"])
    for aus in report.audio_streams:
        maps.extend(["-map", f"0:{aus['index']}"])
    return maps


def _run_ffmpeg_clean(
    input_path: Path,
    output_path: Path,
    report: InspectionReport,
    fmt: str,
    *,
    deep: bool,
    resolver: ToolResolver,
    cancel_event: threading.Event | None,
    progress_callback: Callable[[int], None] | None,
) -> None:
    duration_us = int((report.duration_seconds or 0.0) * 1_000_000)

    args: list[str] = [
        str(resolver.ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
    ]

    args.extend(_build_stream_maps(report))

    # Strip all container metadata, stream metadata, and chapters
    args.extend(
        [
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-fflags",
            "+bitexact",
            "-flags:v",
            "+bitexact",
            "-flags:a",
            "+bitexact",
        ]
    )

    if not deep:
        args.extend(["-c", "copy"])
    else:
        args.extend(_deep_codec_args(fmt, has_audio=bool(report.audio_streams)))

    # Clear QuickTime/MP4 handler names, encoder strings, and disable timecode track generation
    if fmt in ("MP4", "MOV", "M4V"):
        args.extend(
            [
                "-movflags",
                "+faststart",
                "-write_tmcd",
                "0",
                "-metadata:s:v",
                "handler_name=",
                "-metadata:s:a",
                "handler_name=",
                "-metadata:s:v",
                "encoder=",
                "-metadata:s:a",
                "encoder=",
            ]
        )

    # Progress reporting via stdout
    args.extend(["-progress", "pipe:1", "-nostats", str(output_path)])

    def _on_progress_line(line: str) -> None:
        if not progress_callback or duration_us <= 0:
            return
        if line.startswith("out_time_us="):
            try:
                cur_us = int(line.split("=", 1)[1].strip())
                pct = max(5, min(85, int((cur_us / duration_us) * 80) + 5))
                progress_callback(pct)
            except ValueError:
                pass

    if progress_callback:
        progress_callback(5)

    res = run_subprocess(
        args,
        timeout=3600.0,
        cancel_event=cancel_event,
        stdout_line_callback=_on_progress_line,
    )
    if res.cancelled:
        raise CancelledError("Video cleaning cancelled.")
    if res.timed_out:
        raise RuntimeError(f"FFmpeg timed out while processing {input_path.name}.")
    if res.returncode != 0:
        raise RuntimeError(
            f"FFmpeg failed on {input_path.name} (exit {res.returncode}): {res.stderr.strip()}"
        )

    if progress_callback:
        progress_callback(88)


def _deep_codec_args(fmt: str, *, has_audio: bool) -> list[str]:
    """High-quality codec arguments for Deep Clean reconstruction."""
    if fmt in ("MP4", "MOV", "M4V", "MKV"):
        args = [
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-preset",
            "medium",
            "-pix_fmt",
            "yuv420p",
            "-x264-params",
            "no-info=1",
        ]
        if has_audio:
            args.extend(["-c:a", "aac", "-b:a", "256k"])
        return args
    if fmt == "WEBM":
        args = ["-c:v", "libvpx-vp9", "-crf", "24", "-b:v", "0", "-deadline", "good", "-cpu-used", "2"]
        if has_audio:
            args.extend(["-c:a", "libopus", "-b:a", "192k"])
        return args
    if fmt == "AVI":
        args = ["-c:v", "mpeg4", "-q:v", "2"]
        if has_audio:
            args.extend(["-c:a", "libmp3lame", "-b:a", "256k"])
        return args
    raise ValueError(f"Unsupported video format for Deep Clean: {fmt}")
