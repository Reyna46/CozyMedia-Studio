"""PySide6 application bootstrap for MetaClean."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from metaclean.ui.main_window import MainWindow
from metaclean.ui.theme import DARK_STYLESHEET
from metaclean.version import APP_NAME, APP_ORG, APP_VERSION


def _find_icon() -> Path | None:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icons" / "metaclean.ico")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "assets" / "icons" / "metaclean.ico")
        candidates.append(exe_dir / "_internal" / "assets" / "icons" / "metaclean.ico")
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / "icons" / "metaclean.ico")
    for p in candidates:
        if p.is_file():
            return p
    return None


def run_app(argv: list[str] | None = None) -> int:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_ORG)
    app.setStyleSheet(DARK_STYLESHEET)

    icon_path = _find_icon()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    if icon_path is not None:
        window.setWindowIcon(QIcon(str(icon_path)))
    window.show()
    return app.exec()
