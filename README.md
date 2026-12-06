# CozyMedia Studio

A warm, cozy all-in-one desktop media studio built with **Python** and **PySide6**, combining a multi-format **Video & Audio Converter**, **MetaClean** privacy metadata scrubber, **Media Downloader & AI Voice Extractor**, and **Quick Video Tools** in a single clean interface.

Designed with two handcrafted palettes — **Fireside Dark** and **Warm Cream Latte Light** — with native Windows dark/light titlebar support.

---

## Screenshots

| Video & Audio Converter (Fireside Dark) | Downloader & AI Voice Extractor |
| :---: | :---: |
| ![Video Converter](docs/screenshots/converter-dark.png) | ![Downloader & AI Voice](docs/screenshots/downloader-dark.png) |

| MetaClean Privacy Scrubber | Quick Video Tools (Cream Latte Light) |
| :---: | :---: |
| ![MetaClean](docs/screenshots/metaclean-dark.png) | ![Quick Tools Light](docs/screenshots/quicktools-light.png) |

---

## Features

### 1. Multi-Format Video & Audio Converter
- Drag-and-drop batch queue for **MKV, MP4, MOV, WebM, AVI, FLV, WMV, M4V, TS, GIF** and audio formats.
- Fast **Lossless Remux** (instant stream copy when codecs are compatible) or full **Re-encode** with configurable Video Codec, Quality preset, Resolution, FPS, and Audio mode.
- Automatic `ffmpeg` / `ffprobe` resolution (supports bundled `vendor/ffmpeg` or system `PATH`).

### 2. MetaClean — Privacy Metadata Inspector & Scrubber
- Inspects and strips hidden metadata (EXIF, XMP, IPTC, GPS location, camera/device tags, container tags) from **images, videos, audio, and documents**.
- Post-clean verification engine confirming metadata removal status.
- Supports ExifTool / Pillow / `pillow-heif` (including HEIC/HEIF images).

### 3. Downloader & AI Voice Extractor
- Download videos and audio via **`yt-dlp`** + **FFmpeg** with live speed, progress, and ETA display.
- **AI Voice / Stem Extraction** powered by **Demucs (`htdemucs`)** (with automatic CUDA GPU detection when available) to isolate vocals and instrumentals.
- One-click **Send to MetaClean** workflow right after downloading.

### 4. Quick Video Tools
- **Trim, Speed & Rotate**: Cut segments by timestamp, change playback speed, or rotate clips.
- **Compress to Target MB**: Two-pass / bitrate-calculated compression to hit exact file-size limits (e.g., Discord, WhatsApp, email).
- **Frame Snapshot Grabber**: Extract crisp frames at any timestamp with live preview.

---

## Requirements

- **Python 3.10+**
- **FFmpeg & FFprobe** installed in `PATH` (or placed in `vendor/ffmpeg/`)
- **ExifTool** (optional, recommended for full MetaClean metadata support; in `PATH` or `vendor/exiftool/`)
- **Demucs** (optional, only needed for AI vocal/instrumental stem separation)

---

## Getting Started

```powershell
# 1. Clone the repository
git clone https://github.com/Reyna46/CozyMedia-Studio.git
cd CozyMedia-Studio

# 2. Create a virtual environment and install dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. Launch CozyMedia Studio
python app.py
```

### Optional: AI Voice Extractor Support
```powershell
pip install demucs
```

---

## Build Standalone Windows Executable

```powershell
pyinstaller CozyMediaStudio.spec --noconfirm
```

The built app is placed in `dist/CozyMediaStudio/CozyMediaStudio.exe`.

---

## Running Tests

```powershell
pytest test_converter.py
```

---

## License

MIT License — see [LICENSE](LICENSE).
