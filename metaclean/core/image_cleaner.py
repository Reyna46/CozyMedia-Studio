"""Format-aware image metadata removal engine (Lossless Clean & Deep Clean)."""

from __future__ import annotations

import shutil
import struct
import threading
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps, ImageSequence

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    _HAS_PILLOW_HEIF = True
except Exception:
    _HAS_PILLOW_HEIF = False

from metaclean.core.inspector import PNG_SAFE_CHUNKS, WEBP_SAFE_CHUNKS
from metaclean.core.models import CleanMode, InspectionReport
from metaclean.core.tools import CancelledError, ToolResolver, get_tool_resolver, run_exiftool


def clean_image(
    input_path: Path,
    output_path: Path,
    report: InspectionReport,
    mode: CleanMode,
    *,
    resolver: ToolResolver | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> bool:
    """Clean image metadata into output_path. Returns True if lossy re-encoding occurred."""
    resolver = resolver or get_tool_resolver()
    fmt = report.format_info.canonical_name
    _check_cancel(cancel_event)

    if progress_callback:
        progress_callback(15)

    if mode == CleanMode.LOSSLESS:
        _clean_image_lossless(
            input_path,
            output_path,
            report,
            fmt,
            resolver=resolver,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
        return False

    return _clean_image_deep(
        input_path,
        output_path,
        report,
        fmt,
        resolver=resolver,
        cancel_event=cancel_event,
        progress_callback=progress_callback,
    )


def _clean_image_lossless(
    input_path: Path,
    output_path: Path,
    report: InspectionReport,
    fmt: str,
    *,
    resolver: ToolResolver,
    cancel_event: threading.Event | None,
    progress_callback: Callable[[int], None] | None,
) -> None:
    if fmt == "PNG":
        _scrub_png_lossless(input_path, output_path)
    elif fmt == "WEBP":
        _scrub_webp_lossless(input_path, output_path)
    elif fmt == "GIF":
        _scrub_gif_lossless(input_path, output_path)
    elif fmt == "BMP":
        _scrub_bmp_lossless(input_path, output_path)
    elif fmt == "JPEG":
        # Pass 1: ExifTool strip preserving ICC_Profile (and Orientation only if != 1)
        _exiftool_strip_image(
            input_path,
            output_path,
            report,
            preserve_orientation=(report.orientation != 1),
            resolver=resolver,
            cancel_event=cancel_event,
        )
        if progress_callback:
            progress_callback(65)
        # Pass 2: Native JPEG segment scrubber to remove COM, stray APPn, and trailing EOI bytes
        _scrub_jpeg_segments(output_path, keep_app1=(report.orientation != 1))
    elif fmt in ("TIFF", "HEIC", "HEIF", "AVIF"):
        _exiftool_strip_image(
            input_path,
            output_path,
            report,
            preserve_orientation=(report.orientation != 1),
            resolver=resolver,
            cancel_event=cancel_event,
        )
    else:
        raise ValueError(f"Unsupported image format: {fmt}")

    if progress_callback:
        progress_callback(85)


def _exiftool_strip_image(
    input_path: Path,
    output_path: Path,
    report: InspectionReport,
    *,
    preserve_orientation: bool,
    resolver: ToolResolver,
    cancel_event: threading.Event | None,
) -> None:
    shutil.copy2(input_path, output_path)
    fmt = report.format_info.canonical_name
    if fmt in ("AVIF", "HEIC", "HEIF"):
        args = [
            "-overwrite_original",
            "-all=",
            "-EXIF:All=",
            "-XMP:All=",
        ]
    else:
        args = [
            "-overwrite_original",
            "-all=",
            "-EXIF:All=",
            "-XMP:All=",
            "-IPTC:All=",
            "-GPS:All=",
            "-Photoshop:All=",
            "-Comment=",
            "-ThumbnailImage=",
            "-PreviewImage=",
        ]
    # On TIFF, ExifTool's `-all=` intentionally skips IFD0 tags to protect TIFF structure,
    # so we explicitly clear each detected removable IFD0 tag by name.
    if fmt == "TIFF":
        seen_targets: set[str] = set()
        for mf in report.removable_fields:
            if mf.source == "exiftool" and mf.tag:
                if preserve_orientation and mf.tag == "Orientation":
                    continue
                target = f"-{mf.group}:{mf.tag}=" if mf.group else f"-{mf.tag}="
                if target not in seen_targets:
                    seen_targets.add(target)
                    args.append(target)

    if report.has_icc_profile or preserve_orientation:
        args.extend(["-tagsFromFile", "@"])
        if report.has_icc_profile:
            args.append("-ICC_Profile")
        if preserve_orientation:
            args.append("-Orientation")

    res = run_exiftool(args, output_path, resolver=resolver, timeout=120.0, cancel_event=cancel_event)
    if res.cancelled:
        raise CancelledError("Image cleaning cancelled.")
    if res.returncode != 0:
        raise RuntimeError(f"ExifTool failed on {input_path.name}: {res.stderr.strip() or res.stdout.strip()}")


def _scrub_png_lossless(input_path: Path, output_path: Path) -> None:
    """Losslessly rebuild PNG keeping only critical + color/transparency/APNG chunks."""
    raw = input_path.read_bytes()
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG file header.")

    out = bytearray(b"\x89PNG\r\n\x1a\n")
    pos = 8
    total = len(raw)
    saw_iend = False

    while pos + 12 <= total:
        chunk_len = struct.unpack(">I", raw[pos : pos + 4])[0]
        chunk_type = raw[pos + 4 : pos + 8]
        chunk_end = pos + 12 + chunk_len
        if chunk_end > total:
            raise ValueError("Corrupted/truncated PNG chunk.")
        if chunk_type in PNG_SAFE_CHUNKS:
            out.extend(raw[pos:chunk_end])
        pos = chunk_end
        if chunk_type == b"IEND":
            saw_iend = True
            break

    if not saw_iend:
        raise ValueError("PNG file missing IEND chunk.")

    output_path.write_bytes(bytes(out))


def _scrub_jpeg_segments(jpeg_path: Path, *, keep_app1: bool = False) -> None:
    """Remove residual COM markers, non-ICC/non-Adobe APPn markers, and trailing bytes after EOI."""
    raw = jpeg_path.read_bytes()
    if not raw.startswith(b"\xff\xd8"):
        raise ValueError("Invalid JPEG header.")

    out = bytearray(b"\xff\xd8")
    pos = 2
    n = len(raw)

    while pos + 2 <= n:
        if raw[pos] != 0xFF:
            out.extend(raw[pos:])
            break
        marker_start = pos
        while pos < n and raw[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = raw[pos]
        pos += 1

        if marker == 0xD9:  # EOI
            out.extend(b"\xff\xd9")
            break

        if marker == 0xDA:  # SOS -> copy compressed scan data up to final EOI
            eoi = raw.rfind(b"\xff\xd9")
            if eoi != -1 and eoi >= marker_start:
                out.extend(raw[marker_start : eoi + 2])
            else:
                out.extend(raw[marker_start:])
            break

        if marker == 0x01 or (0xD0 <= marker <= 0xD7):
            out.extend(bytes([0xFF, marker]))
            continue

        if pos + 2 > n:
            break
        seg_len = struct.unpack(">H", raw[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > n:
            raise ValueError("Corrupted JPEG segment length.")

        seg_data = raw[pos + 2 : pos + seg_len]
        keep = True
        if marker == 0xFE:  # COM
            keep = False
        elif marker == 0xE1:  # APP1 (EXIF/XMP)
            keep = keep_app1 and seg_data.startswith(b"Exif\x00\x00")
        elif 0xE2 <= marker <= 0xEF:
            if marker == 0xE2 and seg_data.startswith(b"ICC_PROFILE\x00"):
                keep = True
            elif marker == 0xEE and seg_data.startswith(b"Adobe"):
                keep = True
            else:
                keep = False

        if keep:
            out.extend(bytes([0xFF, marker]))
            out.extend(raw[pos : pos + seg_len])
        pos += seg_len

    jpeg_path.write_bytes(bytes(out))


def _scrub_webp_lossless(input_path: Path, output_path: Path) -> None:
    """Losslessly rebuild WEBP RIFF container stripping EXIF, XMP, and unknown chunks."""
    raw = input_path.read_bytes()
    if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
        raise ValueError("Invalid WEBP RIFF header.")

    chunks: list[tuple[bytes, bytes]] = []
    pos = 12
    n = len(raw)
    has_icc = False
    has_alpha = False
    has_anim = False

    while pos + 8 <= n:
        fourcc = raw[pos : pos + 4]
        size = struct.unpack("<I", raw[pos + 4 : pos + 8])[0]
        data_start = pos + 8
        if data_start + size > n:
            raise ValueError("Corrupted/truncated WEBP chunk.")
        data = raw[data_start : data_start + size]
        padded = size + (size % 2)
        pos = data_start + padded

        if fourcc in WEBP_SAFE_CHUNKS:
            if fourcc == b"ICCP":
                has_icc = True
            elif fourcc == b"ALPH":
                has_alpha = True
            elif fourcc == b"ANIM":
                has_anim = True
            chunks.append((fourcc, data))

    body = bytearray(b"WEBP")
    for fourcc, data in chunks:
        if fourcc == b"VP8X" and len(data) >= 10:
            # Clear EXIF (bit 3 = 0x08) and XMP (bit 2 = 0x04) feature flags
            flags = data[0] & ~0x0C
            if has_icc:
                flags |= 0x20
            if has_alpha:
                flags |= 0x10
            if has_anim:
                flags |= 0x02
            data = bytes([flags]) + data[1:]
        body.extend(fourcc)
        body.extend(struct.pack("<I", len(data)))
        body.extend(data)
        if len(data) % 2 == 1:
            body.append(0)

    out = b"RIFF" + struct.pack("<I", len(body)) + bytes(body)
    output_path.write_bytes(out)


def _scrub_gif_lossless(input_path: Path, output_path: Path) -> None:
    """Losslessly rebuild GIF stripping Comment extensions and non-animation App extensions."""
    raw = input_path.read_bytes()
    if len(raw) < 13 or not raw.startswith((b"GIF87a", b"GIF89a")):
        raise ValueError("Invalid GIF header.")

    out = bytearray()
    packed = raw[10]
    header_end = 13
    if packed & 0x80:
        header_end += 3 * (2 ** ((packed & 0x07) + 1))
    if header_end > len(raw):
        raise ValueError("Corrupted GIF Global Color Table.")
    out.extend(raw[:header_end])

    pos = header_end
    n = len(raw)
    while pos < n:
        block_start = pos
        introducer = raw[pos]
        pos += 1
        if introducer == 0x3B:  # Trailer
            out.append(0x3B)
            break
        if introducer == 0x2C:  # Image Descriptor
            if pos + 9 > n:
                raise ValueError("Corrupted GIF Image Descriptor.")
            img_packed = raw[pos + 8]
            pos += 9
            if img_packed & 0x80:
                pos += 3 * (2 ** ((img_packed & 0x07) + 1))
            pos += 1  # LZW minimum code size
            pos = _advance_gif_subblocks(raw, pos)
            out.extend(raw[block_start:pos])
        elif introducer == 0x21:  # Extension
            if pos >= n:
                break
            label = raw[pos]
            pos += 1
            if label == 0xFE:  # Comment Extension -> strip
                pos = _advance_gif_subblocks(raw, pos)
            elif label == 0xFF:  # Application Extension
                app_id = raw[pos + 1 : pos + 12] if pos + 12 <= n else b""
                pos = _advance_gif_subblocks(raw, pos)
                if app_id.startswith((b"NETSCAPE2.0", b"ANIMEXTS1.0")):
                    out.extend(raw[block_start:pos])
            else:
                # Keep Graphics Control Extension (0xF9) and Plain Text (0x01)
                pos = _advance_gif_subblocks(raw, pos)
                if label == 0xF9:
                    out.extend(raw[block_start:pos])
        else:
            raise ValueError(f"Corrupted GIF block introducer: 0x{introducer:02x}")

    if not out.endswith(b"\x3b"):
        out.append(0x3B)
    output_path.write_bytes(bytes(out))


def _advance_gif_subblocks(raw: bytes, pos: int) -> int:
    n = len(raw)
    while pos < n:
        size = raw[pos]
        pos += 1
        if size == 0:
            break
        pos += size
    return min(pos, n)


def _scrub_bmp_lossless(input_path: Path, output_path: Path) -> None:
    """Validate BMP header and trim any trailing bytes appended after the BMP payload."""
    raw = input_path.read_bytes()
    if len(raw) < 14 or not raw.startswith(b"BM"):
        raise ValueError("Invalid BMP header.")
    declared_size = struct.unpack("<I", raw[2:6])[0]
    if 14 <= declared_size <= len(raw):
        output_path.write_bytes(raw[:declared_size])
    else:
        output_path.write_bytes(raw)


def _clean_image_deep(
    input_path: Path,
    output_path: Path,
    report: InspectionReport,
    fmt: str,
    *,
    resolver: ToolResolver,
    cancel_event: threading.Event | None,
    progress_callback: Callable[[int], None] | None,
) -> bool:
    """Reconstruct image into a fresh, sanitized container with baked orientation & zero metadata."""
    _check_cancel(cancel_event)

    with Image.open(input_path) as img:
        icc_profile = img.info.get("icc_profile")
        is_animated = getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1

        if progress_callback:
            progress_callback(45)

        if is_animated and fmt in ("GIF", "WEBP", "PNG"):
            frames: list[Image.Image] = []
            durations: list[int] = []
            for frame in ImageSequence.Iterator(img):
                durations.append(int(frame.info.get("duration", 100)))
                frames.append(frame.copy())
            loop = img.info.get("loop", 0)
            save_kwargs: dict[str, object] = {
                "save_all": True,
                "append_images": frames[1:],
                "duration": durations,
                "loop": loop,
            }
            if icc_profile and fmt != "GIF":
                save_kwargs["icc_profile"] = icc_profile
            if fmt == "WEBP":
                save_kwargs["quality"] = 95
                save_kwargs["method"] = 4
            frames[0].save(output_path, format=fmt, **save_kwargs)
            lossy = fmt == "WEBP"
        else:
            transposed = ImageOps.exif_transpose(img)
            # Strip all info metadata, keeping only ICC profile if present
            save_kwargs = {}
            if icc_profile and fmt not in ("BMP", "GIF"):
                save_kwargs["icc_profile"] = icc_profile

            if fmt == "JPEG":
                if transposed.mode not in ("RGB", "L", "CMYK"):
                    transposed = transposed.convert("RGB")
                transposed.save(
                    output_path,
                    format="JPEG",
                    quality=95,
                    subsampling=0,
                    optimize=True,
                    **save_kwargs,
                )
                lossy = True
            elif fmt == "PNG":
                transposed.save(output_path, format="PNG", optimize=True, **save_kwargs)
                lossy = False
            elif fmt == "WEBP":
                transposed.save(output_path, format="WEBP", quality=95, method=4, **save_kwargs)
                lossy = True
            elif fmt == "TIFF":
                transposed.save(output_path, format="TIFF", compression="tiff_deflate", **save_kwargs)
                lossy = False
            elif fmt == "BMP":
                if transposed.mode == "RGBA":
                    transposed = transposed.convert("RGB")
                transposed.save(output_path, format="BMP")
                lossy = False
            elif fmt == "GIF":
                transposed.save(output_path, format="GIF")
                lossy = False
            elif fmt == "AVIF":
                transposed.save(output_path, format="AVIF", quality=90, **save_kwargs)
                lossy = True
            elif fmt in ("HEIC", "HEIF"):
                if not _HAS_PILLOW_HEIF:
                    raise RuntimeError("pillow-heif is required for Deep Clean on HEIC/HEIF.")
                transposed.save(output_path, format="HEIF", quality=90, **save_kwargs)
                lossy = True
            else:
                raise ValueError(f"Unsupported image format for Deep Clean: {fmt}")

    if progress_callback:
        progress_callback(85)
    return lossy


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Operation cancelled.")
