"""Strict metadata classification: Mandatory Technical vs Removable Optional vs Unknown."""

from __future__ import annotations

from typing import Any

from metaclean.core.models import FormatInfo, MediaType, MetadataCategory, MetadataField

# OS filesystem & ExifTool runner metadata (external to the media payload)
SYSTEM_GROUPS: frozenset[str] = frozenset({"System", "ExifTool"})
SYSTEM_FILE_TAGS: frozenset[str] = frozenset(
    {
        "FileName",
        "Directory",
        "FileSize",
        "FilePermissions",
        "FileModifyDate",
        "FileAccessDate",
        "FileCreateDate",
        "FileInodeChangeDate",
        "SourceFile",
    }
)

# File-group technical structure tags (not removable metadata)
MANDATORY_FILE_TAGS: frozenset[str] = frozenset(
    {
        "FileType",
        "FileTypeExtension",
        "MIMEType",
        "ExifByteOrder",
        "ImageWidth",
        "ImageHeight",
        "EncodingProcess",
        "BitsPerSample",
        "ColorComponents",
        "YCbCrSubSampling",
        "CurrentIPTCDigest",
        # AVI / BMP BITMAPINFOHEADER structural fields reported under File:
        "BMPVersion",
        "Planes",
        "BitDepth",
        "Compression",
        "ImageLength",
        "PixelsPerMeterX",
        "PixelsPerMeterY",
        "NumColors",
        "NumImportantColors",
        "RedMask",
        "GreenMask",
        "BlueMask",
        "AlphaMask",
        "ColorSpace",
    }
)

# Color rendering / ICC profile groups (mandatory for preserving color appearance)
COLOR_GROUPS: frozenset[str] = frozenset({"ICC_Profile", "ICC-header", "ICC-meas", "ICC-view"})

# Strictly removable optional metadata groups
REMOVABLE_GROUPS_PREFIXES: tuple[str, ...] = (
    "GPS",
    "XMP",
    "IPTC",
    "Photoshop",
    "MakerNotes",
    "Nikon",
    "Canon",
    "Sony",
    "Apple",
    "Samsung",
    "Google",
    "DJI",
    "GoPro",
    "Panasonic",
    "Olympus",
    "FujiFilm",
    "Pentax",
    "Kodak",
    "UserData",
    "Keys",
    "ItemList",
    "Meta",
    "MPF",
    "Ducky",
    "PrintIM",
    "FLIR",
    "ICC-desc",
    "ID3",
)

# Baseline TIFF structural IFD0 tags required for decoding TIFF images
TIFF_STRUCTURAL_IFD0_TAGS: frozenset[str] = frozenset(
    {
        "SubfileType",
        "ImageWidth",
        "ImageHeight",
        "BitsPerSample",
        "Compression",
        "PhotometricInterpretation",
        "FillOrder",
        "StripOffsets",
        "SamplesPerPixel",
        "RowsPerStrip",
        "StripByteCounts",
        "MinSampleValue",
        "MaxSampleValue",
        "PlanarConfiguration",
        "T4Options",
        "T6Options",
        "Predictor",
        "TileWidth",
        "TileLength",
        "TileOffsets",
        "TileByteCounts",
        "ExtraSamples",
        "SampleFormat",
        "JPEGTables",
        "YCbCrCoefficients",
        "YCbCrSubSampling",
        "YCbCrPositioning",
        "ReferenceBlackWhite",
        "ColorMap",
        "XResolution",
        "YResolution",
        "ResolutionUnit",
    }
)

# Mandatory technical tags by ExifTool G1 group
MANDATORY_GROUP_TAGS: dict[str, frozenset[str]] = {
    "JFIF": frozenset(
        {
            "JFIFVersion",
            "ResolutionUnit",
            "XResolution",
            "YResolution",
            "ThumbnailWidth",
            "ThumbnailHeight",
        }
    ),
    "PNG": frozenset(
        {
            "ImageWidth",
            "ImageHeight",
            "BitDepth",
            "ColorType",
            "Compression",
            "Filter",
            "Interlace",
            "SRGBRendering",
            "Gamma",
            "Chromaticities",
            "WhitePointX",
            "WhitePointY",
            "RedX",
            "RedY",
            "GreenX",
            "GreenY",
            "BlueX",
            "BlueY",
            "PixelsPerUnitX",
            "PixelsPerUnitY",
            "PixelUnits",
            "SignificantBits",
            "BackgroundColor",
            "Palette",
            "Transparency",
            "AnimationFrames",
            "AnimationPlays",
            "FrameCount",
        }
    ),
    "GIF": frozenset(
        {
            "GIFVersion",
            "ImageWidth",
            "ImageHeight",
            "HasColorMap",
            "ColorResolutionDepth",
            "BitsPerPixel",
            "BackgroundColor",
            "AnimationIterations",
            "FrameCount",
            "Duration",
            "TransparentColor",
        }
    ),
    "RIFF": frozenset(
        {
            "VP8Version",
            "HorizontalScale",
            "VerticalScale",
            "ImageWidth",
            "ImageHeight",
            "WebPFlags",
            "WebP_Flags",
            "AlphaIsUsed",
            "FrameRate",
            "MaxDataRate",
            "FrameCount",
            "StreamCount",
            "StreamType",
            "VideoCodec",
            "VideoFrameRate",
            "VideoFrameCount",
            "Quality",
            "SampleSize",
            "Encoding",
            "NumChannels",
            "SampleRate",
            "AvgBytesPerSec",
            "BitsPerSample",
            "Duration",
            "TotalFrameCount",
            "AudioCodec",
            "AudioSampleRate",
            "AudioSampleCount",
            "BMPVersion",
            "BitDepth",
            "Compression",
            "ImageLength",
            "PixelsPerMeterX",
            "PixelsPerMeterY",
            "NumColors",
            "NumImportantColors",
        }
    ),
    "BMP": frozenset(
        {
            "BMPVersion",
            "ImageWidth",
            "ImageHeight",
            "Planes",
            "BitDepth",
            "Compression",
            "ImageLength",
            "PixelsPerMeterX",
            "PixelsPerMeterY",
            "NumColors",
            "NumImportantColors",
            "RedMask",
            "GreenMask",
            "BlueMask",
            "AlphaMask",
            "ColorSpace",
            "RenderingIntent",
        }
    ),
    "QuickTime": frozenset(
        {
            "MajorBrand",
            "MinorVersion",
            "CompatibleBrands",
            "MovieHeaderVersion",
            "TimeScale",
            "Duration",
            "PreferredRate",
            "PreferredVolume",
            "PreviewTime",
            "PreviewDuration",
            "PosterTime",
            "SelectionTime",
            "SelectionDuration",
            "CurrentTime",
            "NextTrackID",
            "TrackHeaderVersion",
            "TrackID",
            "TrackDuration",
            "TrackLayer",
            "TrackVolume",
            "ImageWidth",
            "ImageHeight",
            "CleanApertureDimensions",
            "ProductionApertureDimensions",
            "EncodedPixelsDimensions",
            "GraphicsMode",
            "OpColor",
            "CompressorID",
            "SourceImageWidth",
            "SourceImageHeight",
            "XResolution",
            "YResolution",
            "BitDepth",
            "VideoFrameRate",
            "MatrixStructure",
            "MediaHeaderVersion",
            "MediaTimeScale",
            "MediaDuration",
            "MediaLanguageCode",
            "HandlerType",
            "HandlerClass",
            "Balance",
            "AudioFormat",
            "AudioChannels",
            "AudioBitsPerSample",
            "AudioSampleRate",
            "MediaDataSize",
            "MediaDataOffset",
            "MetaFormat",
            "PrimaryItemReference",
            "HEVCConfigurationVersion",
            "GeneralProfileSpace",
            "GeneralTierFlag",
            "GeneralProfileIDC",
            "GenProfileCompatibilityFlags",
            "ConstraintIndicatorFlags",
            "GeneralLevelIDC",
            "MinSpatialSegmentationIDC",
            "ParallelismType",
            "ChromaFormat",
            "BitDepthLuma",
            "BitDepthChroma",
            "AverageFrameRate",
            "ConstantFrameRate",
            "NumTemporalLayers",
            "TemporalIDNested",
            "ImageSpatialExtent",
            "ImagePixelDepth",
            "ColorProfiles",
            "ColorPrimaries",
            "TransferCharacteristics",
            "MatrixCoefficients",
            "VideoFullRangeFlag",
            "Rotation",
            "PixelAspectRatio",
            "ApertureMode",
            "LayoutFlags",
            "MovieDataSize",
            "MovieDataOffset",
            "BufferSize",
            "MaxBitrate",
            "AverageBitrate",
            "PurchaseFileFormat",
            "AV1ConfigurationVersion",
            "SeqProfile",
            "SeqLevelIdx0",
            "SeqTier0",
            "HighBitdepth",
            "TwelveBit",
            "Monochrome",
            "ChromaSubsamplingX",
            "ChromaSubsamplingY",
            "ChromaSamplePosition",
        }
    ),
    "Matroska": frozenset(
        {
            "EBMLVersion",
            "EBMLReadVersion",
            "EBMLMaxIDLength",
            "EBMLMaxSizeLength",
            "DocType",
            "DocTypeVersion",
            "DocTypeReadVersion",
            "TimecodeScale",
            "Duration",
            "DefaultDuration",
            "TrackNumber",
            "TrackUID",
            "TrackType",
            "TrackDefault",
            "TrackForced",
            "TrackLacing",
            "TrackLanguage",
            "VideoFrameRate",
            "ImageWidth",
            "ImageHeight",
            "DisplayWidth",
            "DisplayHeight",
            "DisplayUnit",
            "CodecID",
            "AudioChannels",
            "AudioSampleRate",
            "AudioBitsPerSample",
            "OutputAudioSampleRate",
            "VideoScanType",
            "MaxBlockAdditionID",
            "ColorPrimaries",
            "TransferCharacteristics",
            "MatrixCoefficients",
            "ColorRange",
            "TagTrackUID",
        }
    ),
    "Composite": frozenset(
        {
            "ImageSize",
            "Megapixels",
            "AvgBitrate",
            "Duration",
            "Rotation",
            "FrameRate",
        }
    ),
    "Meta": frozenset(
        {
            "PrimaryItemReference",
            "MetaFormat",
            "HandlerType",
        }
    ),
    "Adobe": frozenset(
        {
            "DCTEncodeVersion",
            "APP14Flags0",
            "APP14Flags1",
            "ColorTransform",
        }
    ),
}

# QuickTime/ISOBMFF binary header date fields that are physically mandatory in mvhd/tkhd/mdhd
# When zeroed out by FFmpeg -fflags +bitexact, ExifTool prints "0000:00:00 00:00:00"
ZEROABLE_CONTAINER_DATE_TAGS: frozenset[str] = frozenset(
    {
        "CreateDate",
        "ModifyDate",
        "TrackCreateDate",
        "TrackModifyDate",
        "MediaCreateDate",
        "MediaModifyDate",
    }
)

# FFprobe format/stream tags that are structural (not removable metadata)
FFPROBE_MANDATORY_TAGS: frozenset[str] = frozenset(
    {
        "major_brand",
        "minor_version",
        "compatible_brands",
        "language",
        "rotate",
    }
)

SENSITIVE_KEYWORDS: tuple[str, ...] = (
    "gps",
    "location",
    "latitude",
    "longitude",
    "altitude",
    "serial",
    "owner",
    "author",
    "artist",
    "creator",
    "camera",
    "make",
    "model",
    "lens",
    "software",
    "history",
    "usercomment",
    "comment",
    "thumbnail",
    "preview",
    "device",
    "apple",
    "android",
)


def _is_zero_date(val: str) -> bool:
    cleaned = val.strip()
    return cleaned in (
        "0000:00:00 00:00:00",
        "0000:00:00 00:00:00Z",
        "1904:01:01 00:00:00",
        "1904:01:01 00:00:00Z",
        "1970:01:01 00:00:00",
        "1970:01:01 00:00:00Z",
        "",
    )


def _infer_subgroup(group: str, tag: str) -> str:
    gl = group.lower()
    tl = tag.lower()
    if "gps" in gl or "gps" in tl or "location" in tl:
        return "GPS / Location"
    if gl.startswith("xmp"):
        return "XMP"
    if gl.startswith("iptc") or gl.startswith("photoshop"):
        return "IPTC / Photoshop"
    if gl in ("ifd0", "exififd", "interopifd", "ifd1", "subifd", "exif"):
        return "EXIF"
    if "maker" in gl or gl in ("apple", "canon", "nikon", "sony", "samsung", "google", "dji"):
        return "Camera / MakerNotes"
    if "thumb" in tl or "preview" in tl or "attached_pic" in tl:
        return "Embedded Thumbnail"
    if "chapter" in gl or "chapter" in tl:
        return "Chapters"
    if "stream" in gl or "auxiliary" in gl:
        return "Auxiliary Tracks"
    if "comment" in tl or "text" in tl or "description" in tl or "title" in tl:
        return "Comments / Text"
    if "date" in tl or "time" in tl:
        return "Timestamps"
    if gl in ("quicktime", "userdata", "keys", "itemlist", "matroska", "riff", "ffprobe"):
        return "Container / Stream Metadata"
    return "Custom / Proprietary"


def _is_sensitive(group: str, tag: str) -> bool:
    combined = f"{group}:{tag}".lower()
    return any(k in combined for k in SENSITIVE_KEYWORDS)


def classify_exiftool_tag(
    group: str,
    tag: str,
    raw_value: Any,
    format_info: FormatInfo,
    *,
    allow_retained_orientation: bool = False,
) -> MetadataField:
    """Classify a single ExifTool G1-grouped tag strictly."""
    value_str = _stringify_value(raw_value)

    # 1. OS Filesystem / ExifTool tool info
    if group in SYSTEM_GROUPS or (group == "File" and tag in SYSTEM_FILE_TAGS):
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.SYSTEM_FILESYSTEM,
            source="exiftool",
            subgroup="Filesystem",
        )

    # 2. File-level structural tags
    if group == "File" and tag in MANDATORY_FILE_TAGS:
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="exiftool",
            subgroup="Technical",
        )

    # 3. Color profile (mandatory for preserving color appearance)
    if group in COLOR_GROUPS or group.startswith("ICC"):
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="exiftool",
            subgroup="Color Profile (ICC)",
        )

    # 4. Special case: Orientation retained in Lossless mode for non-1 orientation
    if tag == "Orientation" and group in ("IFD0", "EXIF", "ExifIFD"):
        if allow_retained_orientation and value_str not in ("1", "Horizontal (normal)"):
            return MetadataField(
                group=group,
                tag=tag,
                value=value_str,
                category=MetadataCategory.RETAINED_ORIENTATION,
                source="exiftool",
                subgroup="Orientation (Lossless)",
                note="Retained in Lossless mode to preserve visual orientation; use Deep Clean to bake into pixels.",
            )
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.REMOVABLE_OPTIONAL,
            source="exiftool",
            subgroup="EXIF",
        )

    # EXIF spec requires YCbCrPositioning alongside retained IFD0:Orientation
    if allow_retained_orientation and group == "IFD0" and tag == "YCbCrPositioning":
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="exiftool",
            subgroup="Image Structure",
        )

    # Normalize Track1/Track2/... and Info G1 groups for QuickTime/Matroska containers
    effective_group = group
    if group.startswith("Track") and group[5:].isdigit():
        if format_info.canonical_name in ("MP4", "MOV", "M4V", "HEIC", "HEIF", "AVIF"):
            effective_group = "QuickTime"
        elif format_info.canonical_name in ("MKV", "WEBM"):
            effective_group = "Matroska"
    elif group == "Info" and format_info.canonical_name in ("MKV", "WEBM"):
        effective_group = "Matroska"

    # 5. TIFF baseline structural tags inside IFD0
    if (
        format_info.canonical_name == "TIFF"
        and group == "IFD0"
        and tag in TIFF_STRUCTURAL_IFD0_TAGS
    ):
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="exiftool",
            subgroup="TIFF Structure",
        )

    # 6. Zeroed mandatory binary header timestamps in QuickTime/MP4/MOV/M4V
    if effective_group == "QuickTime" and tag in ZEROABLE_CONTAINER_DATE_TAGS:
        if _is_zero_date(value_str):
            return MetadataField(
                group=group,
                tag=tag,
                value=value_str,
                category=MetadataCategory.MANDATORY_TECHNICAL,
                source="exiftool",
                subgroup="Container Header (Zeroed)",
            )
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.REMOVABLE_OPTIONAL,
            source="exiftool",
            subgroup="Timestamps",
            is_sensitive=True,
        )

    # 7. QuickTime handler descriptions & standard fourcc vendor IDs
    if effective_group == "QuickTime" and tag in ("HandlerDescription", "CompressorName"):
        low = value_str.strip().lower()
        if low in ("", "videohandler", "soundhandler", "datahandler", "vide", "soun"):
            return MetadataField(
                group=group,
                tag=tag,
                value=value_str,
                category=MetadataCategory.MANDATORY_TECHNICAL,
                source="exiftool",
                subgroup="Container Header",
            )
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.REMOVABLE_OPTIONAL,
            source="exiftool",
            subgroup="Container / Stream Metadata",
            is_sensitive=True,
        )

    if effective_group == "QuickTime" and tag in ("HandlerVendorID", "VendorID"):
        if value_str.strip() in ("", "appl", "FFMP", "[0][0][0][0]"):
            return MetadataField(
                group=group,
                tag=tag,
                value=value_str,
                category=MetadataCategory.MANDATORY_TECHNICAL,
                source="exiftool",
                subgroup="Container Header",
            )

    # Matroska spec requires non-empty MuxingApp/WritingApp; FFmpeg +bitexact writes generic "Lavf"
    if effective_group == "Matroska" and tag in ("MuxingApp", "WritingApp"):
        if value_str.strip() == "Lavf":
            return MetadataField(
                group=group,
                tag=tag,
                value=value_str,
                category=MetadataCategory.MANDATORY_TECHNICAL,
                source="exiftool",
                subgroup="Matroska Mandatory Header",
            )

    # 8. Known mandatory technical tags per group
    if effective_group in MANDATORY_GROUP_TAGS and tag in MANDATORY_GROUP_TAGS[effective_group]:
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="exiftool",
            subgroup="Technical",
        )

    # 9. Known removable optional groups (GPS, XMP, IPTC, EXIF, MakerNotes, UserData, Keys, etc.)
    if (
        group.startswith(REMOVABLE_GROUPS_PREFIXES)
        or group in ("IFD0", "ExifIFD", "InteropIFD", "IFD1", "SubIFD", "EXIF")
        or "gps" in tag.lower()
        or "comment" in tag.lower()
        or "thumbnail" in tag.lower()
        or "preview" in tag.lower()
    ):
        return MetadataField(
            group=group,
            tag=tag,
            value=value_str,
            category=MetadataCategory.REMOVABLE_OPTIONAL,
            source="exiftool",
            subgroup=_infer_subgroup(group, tag),
            is_sensitive=_is_sensitive(group, tag),
        )

    # 10. Known removable tags inside container groups (PNG text, Matroska apps, RIFF INFO, QuickTime metadata)
    if group in ("PNG", "GIF", "RIFF", "QuickTime", "Matroska", "File", "Composite", "JPEG"):
        # Any non-mandatory tag inside these groups (e.g. PNG:Author, Matroska:MuxingApp, RIFF:Software,
        # File:Comment, QuickTime:Encoder, Composite:GPSPosition) is removable optional metadata.
        removable_hints = (
            "author",
            "artist",
            "title",
            "description",
            "comment",
            "software",
            "encoder",
            "muxing",
            "writing",
            "copyright",
            "keyword",
            "subject",
            "creator",
            "date",
            "time",
            "text",
            "gps",
            "location",
            "make",
            "model",
            "vendor",
            "handler",
            "warning",
            "disclaimer",
            "source",
            "tag",
            "album",
            "genre",
            "chapter",
            "xml",
            "json",
            "custom",
        )
        tl = tag.lower()
        if any(h in tl for h in removable_hints):
            return MetadataField(
                group=group,
                tag=tag,
                value=value_str,
                category=MetadataCategory.REMOVABLE_OPTIONAL,
                source="exiftool",
                subgroup=_infer_subgroup(group, tag),
                is_sensitive=_is_sensitive(group, tag),
            )

    # 11. Anything else not on the technical allowlist is explicitly flagged as Unknown / Unsupported
    # so we NEVER falsely claim complete removal if an unknown tag remains!
    return MetadataField(
        group=group,
        tag=tag,
        value=value_str,
        category=MetadataCategory.UNKNOWN_UNSUPPORTED,
        source="exiftool",
        subgroup="Unknown / Custom",
        note="Unclassified metadata field (not on mandatory technical allowlist).",
    )


def classify_ffprobe_tag(scope: str, key: str, value: Any) -> MetadataField:
    """Classify an FFprobe format or stream tag."""
    value_str = _stringify_value(value)
    kl = key.lower()

    if kl in FFPROBE_MANDATORY_TAGS:
        return MetadataField(
            group=scope,
            tag=key,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="ffprobe",
            subgroup="Container Structure",
        )

    if kl == "handler_name" and value_str.strip().lower() in ("", "videohandler", "soundhandler", "datahandler"):
        return MetadataField(
            group=scope,
            tag=key,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="ffprobe",
            subgroup="Container Structure",
        )

    if kl == "vendor_id" and value_str.strip() in ("", "FFMP", "[0][0][0][0]"):
        return MetadataField(
            group=scope,
            tag=key,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="ffprobe",
            subgroup="Container Structure",
        )

    # Matroska/WebM mandatory MuxingApp/WritingApp placeholder under FFmpeg +bitexact & stream DURATION
    if kl == "encoder" and value_str.strip() == "Lavf":
        return MetadataField(
            group=scope,
            tag=key,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="ffprobe",
            subgroup="Container Structure",
        )

    if kl == "duration":
        return MetadataField(
            group=scope,
            tag=key,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="ffprobe",
            subgroup="Stream Technical Info",
        )

    if kl == "creation_time" and _is_zero_date(value_str):
        return MetadataField(
            group=scope,
            tag=key,
            value=value_str,
            category=MetadataCategory.MANDATORY_TECHNICAL,
            source="ffprobe",
            subgroup="Container Header (Zeroed)",
        )

    return MetadataField(
        group=scope,
        tag=key,
        value=value_str,
        category=MetadataCategory.REMOVABLE_OPTIONAL,
        source="ffprobe",
        subgroup=_infer_subgroup(scope, key),
        is_sensitive=_is_sensitive(scope, key),
    )


def _stringify_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        text = str(value)
    else:
        text = str(value)
    if len(text) > 300:
        return text[:297] + "..."
    return text
