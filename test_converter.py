"""Automated tests for multi-format video/audio conversion and custom options."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from converter import (
    AudioMode,
    ConvertMode,
    ConvertOptions,
    FpsPreset,
    QualityPreset,
    ResolutionPreset,
    TargetFormat,
    VideoCodec,
    convert_file,
    inspect_media,
    probe_media,
    resolve_ffmpeg_tool,
)


def _make_video(out_path: Path, *, vcodec: str = "libx264", acodec: str = "aac", size: str = "640x360") -> Path:
    ffmpeg = resolve_ffmpeg_tool("ffmpeg")
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=duration=1.2:size={size}:rate=24",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=1.2",
        "-c:v",
        vcodec,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        acodec,
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return out_path


def test_inspect_media(tmp_path: Path):
    src = _make_video(tmp_path / "sample.mkv", size="320x240")
    info = inspect_media(src)
    assert info.duration > 1.0
    assert info.width == 320 and info.height == 240
    assert info.vcodec == "h264"
    assert info.acodec == "aac"
    assert info.audio_streams == 1
    assert info.file_size > 0


def test_mkv_to_mp4_lossless(tmp_path: Path):
    src = _make_video(tmp_path / "movie.mkv")
    res = convert_file(src, mode=ConvertMode.LOSSLESS)
    assert res.success, res.error
    assert res.direction == "MKV → MP4"
    assert res.output_path is not None and res.output_path.name == "movie.mp4"
    assert not res.used_reencode
    dur, vc, ac = probe_media(res.output_path)
    assert dur > 1.0 and vc == "h264" and ac == "aac"


def test_mp4_to_mkv_lossless(tmp_path: Path):
    src = _make_video(tmp_path / "clip.mp4")
    res = convert_file(src, mode=ConvertMode.LOSSLESS)
    assert res.success, res.error
    assert res.direction == "MP4 → MKV"
    assert res.output_path is not None and res.output_path.name == "clip.mkv"
    assert not res.used_reencode


def test_mkv_with_pcm_audio_auto_transcodes_audio_only(tmp_path: Path):
    src = _make_video(tmp_path / "pcm_audio.mkv", acodec="pcm_s16le")
    res = convert_file(src, mode=ConvertMode.LOSSLESS)
    assert res.success, res.error
    assert res.output_path is not None and res.output_path.suffix == ".mp4"
    assert res.used_reencode
    dur, vc, ac = probe_media(res.output_path)
    assert dur > 1.0 and vc == "h264" and ac == "aac"


def test_convert_to_mov_webm_avi(tmp_path: Path):
    src = _make_video(tmp_path / "source.mp4")

    res_mov = convert_file(src, target_format=TargetFormat.MOV, mode=ConvertMode.LOSSLESS)
    assert res_mov.success, res_mov.error
    assert res_mov.output_path is not None and res_mov.output_path.suffix == ".mov"

    res_webm = convert_file(src, target_format=TargetFormat.WEBM, mode=ConvertMode.LOSSLESS)
    assert res_webm.success, res_webm.error
    assert res_webm.output_path is not None and res_webm.output_path.suffix == ".webm"
    _, vc, ac = probe_media(res_webm.output_path)
    assert vc == "vp9" and ac == "opus"

    res_avi = convert_file(src, target_format=TargetFormat.AVI, mode=ConvertMode.REENCODE)
    assert res_avi.success, res_avi.error
    assert res_avi.output_path is not None and res_avi.output_path.suffix == ".avi"


def test_convert_to_gif_mp3_wav(tmp_path: Path):
    src = _make_video(tmp_path / "demo.mkv")

    res_gif = convert_file(src, target_format=TargetFormat.GIF, resolution=ResolutionPreset.SD_480)
    assert res_gif.success, res_gif.error
    assert res_gif.output_path is not None and res_gif.output_path.suffix == ".gif"

    res_mp3 = convert_file(src, target_format=TargetFormat.MP3)
    assert res_mp3.success, res_mp3.error
    assert res_mp3.output_path is not None and res_mp3.output_path.suffix == ".mp3"
    _, vc, ac = probe_media(res_mp3.output_path)
    assert vc is None and ac == "mp3"

    res_wav = convert_file(src, target_format=TargetFormat.WAV)
    assert res_wav.success, res_wav.error
    assert res_wav.output_path is not None and res_wav.output_path.suffix == ".wav"


def test_custom_resize_fps_and_mute_same_format(tmp_path: Path):
    src = _make_video(tmp_path / "big.mp4", size="1280x720")
    opts = ConvertOptions(
        target_format=TargetFormat.MP4,
        mode=ConvertMode.REENCODE,
        video_codec=VideoCodec.H264,
        quality=QualityPreset.COMPACT,
        resolution=ResolutionPreset.SD_480,
        fps=FpsPreset.FPS_24,
        audio_mode=AudioMode.MUTE,
    )
    res = convert_file(src, options=opts)
    assert res.success, res.error
    assert res.output_path is not None and res.output_path.name == "big_converted.mp4"
    info = inspect_media(res.output_path)
    assert info.height == 480
    assert info.audio_streams == 0


def test_trim_speed_rotate_and_snapshot_and_compress(tmp_path: Path):
    from converter import compress_to_target_mb, extract_snapshot, parse_timestamp, trim_video

    assert parse_timestamp("01:15") == 75.0
    assert parse_timestamp("00:00:05.5") == 5.5

    src = _make_video(tmp_path / "clip.mp4", size="640x360")

    res_trim = trim_video(src, start_sec=0.1, end_sec=0.9, speed=1.5, rotate_deg=90, strip_metadata=True)
    assert res_trim.success, res_trim.error
    assert res_trim.output_path is not None and res_trim.output_path.exists()
    info = inspect_media(res_trim.output_path)
    assert info.width == 360 and info.height == 640  # rotated 90 deg

    res_comp = compress_to_target_mb(src, target_mb=2.0, strip_metadata=True)
    assert res_comp.success, res_comp.error
    assert res_comp.output_path is not None and res_comp.output_path.exists()

    res_snap = extract_snapshot(src, timestamp_sec=0.4, img_format="png")
    assert res_snap.success, res_snap.error
    assert res_snap.output_path is not None and res_snap.output_path.suffix == ".png"
