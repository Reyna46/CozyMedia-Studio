"""Core data models for MetaClean."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class MediaType(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    UNSUPPORTED = "unsupported"


class CleanMode(str, Enum):
    LOSSLESS = "lossless"
    DEEP = "deep"


class MetadataCategory(str, Enum):
    MANDATORY_TECHNICAL = "mandatory_technical"
    REMOVABLE_OPTIONAL = "removable_optional"
    SYSTEM_FILESYSTEM = "system_filesystem"
    RETAINED_ORIENTATION = "retained_orientation"
    UNKNOWN_UNSUPPORTED = "unknown_unsupported"


class VerificationStatus(str, Enum):
    VERIFIED_CLEAN = "verified_clean"
    PARTIALLY_CLEAN = "partially_clean"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"


class JobStatus(str, Enum):
    QUEUED = "queued"
    INSPECTING = "inspecting"
    CLEANING = "cleaning"
    VERIFYING = "verifying"
    VERIFIED_CLEAN = "verified_clean"
    PARTIALLY_CLEAN = "partially_clean"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class FormatInfo:
    extension: str
    canonical_name: str
    media_type: MediaType
    is_supported: bool
    lossy_in_deep_mode: bool = False
    detected_magic: str | None = None
    unsupported_reason: str | None = None


@dataclass(slots=True)
class MetadataField:
    group: str
    tag: str
    value: str
    category: MetadataCategory
    source: str  # "exiftool", "ffprobe", "container"
    subgroup: str = ""  # e.g. "GPS", "EXIF", "XMP", "IPTC", "Chapters", "Custom"
    is_sensitive: bool = False
    note: str = ""

    @property
    def qualified_name(self) -> str:
        return f"{self.group}:{self.tag}" if self.group else self.tag


@dataclass
class InspectionReport:
    file_path: Path
    format_info: FormatInfo
    file_size: int = 0
    fields: list[MetadataField] = field(default_factory=list)
    technical_summary: dict[str, Any] = field(default_factory=dict)
    chapters_count: int = 0
    auxiliary_streams: list[dict[str, Any]] = field(default_factory=list)
    video_streams: list[dict[str, Any]] = field(default_factory=list)
    audio_streams: list[dict[str, Any]] = field(default_factory=list)
    orientation: int = 1
    has_icc_profile: bool = False
    has_alpha: bool = False
    is_animated: bool = False
    duration_seconds: float | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def removable_fields(self) -> list[MetadataField]:
        return [f for f in self.fields if f.category == MetadataCategory.REMOVABLE_OPTIONAL]

    @property
    def mandatory_fields(self) -> list[MetadataField]:
        return [f for f in self.fields if f.category == MetadataCategory.MANDATORY_TECHNICAL]

    @property
    def unknown_fields(self) -> list[MetadataField]:
        return [f for f in self.fields if f.category == MetadataCategory.UNKNOWN_UNSUPPORTED]

    @property
    def retained_orientation_fields(self) -> list[MetadataField]:
        return [f for f in self.fields if f.category == MetadataCategory.RETAINED_ORIENTATION]

    @property
    def system_fields(self) -> list[MetadataField]:
        return [f for f in self.fields if f.category == MetadataCategory.SYSTEM_FILESYSTEM]

    @property
    def removable_count(self) -> int:
        return len(self.removable_fields)


@dataclass
class CleanResult:
    input_path: Path
    output_path: Path | None
    mode: CleanMode
    before: InspectionReport | None = None
    after: InspectionReport | None = None
    removed_fields: list[MetadataField] = field(default_factory=list)
    remaining_removable: list[MetadataField] = field(default_factory=list)
    remaining_unknown: list[MetadataField] = field(default_factory=list)
    retained_orientation: list[MetadataField] = field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.FAILED
    verification_notes: list[str] = field(default_factory=list)
    playability_ok: bool = False
    playability_details: str = ""
    size_before: int = 0
    size_after: int = 0
    processing_seconds: float = 0.0
    used_lossy_reencode: bool = False
    cancelled: bool = False
    error: str | None = None

    @property
    def removed_count(self) -> int:
        return len(self.removed_fields)

    @property
    def size_delta(self) -> int:
        return self.size_after - self.size_before


@dataclass(slots=True)
class BatchSettings:
    mode: CleanMode = CleanMode.LOSSLESS
    output_dir: Path | None = None  # None => same folder as source
    suffix: str = "_clean"
    overwrite_originals: bool = False
    concurrency: int = 4
    recursive_folders: bool = True
