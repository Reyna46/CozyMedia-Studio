"""Premium dark-mode QSS stylesheet with slate surfaces and teal accents."""

from __future__ import annotations

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0B1117;
    color: #E6EDF3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #E6EDF3;
    selection-background-color: #14B8A6;
    selection-color: #042F2E;
}

/* Panels & Cards */
QFrame#Card, QFrame#HeaderBar, QFrame#BottomBar {
    background-color: #111923;
    border: 1px solid #1E2B3A;
    border-radius: 12px;
}

QFrame#HeaderBar {
    border-radius: 0px;
    border-left: none;
    border-right: none;
    border-top: none;
    border-bottom: 1px solid #1E2B3A;
}

QFrame#BottomBar {
    border-radius: 0px;
    border-left: none;
    border-right: none;
    border-bottom: none;
    border-top: 1px solid #1E2B3A;
}

/* Labels */
QLabel#AppTitle {
    font-size: 19px;
    font-weight: 700;
    color: #F0FDF9;
    letter-spacing: 0.4px;
}

QLabel#AppSubtitle {
    font-size: 11px;
    color: #7D90A8;
}

QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: #E6EDF3;
}

QLabel#MutedLabel {
    color: #8B9BB0;
    font-size: 12px;
}

/* Buttons */
QPushButton {
    background-color: #1A2430;
    color: #E6EDF3;
    border: 1px solid #2A394C;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #223041;
    border-color: #3A506B;
}

QPushButton:pressed {
    background-color: #151E28;
}

QPushButton:disabled {
    background-color: #121A24;
    color: #526275;
    border-color: #1A2430;
}

QPushButton#PrimaryButton {
    background-color: #14B8A6;
    color: #042F2E;
    border: 1px solid #2DD4BF;
    font-weight: 700;
    padding: 9px 20px;
    font-size: 13px;
}

QPushButton#PrimaryButton:hover {
    background-color: #2DD4BF;
}

QPushButton#PrimaryButton:pressed {
    background-color: #0D9488;
}

QPushButton#PrimaryButton:disabled {
    background-color: #134E4A;
    color: #5EEAD4;
    border-color: #115E59;
}

QPushButton#DangerButton {
    background-color: #2A161A;
    color: #FCA5A5;
    border: 1px solid #7F1D1D;
    font-weight: 600;
    padding: 9px 16px;
}

QPushButton#DangerButton:hover {
    background-color: #7F1D1D;
    color: #FFFFFF;
}

QPushButton#ModeButton {
    background-color: #131C26;
    color: #8B9BB0;
    border: 1px solid #243242;
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton#ModeButton:checked {
    background-color: #0F2E2E;
    color: #2DD4BF;
    border: 1px solid #14B8A6;
}

QPushButton#SmallIconButton {
    background-color: #1A2430;
    color: #9BB0C9;
    border: 1px solid #263445;
    border-radius: 6px;
    padding: 4px 9px;
    font-size: 11px;
}

QPushButton#SmallIconButton:hover {
    background-color: #243344;
    color: #FFFFFF;
    border-color: #14B8A6;
}

/* Drop Zone */
QFrame#DropZone {
    background-color: #0F1721;
    border: 2px dashed #2A3B4F;
    border-radius: 12px;
}

QFrame#DropZone[dragActive="true"] {
    background-color: #0D2627;
    border: 2px dashed #2DD4BF;
}

/* Inputs & SpinBoxes */
QLineEdit, QSpinBox, QComboBox {
    background-color: #0F1721;
    color: #E6EDF3;
    border: 1px solid #263445;
    border-radius: 7px;
    padding: 6px 10px;
}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #14B8A6;
}

/* Lists, Tables, Trees */
QListWidget, QTableWidget, QTreeWidget {
    background-color: #0E151E;
    border: 1px solid #1E2B3A;
    border-radius: 10px;
    outline: none;
    alternate-background-color: #111A24;
}

QListWidget::item {
    border-bottom: 1px solid #182330;
    padding: 2px;
}

QListWidget::item:selected {
    background-color: #132A2E;
    border-left: 3px solid #14B8A6;
}

QHeaderView::section {
    background-color: #141E2B;
    color: #8B9BB0;
    padding: 6px 10px;
    border: none;
    border-bottom: 1px solid #1E2B3A;
    font-weight: 600;
    font-size: 12px;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #1E2B3A;
    border-radius: 10px;
    background-color: #0E151E;
    top: -1px;
}

QTabBar::tab {
    background-color: #111923;
    color: #8B9BB0;
    padding: 8px 14px;
    border: 1px solid #1E2B3A;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 4px;
    font-weight: 500;
}

QTabBar::tab:selected {
    background-color: #162230;
    color: #2DD4BF;
    border-color: #263445;
    font-weight: 600;
}

QTabBar::tab:hover:!selected {
    color: #E6EDF3;
}

/* Progress Bars */
QProgressBar {
    background-color: #17212E;
    border: none;
    border-radius: 4px;
    height: 7px;
    text-align: center;
    color: transparent;
}

QProgressBar::chunk {
    background-color: #14B8A6;
    border-radius: 4px;
}

/* Scrollbars */
QScrollBar:vertical {
    background: #0D141D;
    width: 10px;
    margin: 0px;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background: #263445;
    min-height: 28px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #3B506B;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #0D141D;
    height: 10px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal {
    background: #263445;
    min-width: 28px;
    border-radius: 5px;
}

/* Splitter */
QSplitter::handle {
    background-color: #1A2533;
    width: 2px;
}

QTextEdit {
    background-color: #0E151E;
    border: 1px solid #1E2B3A;
    border-radius: 8px;
    padding: 8px;
}
"""


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 0:
        return f"-{format_bytes(-num_bytes)}"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    for unit in ("KB", "MB", "GB", "TB"):
        num_bytes_f = num_bytes / 1024.0
        if num_bytes_f < 1024.0 or unit == "TB":
            return f"{num_bytes_f:.2f} {unit}"
        num_bytes = int(num_bytes_f)
    return f"{num_bytes} B"
