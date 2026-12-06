"""Application dialogs: Settings, Deep Clean lossy warning, and About/Licenses."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
)

from metaclean.core.models import BatchSettings
from metaclean.version import APP_DESCRIPTION, APP_NAME, APP_VERSION


def confirm_deep_clean_lossy(parent, lossy_count: int, total_count: int) -> bool:
    """Warn users explicitly before any lossy re-encoding in Deep Clean mode."""
    msg = QMessageBox(parent)
    msg.setWindowTitle("Deep Clean — Lossy Re-Encoding Warning")
    msg.setIcon(QMessageBox.Icon.Warning)
    msg.setText(
        f"Deep Clean will reconstruct {total_count} file(s) into fresh containers."
    )
    msg.setInformativeText(
        f"{lossy_count} of the queued file(s) use lossy formats (e.g., JPEG, WEBP, HEIC, AVIF, or Video) "
        "and will be re-encoded at high quality to guarantee complete metadata removal.\n\n"
        "Original files will NOT be overwritten (saved with the '_clean' suffix).\n"
        "Do you want to proceed with Deep Clean?"
    )
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
    msg.setDefaultButton(QMessageBox.StandardButton.Cancel)
    return msg.exec() == QMessageBox.StandardButton.Yes


class SettingsDialog(QDialog):
    """Configure batch concurrency, recursive folder imports, and output naming."""

    def __init__(self, settings: BatchSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} Settings")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(12)

        self.spin_concurrency = QSpinBox()
        self.spin_concurrency.setRange(1, max(16, (os.cpu_count() or 4) * 2))
        self.spin_concurrency.setValue(settings.concurrency)

        self.edit_suffix = QLineEdit(settings.suffix)
        self.edit_suffix.setPlaceholderText("_clean")

        self.chk_recursive = QCheckBox("Import subfolders recursively when adding folders")
        self.chk_recursive.setChecked(settings.recursive_folders)

        self.chk_overwrite = QCheckBox("Overwrite original files (NOT recommended — disabled by default)")
        self.chk_overwrite.setChecked(settings.overwrite_originals)

        form.addRow("Concurrent Workers:", self.spin_concurrency)
        form.addRow("Cleaned File Suffix:", self.edit_suffix)
        form.addRow("", self.chk_recursive)
        form.addRow("", self.chk_overwrite)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply_to(self, settings: BatchSettings) -> None:
        settings.concurrency = self.spin_concurrency.value()
        settings.suffix = self.edit_suffix.text().strip() or "_clean"
        settings.recursive_folders = self.chk_recursive.isChecked()
        settings.overwrite_originals = self.chk_overwrite.isChecked()


class AboutDialog(QDialog):
    """Display application info, privacy guarantees, and bundled third-party licenses."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setMinimumSize(580, 460)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel(f"{APP_NAME} v{APP_VERSION}")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #2DD4BF;")
        desc = QLabel(
            f"{APP_DESCRIPTION}\n\n"
            "Privacy Guarantee: 100% offline. No cloud uploads, no analytics, no telemetry, "
            "and original files are preserved untouched by default."
        )
        desc.setWordWrap(True)

        lic_label = QLabel("Bundled Open-Source Dependencies & License Notices:")
        lic_label.setStyleSheet("font-weight: 600; margin-top: 6px;")

        lic_box = QTextEdit()
        lic_box.setReadOnly(True)
        lic_box.setPlainText(_load_license_text())

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        layout.addWidget(title)
        layout.addWidget(desc)
        layout.addWidget(lic_label)
        layout.addWidget(lic_box, 1)
        layout.addWidget(buttons)


def _load_license_text() -> str:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "licenses" / "THIRD_PARTY_LICENSES.txt")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "licenses" / "THIRD_PARTY_LICENSES.txt")
        candidates.append(exe_dir / "_internal" / "licenses" / "THIRD_PARTY_LICENSES.txt")
    candidates.append(Path(__file__).resolve().parent.parent.parent / "licenses" / "THIRD_PARTY_LICENSES.txt")

    for p in candidates:
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace")
    return "Third-party notices: ExifTool (Artistic/GPL), FFmpeg (GPL/LGPL), PySide6 (LGPL v3), Pillow (HPND), pillow-heif (BSD/LGPL)."
