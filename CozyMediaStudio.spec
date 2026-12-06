# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for CozyMedia Studio (Video Converter + MetaClean + Quick Tools)."""

from pathlib import Path

HERE = Path(SPECPATH).resolve()

datas = [
    (str(HERE / "assets"), "assets"),
]
for tool_dir in ("ffmpeg", "exiftool"):
    cand = HERE / "vendor" / tool_dir
    if cand.exists():
        datas.append((str(cand), f"vendor/{tool_dir}"))

excludes = [
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtCharts",
    "PySide6.QtPdf",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "tkinter",
    "pytest",
]

a = Analysis(
    [str(HERE / "app.py")],
    pathex=[str(HERE)],
    binaries=[],
    datas=datas,
    hiddenimports=["pillow_heif", "PIL"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CozyMediaStudio",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(HERE / "assets" / "mkvmp4.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="CozyMediaStudio",
)
