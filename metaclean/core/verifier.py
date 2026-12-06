"""Strict post-clean metadata verification and media integrity/playability checker."""

from __future__ import annotations

import threading
from pathlib import Path

from PIL import Image

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from metaclean.core.inspector import inspect_file
from metaclean.core.models import (
    CleanMode,
    CleanResult,
    InspectionReport,
    MediaType,
    MetadataField,
    VerificationStatus,
)
from metaclean.core.tools import ToolResolver, get_tool_resolver, run_subprocess


def verify_cleaned_file(
    input_path: Path,
    output_path: Path,
    before: InspectionReport,
    mode: CleanMode,
    *,
    resolver: ToolResolver | None = None,
    cancel_event: threading.Event | None = None,
    processing_seconds: float = 0.0,
    used_lossy_reencode: bool = False,
) -> CleanResult:
    """Re-inspect cleaned file, validate playability, diff metadata, and assign strict verdict."""
    resolver = resolver or get_tool_resolver()
    allow_retained_orientation = (
        mode == CleanMode.LOSSLESS
        and before.format_info.media_type == MediaType.IMAGE
        and before.orientation != 1
    )

    after = inspect_file(
        output_path,
        resolver=resolver,
        cancel_event=cancel_event,
        allow_retained_orientation=allow_retained_orientation,
    )

    # Compute exact Before/After diff for removable + unknown fields
    before_candidates = before.removable_fields + before.unknown_fields
    after_removable = after.removable_fields
    after_unknown = after.unknown_fields
    after_retained_orient = after.retained_orientation_fields

    after_keys = {(f.qualified_name, f.value) for f in (after_removable + after_unknown)}
    removed_fields: list[MetadataField] = [
        f for f in before_candidates if (f.qualified_name, f.value) not in after_keys
    ]

    # Media validity / playability check
    playability_ok, playability_details = check_media_integrity(
        output_path,
        before.format_info.media_type,
        before=before,
        after=after,
        resolver=resolver,
        cancel_event=cancel_event,
    )

    notes: list[str] = []
    if after.errors:
        notes.extend(after.errors)

    if after_retained_orient:
        notes.append(
            "EXIF Orientation tag was retained in Lossless Clean to preserve visual orientation. "
            "Use Deep Clean to bake orientation into pixels and remove the tag completely."
        )

    if not playability_ok:
        status = VerificationStatus.FAILED
        notes.append(f"Integrity / playability check failed: {playability_details}")
    elif after_removable or after_unknown:
        status = VerificationStatus.PARTIALLY_CLEAN
        if after_removable:
            notes.append(
                f"{len(after_removable)} removable metadata field(s) still present after cleaning."
            )
        if after_unknown:
            notes.append(
                f"{len(after_unknown)} unknown/unclassified metadata field(s) remain — "
                "cannot certify 100% clean."
            )
        if mode == CleanMode.LOSSLESS:
            notes.append("Try Deep Clean to reconstruct the container from scratch.")
    else:
        status = VerificationStatus.VERIFIED_CLEAN
        notes.append(
            "All supported checks (ExifTool"
            + (", FFprobe" if before.format_info.media_type == MediaType.VIDEO else "")
            + ", container inspection) confirmed 0 removable metadata fields remain."
        )

    return CleanResult(
        input_path=input_path,
        output_path=output_path,
        mode=mode,
        before=before,
        after=after,
        removed_fields=removed_fields,
        remaining_removable=after_removable,
        remaining_unknown=after_unknown,
        retained_orientation=after_retained_orient,
        verification_status=status,
        verification_notes=notes,
        playability_ok=playability_ok,
        playability_details=playability_details,
        size_before=before.file_size,
        size_after=after.file_size,
        processing_seconds=processing_seconds,
        used_lossy_reencode=used_lossy_reencode,
    )


def check_media_integrity(
    file_path: Path,
    media_type: MediaType,
    *,
    before: InspectionReport | None = None,
    after: InspectionReport | None = None,
    resolver: ToolResolver | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[bool, str]:
    """Verify that the cleaned output file is valid, decodable, and playable."""
    resolver = resolver or get_tool_resolver()
    if not file_path.exists() or file_path.stat().st_size == 0:
        return False, "Output file is missing or empty."

    if media_type == MediaType.IMAGE:
        try:
            with Image.open(file_path) as img:
                img.verify()
            with Image.open(file_path) as img:
                img.load()
                w, h = img.size
                mode = img.mode
            return True, f"Valid image decoded ({w}x{h}, mode={mode})."
        except Exception as exc:
            return False, f"Image decode failed: {exc}"

    if media_type == MediaType.VIDEO:
        if after is not None and not after.video_streams and not after.audio_streams:
            return False, "Cleaned video contains no playable video or audio streams."
        # Decode a short slice (first 2 seconds) through FFmpeg null muxer to confirm playability
        args = [
            str(resolver.ffmpeg),
            "-v",
            "error",
            "-t",
            "2",
            "-i",
            str(file_path),
            "-f",
            "null",
            "-",
        ]
        res = run_subprocess(args, timeout=60.0, cancel_event=cancel_event)
        if res.cancelled:
            return False, "Verification cancelled."
        if res.returncode != 0:
            return False, f"FFmpeg decode error: {res.stderr.strip()}"
        v_count = len(after.video_streams) if after else 0
        a_count = len(after.audio_streams) if after else 0
        return True, f"Playable video verified ({v_count} video stream(s), {a_count} audio stream(s))."

    return False, "Unsupported media type."
