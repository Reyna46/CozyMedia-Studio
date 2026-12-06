"""Unified metadata cleaning orchestrator with atomic temp files and guaranteed cleanup."""

from __future__ import annotations

import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from metaclean.core.image_cleaner import clean_image
from metaclean.core.inspector import inspect_file
from metaclean.core.models import (
    BatchSettings,
    CleanMode,
    CleanResult,
    MediaType,
    VerificationStatus,
)
from metaclean.core.tools import CancelledError, ToolResolver, get_tool_resolver
from metaclean.core.verifier import verify_cleaned_file
from metaclean.core.video_cleaner import clean_video


def resolve_output_path(input_path: Path, settings: BatchSettings) -> Path:
    """Compute safe output path using `_clean` suffix without overwriting originals by default."""
    if settings.overwrite_originals and settings.output_dir is None:
        return input_path

    target_dir = settings.output_dir if settings.output_dir is not None else input_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    stem = input_path.stem
    suffix = input_path.suffix
    clean_suffix = settings.suffix if not settings.overwrite_originals else ""
    candidate = target_dir / f"{stem}{clean_suffix}{suffix}"

    # Avoid silently overwriting the source file or a previous unrelated file
    if candidate.resolve() == input_path.resolve() and not settings.overwrite_originals:
        candidate = target_dir / f"{stem}_clean{suffix}"

    counter = 2
    while candidate.exists() and not settings.overwrite_originals:
        candidate = target_dir / f"{stem}{clean_suffix}_{counter}{suffix}"
        counter += 1

    return candidate


def clean_file(
    input_path: Path,
    settings: BatchSettings | None = None,
    *,
    resolver: ToolResolver | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
) -> CleanResult:
    """Full end-to-end pipeline: Pre-Inspect -> Clean to temp -> Post-Inspect & Verify -> Atomic save."""
    path = Path(input_path)
    settings = settings or BatchSettings()
    resolver = resolver or get_tool_resolver()
    start = time.monotonic()

    if not path.exists():
        return CleanResult(
            input_path=path,
            output_path=None,
            mode=settings.mode,
            verification_status=VerificationStatus.FAILED,
            error=f"File does not exist: {path}",
        )

    if stage_callback:
        stage_callback("inspecting")
    if progress_callback:
        progress_callback(5)

    before = inspect_file(path, resolver=resolver, cancel_event=cancel_event)

    if cancel_event is not None and cancel_event.is_set():
        return CleanResult(
            input_path=path,
            output_path=None,
            mode=settings.mode,
            before=before,
            size_before=before.file_size,
            verification_status=VerificationStatus.FAILED,
            cancelled=True,
            error="Cancelled by user.",
            processing_seconds=time.monotonic() - start,
        )

    if not before.format_info.is_supported:
        return CleanResult(
            input_path=path,
            output_path=None,
            mode=settings.mode,
            before=before,
            size_before=before.file_size,
            verification_status=VerificationStatus.UNSUPPORTED,
            verification_notes=[before.format_info.unsupported_reason or "Unsupported format."],
            error=before.format_info.unsupported_reason,
            processing_seconds=time.monotonic() - start,
        )

    if before.errors:
        return CleanResult(
            input_path=path,
            output_path=None,
            mode=settings.mode,
            before=before,
            size_before=before.file_size,
            verification_status=VerificationStatus.FAILED,
            verification_notes=list(before.errors),
            error="; ".join(before.errors),
            processing_seconds=time.monotonic() - start,
        )

    tmp_dir = Path(tempfile.mkdtemp(prefix="metaclean_"))
    tmp_out = tmp_dir / f"cleaned{path.suffix.lower()}"

    try:
        if stage_callback:
            stage_callback("cleaning")

        if before.format_info.media_type == MediaType.IMAGE:
            used_lossy = clean_image(
                path,
                tmp_out,
                before,
                settings.mode,
                resolver=resolver,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
            )
        elif before.format_info.media_type == MediaType.VIDEO:
            used_lossy = clean_video(
                path,
                tmp_out,
                before,
                settings.mode,
                resolver=resolver,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
            )
        else:
            raise ValueError("Unsupported media type.")

        if cancel_event is not None and cancel_event.is_set():
            raise CancelledError("Cancelled before verification.")

        if stage_callback:
            stage_callback("verifying")
        if progress_callback:
            progress_callback(92)

        final_out = resolve_output_path(path, settings)
        shutil.move(str(tmp_out), str(final_out))

        result = verify_cleaned_file(
            path,
            final_out,
            before,
            settings.mode,
            resolver=resolver,
            cancel_event=cancel_event,
            processing_seconds=time.monotonic() - start,
            used_lossy_reencode=used_lossy,
        )

        if progress_callback:
            progress_callback(100)
        return result

    except CancelledError:
        return CleanResult(
            input_path=path,
            output_path=None,
            mode=settings.mode,
            before=before,
            size_before=before.file_size,
            verification_status=VerificationStatus.FAILED,
            cancelled=True,
            error="Cancelled by user.",
            processing_seconds=time.monotonic() - start,
        )
    except Exception as exc:
        return CleanResult(
            input_path=path,
            output_path=None,
            mode=settings.mode,
            before=before,
            size_before=before.file_size,
            verification_status=VerificationStatus.FAILED,
            verification_notes=[str(exc)],
            error=str(exc),
            processing_seconds=time.monotonic() - start,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
