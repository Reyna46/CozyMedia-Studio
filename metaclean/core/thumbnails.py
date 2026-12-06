"""Local offline thumbnail generator for images and videos."""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from metaclean.core.formats import inspect_format
from metaclean.core.models import MediaType
from metaclean.core.tools import ToolResolver, get_tool_resolver, run_subprocess


def generate_thumbnail_bytes(
    file_path: Path,
    size: tuple[int, int] = (96, 96),
    *,
    resolver: ToolResolver | None = None,
) -> bytes | None:
    """Return PNG thumbnail bytes for a supported image or video file, or None on failure."""
    path = Path(file_path)
    if not path.is_file():
        return None
    fmt = inspect_format(path)
    if not fmt.is_supported:
        return None

    if fmt.media_type == MediaType.IMAGE:
        return _image_thumbnail(path, size)
    if fmt.media_type == MediaType.VIDEO:
        return _video_thumbnail(path, size, resolver=resolver or get_tool_resolver())
    return None


def _image_thumbnail(path: Path, size: tuple[int, int]) -> bytes | None:
    try:
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail(size, Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.convert("RGBA").save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        return None


def _video_thumbnail(path: Path, size: tuple[int, int], *, resolver: ToolResolver) -> bytes | None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="metaclean_thumb_"))
    out_png = tmp_dir / "thumb.png"
    try:
        for seek in ("00:00:00.500", "00:00:00.000"):
            args = [
                str(resolver.ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                seek,
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease",
                str(out_png),
            ]
            res = run_subprocess(args, timeout=15.0)
            if res.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0:
                return out_png.read_bytes()
        return None
    except Exception:
        return None
    finally:
        import shutil

        shutil.rmtree(tmp_dir, ignore_errors=True)
