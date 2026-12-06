"""Multi-tool metadata inspector: ExifTool + FFprobe + Native Container Parsers."""

from __future__ import annotations

import json
import struct
import threading
from pathlib import Path
from typing import Any

from metaclean.core.classifier import classify_exiftool_tag, classify_ffprobe_tag
from metaclean.core.formats import inspect_format
from metaclean.core.models import (
    FormatInfo,
    InspectionReport,
    MediaType,
    MetadataCategory,
    MetadataField,
)
from metaclean.core.tools import ToolResolver, get_tool_resolver, run_exiftool, run_subprocess

# PNG chunks allowed to remain (critical + color/transparency/animation)
PNG_SAFE_CHUNKS: frozenset[bytes] = frozenset(
    {
        b"IHDR",
        b"PLTE",
        b"IDAT",
        b"IEND",
        b"tRNS",
        b"gAMA",
        b"cHRM",
        b"sRGB",
        b"iCCP",
        b"sBIT",
        b"bKGD",
        b"pHYs",
        b"acTL",
        b"fcTL",
        b"fdAT",
    }
)

# WEBP RIFF chunks allowed to remain (image/alpha/animation/color)
WEBP_SAFE_CHUNKS: frozenset[bytes] = frozenset(
    {
        b"VP8 ",
        b"VP8L",
        b"VP8X",
        b"ALPH",
        b"ANIM",
        b"ANMF",
        b"ICCP",
    }
)


def inspect_file(
    file_path: Path,
    *,
    resolver: ToolResolver | None = None,
    cancel_event: threading.Event | None = None,
    allow_retained_orientation: bool = False,
) -> InspectionReport:
    """Inspect a media file using ExifTool, FFprobe (for videos), and native container parsers."""
    path = Path(file_path)
    resolver = resolver or get_tool_resolver()
    fmt = inspect_format(path)
    file_size = path.stat().st_size if path.exists() else 0

    report = InspectionReport(
        file_path=path,
        format_info=fmt,
        file_size=file_size,
    )

    if not path.exists():
        report.errors.append(f"File not found: {path}")
        return report

    if not fmt.is_supported:
        report.errors.append(fmt.unsupported_reason or "Unsupported format.")
        return report

    # 1. ExifTool inspection (images & videos)
    _run_exiftool_inspect(
        path,
        fmt,
        report,
        resolver=resolver,
        cancel_event=cancel_event,
        allow_retained_orientation=allow_retained_orientation,
    )

    # 2. FFprobe inspection (videos)
    if fmt.media_type == MediaType.VIDEO:
        _run_ffprobe_inspect(
            path,
            report,
            resolver=resolver,
            cancel_event=cancel_event,
        )

    # 3. Native container inspection (images)
    if fmt.media_type == MediaType.IMAGE:
        _run_native_image_inspect(path, fmt, report)

    _populate_technical_summary(report)
    return report


def _run_exiftool_inspect(
    path: Path,
    fmt: FormatInfo,
    report: InspectionReport,
    *,
    resolver: ToolResolver,
    cancel_event: threading.Event | None,
    allow_retained_orientation: bool,
) -> None:
    res = run_exiftool(
        ["-j", "-G1", "-a", "-s", "-n"],
        path,
        resolver=resolver,
        timeout=60.0,
        cancel_event=cancel_event,
    )
    if res.cancelled:
        report.errors.append("Inspection cancelled.")
        return
    if not res.stdout.strip():
        if res.stderr.strip():
            report.errors.append(f"ExifTool error: {res.stderr.strip()}")
        return

    try:
        payload = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        report.errors.append(f"Failed to parse ExifTool JSON: {exc}")
        return

    if not isinstance(payload, list) or not payload:
        return

    data: dict[str, Any] = payload[0]
    if "ExifTool:Error" in data:
        report.errors.append(f"ExifTool error: {data['ExifTool:Error']}")
        return

    for full_key, value in data.items():
        if full_key == "SourceFile":
            continue
        if ":" in full_key:
            group, tag = full_key.split(":", 1)
        else:
            group, tag = "", full_key

        if tag == "Orientation" and group in ("IFD0", "EXIF", "ExifIFD"):
            try:
                report.orientation = int(value)
            except (TypeError, ValueError):
                pass
        if group.startswith("ICC"):
            report.has_icc_profile = True
        if tag in ("FrameCount", "AnimationFrames") and isinstance(value, (int, float)) and value > 1:
            report.is_animated = True

        mf = classify_exiftool_tag(
            group,
            tag,
            value,
            fmt,
            allow_retained_orientation=allow_retained_orientation,
        )
        report.fields.append(mf)


def _run_ffprobe_inspect(
    path: Path,
    report: InspectionReport,
    *,
    resolver: ToolResolver,
    cancel_event: threading.Event | None,
) -> None:
    args = [
        str(resolver.ffprobe),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-show_chapters",
        str(path),
    ]
    res = run_subprocess(args, timeout=60.0, cancel_event=cancel_event)
    if res.cancelled:
        report.errors.append("FFprobe inspection cancelled.")
        return
    if res.returncode != 0 or not res.stdout.strip():
        report.errors.append(f"FFprobe failed (code {res.returncode}): {res.stderr.strip()}")
        return

    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        report.errors.append(f"Failed to parse FFprobe JSON: {exc}")
        return

    fmt_info = data.get("format") or {}
    if "duration" in fmt_info:
        try:
            report.duration_seconds = float(fmt_info["duration"])
        except (TypeError, ValueError):
            pass

    # Container-level tags
    for k, v in (fmt_info.get("tags") or {}).items():
        report.fields.append(classify_ffprobe_tag("FFprobe:Format", k, v))

    # Streams
    for stream in data.get("streams") or []:
        ctype = stream.get("codec_type", "unknown")
        disp = stream.get("disposition") or {}
        is_attached_pic = int(disp.get("attached_pic", 0)) == 1
        idx = stream.get("index", 0)

        if ctype == "video" and not is_attached_pic:
            report.video_streams.append(stream)
        elif ctype == "audio":
            report.audio_streams.append(stream)
        else:
            report.auxiliary_streams.append(stream)
            kind = "Embedded Cover Art" if is_attached_pic else f"Auxiliary Stream ({ctype})"
            report.fields.append(
                MetadataField(
                    group=f"FFprobe:Stream#{idx}",
                    tag=kind,
                    value=f"codec={stream.get('codec_name', 'unknown')}",
                    category=MetadataCategory.REMOVABLE_OPTIONAL,
                    source="ffprobe",
                    subgroup="Auxiliary Tracks" if not is_attached_pic else "Embedded Thumbnail",
                    is_sensitive=True,
                )
            )

        for k, v in (stream.get("tags") or {}).items():
            report.fields.append(classify_ffprobe_tag(f"FFprobe:Stream#{idx}", k, v))

    # Chapters
    chapters = data.get("chapters") or []
    report.chapters_count = len(chapters)
    for ch in chapters:
        title = (ch.get("tags") or {}).get("title", f"Chapter {ch.get('id', '')}")
        report.fields.append(
            MetadataField(
                group="FFprobe:Chapters",
                tag=f"Chapter#{ch.get('id', 0)}",
                value=str(title),
                category=MetadataCategory.REMOVABLE_OPTIONAL,
                source="ffprobe",
                subgroup="Chapters",
                is_sensitive=False,
            )
        )


def _run_native_image_inspect(path: Path, fmt: FormatInfo, report: InspectionReport) -> None:
    """Inspect native container chunks/segments that ExifTool might miss."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        report.errors.append(f"Unable to read file bytes: {exc}")
        return

    name = fmt.canonical_name
    if name == "PNG":
        _inspect_png_chunks(raw, report)
    elif name == "JPEG":
        _inspect_jpeg_segments(raw, report)
    elif name == "WEBP":
        _inspect_webp_chunks(raw, report)
    elif name == "GIF":
        _inspect_gif_blocks(raw, report)
    elif name == "BMP":
        _inspect_bmp_trailing(raw, report)


def _inspect_png_chunks(raw: bytes, report: InspectionReport) -> None:
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        report.errors.append("Invalid PNG signature.")
        return
    pos = 8
    length_total = len(raw)
    while pos + 12 <= length_total:
        chunk_len = struct.unpack(">I", raw[pos : pos + 4])[0]
        chunk_type = raw[pos + 4 : pos + 8]
        chunk_data_start = pos + 8
        chunk_end = chunk_data_start + chunk_len + 4
        if chunk_end > length_total:
            report.errors.append("Truncated PNG chunk.")
            break
        if chunk_type == b"IHDR" and chunk_len >= 10:
            color_type = raw[chunk_data_start + 9]
            if color_type in (4, 6):
                report.has_alpha = True
        elif chunk_type == b"tRNS":
            report.has_alpha = True
        elif chunk_type == b"acTL":
            report.is_animated = True
        elif chunk_type == b"iCCP":
            report.has_icc_profile = True
        elif chunk_type not in PNG_SAFE_CHUNKS:
            ctype_str = chunk_type.decode("latin1", errors="replace")
            preview = raw[chunk_data_start : min(chunk_data_start + 80, chunk_data_start + chunk_len)]
            preview_str = preview.decode("utf-8", errors="replace").replace("\x00", ": ")
            report.fields.append(
                MetadataField(
                    group="Container:PNG",
                    tag=f"Chunk:{ctype_str}",
                    value=f"{chunk_len} bytes ({preview_str})",
                    category=MetadataCategory.REMOVABLE_OPTIONAL,
                    source="container",
                    subgroup="Custom / Proprietary" if ctype_str not in ("tEXt", "zTXt", "iTXt", "eXIf", "tIME") else "Comments / Text",
                    is_sensitive=True,
                )
            )
        pos = chunk_end
        if chunk_type == b"IEND":
            if pos < length_total:
                trailing = length_total - pos
                report.fields.append(
                    MetadataField(
                        group="Container:PNG",
                        tag="TrailingDataAfterIEND",
                        value=f"{trailing} bytes",
                        category=MetadataCategory.REMOVABLE_OPTIONAL,
                        source="container",
                        subgroup="Custom / Proprietary",
                        is_sensitive=True,
                    )
                )
            break


def _inspect_jpeg_segments(raw: bytes, report: InspectionReport) -> None:
    if not raw.startswith(b"\xff\xd8"):
        report.errors.append("Invalid JPEG SOI marker.")
        return
    pos = 2
    n = len(raw)
    while pos + 2 <= n:
        if raw[pos] != 0xFF:
            break
        while pos < n and raw[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = raw[pos]
        pos += 1
        if marker == 0xD9:  # EOI
            if pos < n:
                report.fields.append(
                    MetadataField(
                        group="Container:JPEG",
                        tag="TrailingDataAfterEOI",
                        value=f"{n - pos} bytes",
                        category=MetadataCategory.REMOVABLE_OPTIONAL,
                        source="container",
                        subgroup="Custom / Proprietary",
                        is_sensitive=True,
                    )
                )
            break
        if marker == 0xDA:  # SOS — scan until EOI
            eoi = raw.rfind(b"\xff\xd9")
            if eoi != -1 and eoi + 2 < n:
                report.fields.append(
                    MetadataField(
                        group="Container:JPEG",
                        tag="TrailingDataAfterEOI",
                        value=f"{n - (eoi + 2)} bytes",
                        category=MetadataCategory.REMOVABLE_OPTIONAL,
                        source="container",
                        subgroup="Custom / Proprietary",
                        is_sensitive=True,
                    )
                )
            break
        if marker in (0x01,) or (0xD0 <= marker <= 0xD7):
            continue
        if pos + 2 > n:
            break
        seg_len = struct.unpack(">H", raw[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > n:
            break
        seg_data = raw[pos + 2 : pos + seg_len]
        if marker == 0xFE:  # COM comment
            report.fields.append(
                MetadataField(
                    group="Container:JPEG",
                    tag="COM",
                    value=seg_data[:100].decode("utf-8", errors="replace"),
                    category=MetadataCategory.REMOVABLE_OPTIONAL,
                    source="container",
                    subgroup="Comments / Text",
                    is_sensitive=True,
                )
            )
        elif 0xE2 <= marker <= 0xEF:
            # APP2 ICC_PROFILE is allowed; APP14 Adobe color transform is allowed
            if marker == 0xE2 and seg_data.startswith(b"ICC_PROFILE\x00"):
                report.has_icc_profile = True
            elif marker == 0xEE and seg_data.startswith(b"Adobe"):
                pass
            else:
                report.fields.append(
                    MetadataField(
                        group="Container:JPEG",
                        tag=f"APP{marker - 0xE0}",
                        value=f"{seg_len - 2} bytes",
                        category=MetadataCategory.REMOVABLE_OPTIONAL,
                        source="container",
                        subgroup="Custom / Proprietary",
                        is_sensitive=True,
                    )
                )
        pos += seg_len


def _inspect_webp_chunks(raw: bytes, report: InspectionReport) -> None:
    if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
        report.errors.append("Invalid WEBP RIFF header.")
        return
    pos = 12
    n = len(raw)
    while pos + 8 <= n:
        fourcc = raw[pos : pos + 4]
        size = struct.unpack("<I", raw[pos + 4 : pos + 8])[0]
        data_start = pos + 8
        padded = size + (size % 2)
        if data_start + size > n:
            break
        if fourcc == b"VP8X" and size >= 1:
            flags = raw[data_start]
            if flags & 0x10:
                report.has_alpha = True
            if flags & 0x02:
                report.is_animated = True
            if flags & 0x20:
                report.has_icc_profile = True
        elif fourcc == b"ALPH":
            report.has_alpha = True
        elif fourcc == b"ANIM":
            report.is_animated = True
        elif fourcc not in WEBP_SAFE_CHUNKS:
            fc_str = fourcc.decode("latin1", errors="replace")
            report.fields.append(
                MetadataField(
                    group="Container:WEBP",
                    tag=f"Chunk:{fc_str}",
                    value=f"{size} bytes",
                    category=MetadataCategory.REMOVABLE_OPTIONAL,
                    source="container",
                    subgroup="XMP" if "XMP" in fc_str else ("EXIF" if "EXIF" in fc_str else "Custom / Proprietary"),
                    is_sensitive=True,
                )
            )
        pos = data_start + padded


def _inspect_gif_blocks(raw: bytes, report: InspectionReport) -> None:
    if len(raw) < 13 or not raw.startswith((b"GIF87a", b"GIF89a")):
        report.errors.append("Invalid GIF header.")
        return
    packed = raw[10]
    pos = 13
    if packed & 0x80:
        gct_size = 3 * (2 ** ((packed & 0x07) + 1))
        pos += gct_size
    n = len(raw)
    frames = 0
    while pos < n:
        introducer = raw[pos]
        pos += 1
        if introducer == 0x3B:  # Trailer
            break
        if introducer == 0x2C:  # Image Descriptor
            frames += 1
            if pos + 9 > n:
                break
            img_packed = raw[pos + 8]
            pos += 9
            if img_packed & 0x80:
                lct_size = 3 * (2 ** ((img_packed & 0x07) + 1))
                pos += lct_size
            pos += 1  # LZW minimum code size
            pos = _skip_gif_subblocks(raw, pos)
        elif introducer == 0x21:  # Extension
            if pos >= n:
                break
            label = raw[pos]
            pos += 1
            if label == 0xF9:  # Graphics Control Extension
                if pos + 2 < n and (raw[pos + 1] & 0x01):
                    report.has_alpha = True
                pos = _skip_gif_subblocks(raw, pos)
            elif label == 0xFE:  # Comment Extension
                data_start = pos
                pos = _skip_gif_subblocks(raw, pos)
                report.fields.append(
                    MetadataField(
                        group="Container:GIF",
                        tag="CommentExtension",
                        value=f"{pos - data_start} bytes",
                        category=MetadataCategory.REMOVABLE_OPTIONAL,
                        source="container",
                        subgroup="Comments / Text",
                        is_sensitive=True,
                    )
                )
            elif label == 0xFF:  # Application Extension
                app_id = raw[pos + 1 : pos + 12] if pos + 12 <= n else b""
                data_start = pos
                pos = _skip_gif_subblocks(raw, pos)
                if not app_id.startswith((b"NETSCAPE2.0", b"ANIMEXTS1.0")):
                    app_name = app_id.decode("latin1", errors="replace").strip()
                    report.fields.append(
                        MetadataField(
                            group="Container:GIF",
                            tag=f"AppExtension:{app_name}",
                            value=f"{pos - data_start} bytes",
                            category=MetadataCategory.REMOVABLE_OPTIONAL,
                            source="container",
                            subgroup="XMP" if "XMP" in app_name else "Custom / Proprietary",
                            is_sensitive=True,
                        )
                    )
            else:
                pos = _skip_gif_subblocks(raw, pos)
        else:
            break
    if frames > 1:
        report.is_animated = True


def _skip_gif_subblocks(raw: bytes, pos: int) -> int:
    n = len(raw)
    while pos < n:
        block_size = raw[pos]
        pos += 1
        if block_size == 0:
            break
        pos += block_size
    return min(pos, n)


def _inspect_bmp_trailing(raw: bytes, report: InspectionReport) -> None:
    if len(raw) < 14 or not raw.startswith(b"BM"):
        report.errors.append("Invalid BMP header.")
        return
    declared_size = struct.unpack("<I", raw[2:6])[0]
    if declared_size >= 14 and len(raw) > declared_size:
        report.fields.append(
            MetadataField(
                group="Container:BMP",
                tag="TrailingDataAfterBMP",
                value=f"{len(raw) - declared_size} bytes",
                category=MetadataCategory.REMOVABLE_OPTIONAL,
                source="container",
                subgroup="Custom / Proprietary",
                is_sensitive=True,
            )
        )


def _populate_technical_summary(report: InspectionReport) -> None:
    summary: dict[str, Any] = {
        "format": report.format_info.canonical_name,
        "media_type": report.format_info.media_type.value,
        "file_size": report.file_size,
    }
    lookup = {f.tag: f.value for f in report.mandatory_fields}
    if "ImageWidth" in lookup and "ImageHeight" in lookup:
        summary["resolution"] = f"{lookup['ImageWidth']}x{lookup['ImageHeight']}"
    if report.video_streams:
        vs = report.video_streams[0]
        summary["video_codec"] = vs.get("codec_name", "unknown")
        if vs.get("width") and vs.get("height"):
            summary["resolution"] = f"{vs['width']}x{vs['height']}"
        summary["frame_rate"] = vs.get("avg_frame_rate") or vs.get("r_frame_rate", "")
    if report.audio_streams:
        aus = report.audio_streams[0]
        summary["audio_codec"] = aus.get("codec_name", "unknown")
        summary["audio_channels"] = aus.get("channels", "")
        summary["audio_sample_rate"] = aus.get("sample_rate", "")
    if report.duration_seconds is not None:
        summary["duration_seconds"] = round(report.duration_seconds, 2)
    summary["has_icc_profile"] = report.has_icc_profile
    summary["has_alpha"] = report.has_alpha
    summary["is_animated"] = report.is_animated
    summary["orientation"] = report.orientation
    report.technical_summary = summary
