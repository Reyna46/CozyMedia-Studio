"""Cozy dual-theme system (Fireside Espresso Dark & Warm Cream Latte Light)."""

from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass
from PySide6.QtWidgets import QMainWindow


@dataclass(frozen=True)
class CozyPalette:
    name: str
    is_dark: bool
    bg: str                 # Main window warm background
    sidebar: str            # Left cozy navigation rail
    card: str               # Elevated card surface
    card_inner: str         # Inner row / well surface
    card_hover: str         # Row hover surface
    input_bg: str           # Inputs & dropdowns
    drop_bg: str            # Drop zone surface
    drop_hover: str
    drop_active_bg: str
    border: str             # Soft warm border
    border_strong: str      # Hover / active border
    hairline: str
    text: str               # Primary warm text
    text_muted: str         # Secondary warm taupe/oat text
    text_faint: str         # Hint text
    accent: str             # Primary terracotta / honey amber
    accent_2: str           # Secondary gradient stop (warm caramel)
    accent_soft_bg: str
    accent_soft_fg: str
    accent_soft_bd: str
    accent_text_on: str     # Text color on primary CTA
    sage_fg: str            # Verified / Clean / Done / MKV
    sage_bg: str
    sage_bd: str
    honey_fg: str           # Subtitles / Warnings / Info
    honey_bg: str
    honey_bd: str
    rose_fg: str            # Danger / Cancel / Sensitive GPS
    rose_bg: str
    rose_bd: str
    lav_fg: str             # MOV / Secondary accent
    lav_bg: str
    lav_bd: str
    sky_fg: str             # MP4 / Soft dusty slate-blue
    sky_bg: str
    sky_bd: str
    bar_bg: str
    scroll_bg: str
    scroll_handle: str


FIRESIDE_DARK = CozyPalette(
    name="Fireside Dark",
    is_dark=True,
    bg="#171311",
    sidebar="#120E0C",
    card="#211B17",
    card_inner="#27201B",
    card_hover="#2E2620",
    input_bg="#1A1512",
    drop_bg="#1D1714",
    drop_hover="#241D18",
    drop_active_bg="#2E2016",
    border="#352B24",
    border_strong="#4E3F35",
    hairline="#2D241E",
    text="#F6EDE4",
    text_muted="#B3A090",
    text_faint="#7E6E62",
    accent="#E38B54",
    accent_2="#D4A359",
    accent_soft_bg="#332117",
    accent_soft_fg="#F4B284",
    accent_soft_bd="#6B4229",
    accent_text_on="#1B120C",
    sage_fg="#8AC492",
    sage_bg="#1A2B1F",
    sage_bd="#34583D",
    honey_fg="#ECC072",
    honey_bg="#302616",
    honey_bd="#624D27",
    rose_fg="#EC8A8A",
    rose_bg="#331B1C",
    rose_bd="#6B3437",
    lav_fg="#C6A6E8",
    lav_bg="#261D30",
    lav_bd="#4F3B66",
    sky_fg="#8FB8D8",
    sky_bg="#192530",
    sky_bd="#314B61",
    bar_bg="#2D241E",
    scroll_bg="#181310",
    scroll_handle="#3E3229",
)

CREAM_LATTE = CozyPalette(
    name="Cream Latte",
    is_dark=False,
    bg="#F5EFE6",
    sidebar="#ECE2D3",
    card="#FFFBF5",
    card_inner="#F9F3EA",
    card_hover="#F3EADF",
    input_bg="#FFFFFF",
    drop_bg="#FAF4EB",
    drop_hover="#F4ECDF",
    drop_active_bg="#FBEBDC",
    border="#E2D5C3",
    border_strong="#CBB89E",
    hairline="#E8DDD0",
    text="#2C211A",
    text_muted="#756355",
    text_faint="#9E8C7D",
    accent="#C96D3B",
    accent_2="#D69244",
    accent_soft_bg="#FBECE1",
    accent_soft_fg="#A64F22",
    accent_soft_bd="#E5B796",
    accent_text_on="#FFFDF9",
    sage_fg="#3C7549",
    sage_bg="#E8F4EB",
    sage_bd="#B2D6BA",
    honey_fg="#9C6B18",
    honey_bg="#FBF2DF",
    honey_bd="#E3C78F",
    rose_fg="#B34444",
    rose_bg="#FCEBEB",
    rose_bd="#E5B1B1",
    lav_fg="#6F4C9E",
    lav_bg="#F2ECFA",
    lav_bd="#CFC0E6",
    sky_fg="#3A6B8F",
    sky_bg="#E8F2F9",
    sky_bd="#B4D0E5",
    bar_bg="#E8DDD0",
    scroll_bg="#EFE6D8",
    scroll_handle="#CBB89E",
)


def build_stylesheet(p: CozyPalette) -> str:
    return f"""
QMainWindow {{
    background-color: {p.bg};
    color: {p.text};
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 13px;
}}
QWidget {{
    color: {p.text};
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
}}
QFrame#Sidebar {{
    background-color: {p.sidebar};
    border-right: 1px solid {p.border};
}}
QFrame#Card {{
    background-color: {p.card};
    border: 1px solid {p.border};
    border-radius: 16px;
}}
QFrame#SoftWell {{
    background-color: {p.card_inner};
    border: 1px solid {p.border};
    border-radius: 12px;
}}
QFrame#Hairline {{
    background-color: {p.hairline};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QFrame#DropZone {{
    background-color: {p.drop_bg};
    border: 2px dashed {p.border_strong};
    border-radius: 16px;
}}
QFrame#DropZone:hover {{
    background-color: {p.drop_hover};
    border: 2px dashed {p.accent};
}}
QFrame#DropZone[dragActive="true"] {{
    background-color: {p.drop_active_bg};
    border: 2px dashed {p.accent};
}}
QFrame#RowCard {{
    background-color: {p.card_inner};
    border: 1px solid {p.border};
    border-radius: 12px;
}}
QFrame#RowCard:hover {{
    background-color: {p.card_hover};
    border: 1px solid {p.border_strong};
}}
QFrame#SegmentWrap {{
    background-color: {p.input_bg};
    border: 1px solid {p.border};
    border-radius: 11px;
}}
QPushButton {{
    background-color: {p.card_inner};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 6px 13px;
    font-weight: 600;
    font-size: 12px;
}}
QPushButton:hover {{
    background-color: {p.card_hover};
    border-color: {p.border_strong};
}}
QPushButton:disabled {{
    background-color: {p.bg};
    color: {p.text_faint};
    border-color: {p.hairline};
}}
QPushButton#NavBtn {{
    background-color: transparent;
    color: {p.text_muted};
    border: 1px solid transparent;
    border-radius: 11px;
    padding: 10px 13px;
    text-align: left;
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#NavBtn:hover {{
    background-color: {p.card_inner};
    color: {p.text};
}}
QPushButton#NavBtn:checked {{
    background-color: {p.accent_soft_bg};
    color: {p.accent_soft_fg};
    border: 1px solid {p.accent_soft_bd};
}}
QPushButton#SubtleBtn {{
    background-color: transparent;
    color: {p.text_muted};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 700;
}}
QPushButton#SubtleBtn:hover {{
    background-color: {p.card_hover};
    color: {p.text};
    border-color: {p.border_strong};
}}
QPushButton#AccentSoft {{
    background-color: {p.accent_soft_bg};
    color: {p.accent_soft_fg};
    border: 1px solid {p.accent_soft_bd};
    font-weight: 700;
    padding: 7px 15px;
}}
QPushButton#AccentSoft:hover {{
    border-color: {p.accent};
}}
QPushButton#Primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.accent}, stop:1 {p.accent_2});
    color: {p.accent_text_on};
    border: none;
    border-radius: 11px;
    font-weight: 800;
    font-size: 13px;
    padding: 10px 24px;
}}
QPushButton#Primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.accent_2}, stop:1 {p.accent});
}}
QPushButton#Primary:disabled {{
    background: {p.card_inner};
    color: {p.text_faint};
    border: 1px solid {p.border};
}}
QPushButton#SagePrimary {{
    background-color: {p.sage_fg};
    color: {p.accent_text_on};
    border: none;
    border-radius: 11px;
    font-weight: 800;
    font-size: 13px;
    padding: 10px 24px;
}}
QPushButton#SagePrimary:disabled {{
    background: {p.card_inner};
    color: {p.text_faint};
    border: 1px solid {p.border};
}}
QPushButton#Danger {{
    background-color: {p.rose_bg};
    color: {p.rose_fg};
    border: 1px solid {p.rose_bd};
    border-radius: 11px;
    font-weight: 700;
    padding: 10px 16px;
}}
QPushButton#Danger:hover {{
    background-color: {p.rose_fg};
    color: {p.accent_text_on};
}}
QPushButton#Danger:disabled {{
    background-color: {p.card_inner};
    color: {p.text_faint};
    border-color: {p.border};
}}
QPushButton#SegBtn {{
    background-color: transparent;
    color: {p.text_muted};
    border: none;
    border-radius: 8px;
    padding: 5px 13px;
    font-weight: 700;
    font-size: 12px;
}}
QPushButton#SegBtn:hover {{
    color: {p.text};
}}
QPushButton#SegBtn:checked {{
    background-color: {p.accent_soft_bg};
    color: {p.accent_soft_fg};
    border: 1px solid {p.accent_soft_bd};
}}
QPushButton#TogglePill {{
    background-color: {p.input_bg};
    color: {p.text_muted};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 5px 11px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#TogglePill:hover {{
    border-color: {p.border_strong};
    color: {p.text};
}}
QPushButton#TogglePill:checked {{
    background-color: {p.sage_bg};
    color: {p.sage_fg};
    border: 1px solid {p.sage_bd};
}}
QPushButton#RowAction {{
    background-color: {p.card};
    color: {p.text_muted};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 4px 9px;
    font-size: 11px;
    font-weight: 700;
}}
QPushButton#RowAction:hover {{
    border-color: {p.accent};
    color: {p.accent_soft_fg};
}}
QPushButton#RowRemove {{
    background-color: transparent;
    color: {p.text_faint};
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 2px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#RowRemove:hover {{
    background-color: {p.rose_bg};
    color: {p.rose_fg};
    border-color: {p.rose_bd};
}}
QComboBox {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QComboBox:hover {{
    border-color: {p.border_strong};
}}
QComboBox:disabled {{
    background-color: {p.bg};
    color: {p.text_faint};
    border-color: {p.hairline};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    border: none;
}}
QComboBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p.text_muted};
}}
QComboBox QAbstractItemView {{
    background-color: {p.card};
    color: {p.text};
    border: 1px solid {p.border_strong};
    selection-background-color: {p.accent_soft_bg};
    selection-color: {p.accent_soft_fg};
    outline: none;
    padding: 4px;
}}
QComboBox#RowFmtCombo {{
    background-color: {p.accent_soft_bg};
    color: {p.accent_soft_fg};
    border: 1px solid {p.accent_soft_bd};
    border-radius: 8px;
    padding: 3px 6px 3px 8px;
    font-size: 11px;
    font-weight: 800;
    min-width: 68px;
}}
QComboBox#RowFmtCombo:hover {{
    border-color: {p.accent};
}}
QComboBox#RowFmtCombo::drop-down {{
    width: 18px;
}}
QComboBox#RowFmtCombo::down-arrow {{
    border-top-color: {p.accent_soft_fg};
}}
QLineEdit, QDoubleSpinBox, QSpinBox {{
    background-color: {p.input_bg};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 6px 10px;
    font-size: 12px;
}}
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus {{
    border-color: {p.accent};
}}
QListWidget, QTextEdit {{
    background-color: transparent;
    border: none;
    outline: none;
}}
QListWidget::item {{
    background-color: transparent;
    border: none;
    padding: 0px;
    margin: 0px;
}}
QScrollArea, QScrollArea > QWidget > QWidget {{
    background-color: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: {p.scroll_bg};
    width: 9px;
    border-radius: 4px;
    margin: 2px 0px;
}}
QScrollBar::handle:vertical {{
    background: {p.scroll_handle};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.accent};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QProgressBar {{
    background-color: {p.bar_bg};
    border: none;
    border-radius: 4px;
    color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.accent}, stop:1 {p.accent_2});
    border-radius: 4px;
}}
QLabel#Muted {{
    color: {p.text_muted};
    background: transparent;
}}
QLabel#Faint {{
    color: {p.text_faint};
    background: transparent;
}}
QLabel#SectionTitle {{
    font-size: 14px;
    font-weight: 800;
    color: {p.text};
    background: transparent;
}}
QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 800;
    color: {p.text};
    background: transparent;
}}
"""


def set_win_titlebar_dark(window: QMainWindow, dark: bool) -> None:
    if os.name != "nt":
        return
    try:
        hwnd = int(window.winId())
        val = ctypes.c_int(1 if dark else 0)
        dwmapi = ctypes.windll.dwmapi
        res = dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass
