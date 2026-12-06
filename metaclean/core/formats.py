"""Supported media format registry and magic-byte detection."""

from __future__ import annotations

from pathlib import Path

from metaclean.core.models import FormatInfo, MediaType

IMAGE_FORMATS: dict[str, tuple[str, bool]] = {
    ".jpg": ("JPEG", True),
    ".jpeg": ("JPEG", True),
    ".png": ("PNG", False),
    ".webp": ("WEBP", True),
    ".heic": ("HEIC", True),
    ".heif": ("HEIF", True),
    ".tif": ("TIFF", False),
    ".tiff": ("TIFF", False),
    ".bmp": ("BMP", False),
    ".gif": ("GIF", False),
    ".avif": ("AVIF", True),
}

VIDEO_FORMATS: dict[str, tuple[str, bool]] = {
    ".mp4": ("MP4", True),
    ".mov": ("MOV", True),
    ".mkv": ("MKV", True),
    ".avi": ("AVI", True),
    ".webm": ("WEBM", True),
    ".m4v": ("M4V", True),
}

ALL_SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    list(IMAGE_FORMATS.keys()) + list(VIDEO_FORMATS.keys())
)


def detect_magic(file_path: Path) -> str | None:
    """Inspect file header magic bytes without relying solely on file extension."""
    try:
        with file_path.open("rb") as fh:
            header = fh.read(32)
    except OSError:
        return None

    if len(header) < 4:
        return None

    if header.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "GIF"
    if header.startswith(b"BM"):
        return "BMP"
    if header.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")):
        return "TIFF"
    if header[:4] == b"RIFF" and len(header) >= 12:
        fourcc = header[8:12]
        if fourcc == b"WEBP":
            return "WEBP"
        if fourcc == b"AVI ":
            return "AVI"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        # EBML container: Matroska or WebM
        return "EBML"
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12].decode("ascii", errors="ignore").lower()
        if brand in ("heic", "heix", "hevc", "hevx", "mif1", "msf1", "heim", "heis"):
            return "HEIC"
        if brand in ("avif", "avis"):
            return "AVIF"
        if brand == "qt  ":
            return "MOV"
        if brand in ("m4v ", "m4vh", "m4vp"):
            return "M4V"
        return "ISOBMFF"

    return None


def inspect_format(file_path: Path) -> FormatInfo:
    """Determine whether a file is a supported image or video format."""
    ext = file_path.suffix.lower()
    magic = detect_magic(file_path)

    if ext in IMAGE_FORMATS:
        canonical, lossy_deep = IMAGE_FORMATS[ext]
        return FormatInfo(
            extension=ext,
            canonical_name=canonical,
            media_type=MediaType.IMAGE,
            is_supported=True,
            lossy_in_deep_mode=lossy_deep,
            detected_magic=magic,
        )

    if ext in VIDEO_FORMATS:
        canonical, lossy_deep = VIDEO_FORMATS[ext]
        return FormatInfo(
            extension=ext,
            canonical_name=canonical,
            media_type=MediaType.VIDEO,
            is_supported=True,
            lossy_in_deep_mode=lossy_deep,
            detected_magic=magic,
        )

    reason = (
        f"Unsupported file format '{ext or '(no extension)'}'"
        + (f" (detected header: {magic})" if magic else "")
        + ". Supported images: JPG, PNG, WEBP, HEIC/HEIF, TIFF, BMP, GIF, AVIF. "
        "Supported videos: MP4, MOV, MKV, AVI, WEBM, M4V."
    )
    return FormatInfo(
        extension=ext,
        canonical_name=ext.lstrip(".").upper() or "UNKNOWN",
        media_type=MediaType.UNSUPPORTED,
        is_supported=False,
        lossy_in_deep_mode=False,
        detected_magic=magic,
        unsupported_reason=reason,
    )


def collect_files_from_paths(paths: list[Path], recursive: bool = True) -> list[Path]:
    """Expand files and directories into a deduplicated list of file paths."""
    collected: list[Path] = []
    seen: set[Path] = set()

    for p in paths:
        path = Path(p)
        if not path.exists():
            continue
        if path.is_file():
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                collected.append(resolved)
        elif path.is_dir():
            iterator = path.rglob("*") if recursive else path.glob("*")
            for child in sorted(iterator):
                if child.is_file():
                    resolved = child.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        collected.append(resolved)

    return collected
