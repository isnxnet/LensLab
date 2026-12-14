from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication


def apply_theme(app: QApplication, theme: str = "dark", accent: str = "#66a6ff"):
    # The Qt offscreen platform on Windows does not enumerate native fonts.
    # Register existing system fonts for readable headless tests and screenshots.
    if not QFontDatabase.families():
        font_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for filename in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "seguisym.ttf"):
            if (font_dir / filename).exists():
                QFontDatabase.addApplicationFont(str(font_dir / filename))
    app.setFont(QFont("Segoe UI", 10))
    dark = theme == "dark"
    bg, panel, raised, text, muted, border = ("#10141b", "#181f29", "#232f3d", "#eaf0f7", "#a4b6c9", "#314051") if dark else ("#eef2f6", "#ffffff", "#e0eaf4", "#1a2a3e", "#526780", "#c6d3e0")
    palette = QPalette()
    for role, color in ((QPalette.ColorRole.Window, bg), (QPalette.ColorRole.WindowText, text), (QPalette.ColorRole.Base, panel),
                        (QPalette.ColorRole.AlternateBase, raised), (QPalette.ColorRole.Text, text), (QPalette.ColorRole.Button, raised),
                        (QPalette.ColorRole.ButtonText, text), (QPalette.ColorRole.Highlight, accent), (QPalette.ColorRole.HighlightedText, "#101a28"),
                        (QPalette.ColorRole.ToolTipBase, raised), (QPalette.ColorRole.ToolTipText, text), (QPalette.ColorRole.PlaceholderText, muted)):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyle("Fusion")
    app.setStyleSheet(f'''
        QWidget {{font-family: "Segoe UI", "Inter", "DejaVu Sans"; font-size: 12px; color: {text};}}
        QMainWindow, QDialog {{background: {bg};}}
        QFrame#TopBar {{background: {panel}; border-bottom: 1px solid {border};}}
        QMenuBar {{background:{panel}; color:{muted}; padding:2px;}}
        QMenuBar::item:selected {{background:{raised}; color:{text};}}
        QFrame#Panel {{background:{panel}; border:1px solid {border}; border-radius:8px;}}
        QLabel#Brand {{font-size: 20px; font-weight: 700; letter-spacing: -0.5px; padding-right:12px;}}
        QLabel#Eyebrow {{color: {muted}; font-size: 11px; font-weight:600; letter-spacing: 1px;}}
        QLabel#Heading {{font-size: 23px; font-weight: 600; letter-spacing:-0.4px;}}
        QLabel#Muted {{color: {muted};}}
        QLabel#Metric {{font-size: 28px; font-weight: 600; color: {accent};}}
        QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {{background: {panel}; border: 1px solid {border}; border-radius: 5px; padding: 6px; selection-background-color: {accent};}}
        QLineEdit:focus, QPlainTextEdit:focus {{border-color: {accent};}}
        QPushButton, QToolButton {{background: {raised}; border: 1px solid {border}; border-radius: 5px; padding: 7px 11px;}}
        QPushButton:hover, QToolButton:hover {{border-color: {accent};}}
        QPushButton:disabled {{color: {muted};}}
        QPushButton#Primary {{background: {accent}; color: #111c2b; border-color: {accent}; font-weight: 600;}}
        QPushButton:checked, QToolButton:checked {{border-color: {accent}; color: {accent};}}
        QTabBar::tab {{padding: 9px 12px; color: {muted}; border-bottom: 2px solid transparent;}}
        QTabBar#Navigation::tab {{padding: 16px 10px; font-size:13px; font-weight:600;}}
        QTabBar::tab:hover {{color:{text}; background:{raised};}}
        QTabBar::tab:selected {{color: {text}; background:{raised}; border-bottom: 2px solid {accent};}}
        QTabBar#Navigation::tab:selected {{color: {text}; background:{raised}; border-bottom: 2px solid {accent};}}
        QComboBox:hover, QSpinBox:focus, QDoubleSpinBox:focus {{border-color:{accent};}}
        QCheckBox {{spacing:7px; padding:2px;}}
        QTableView {{gridline-color:{border}; selection-color:{text};}}
        QTabWidget::pane {{border: 0;}}
        QTreeView, QListView, QTableView {{background: {panel}; border: 0; outline: none; selection-background-color: {raised}; selection-color:{text}; alternate-background-color: {bg};}}
        QListWidget::item {{padding:7px;}}
        QListWidget::item:selected {{color:{text};border-left:2px solid {accent};background:{raised};}}
        QTableView::item {{padding-left:5px;padding-right:6px;}}
        QLabel#Readout {{font-size:20px; font-weight:600; color:{accent};}}
        QTreeView::item {{padding: 6px 2px;}}
        QTreeView::item:selected {{background: {raised}; color: {accent};}}
        QHeaderView::section {{background: {panel}; color: {muted}; border: 0; border-bottom: 1px solid {border}; padding: 8px;}}
        QScrollArea {{border: 0; background: transparent;}}
        QGroupBox {{border: 1px solid {border}; border-radius: 6px; margin-top: 15px; padding: 12px;}}
        QGroupBox::title {{subcontrol-origin: margin; left: 10px; color: {muted};}}
        QSplitter::handle {{background: {bg}; width: 5px; height: 5px;}}
        QSlider::groove:horizontal {{height: 4px; border-radius: 2px; background: {border};}}
        QSlider::handle:horizontal {{width: 12px; margin: -5px 0; background: {accent}; border-radius: 6px;}}
        QSlider::sub-page:horizontal {{background: {accent}; border-radius: 2px;}}
        QProgressBar {{border: 0; background: {raised}; border-radius: 3px; text-align: center; min-height: 8px;}}
        QProgressBar::chunk {{background: {accent}; border-radius: 3px;}}
        QStatusBar {{background: {panel}; color: {muted}; border-top: 1px solid {border}; padding:3px 8px;}}
        QStatusBar::item {{border:none;}}
        QScrollBar:vertical {{background: transparent; width: 9px; margin: 0;}}
        QScrollBar::handle:vertical {{background: {border}; border-radius: 4px; min-height: 24px;}}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height: 0;}}
        QMenu {{background: {panel}; border: 1px solid {border}; padding: 5px;}}
        QMenu::item {{padding: 8px 25px;}}
        QMenu::item:selected {{background: {raised};}}
        QToolTip {{background: {raised}; color: {text}; border: 1px solid {border}; padding: 6px;}}
    ''')
