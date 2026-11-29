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
    bg, panel, raised, text, muted, border = ("#13171e", "#1b2029", "#252d39", "#e4e9f1", "#93a0b2", "#303947") if dark else ("#edf0f5", "#ffffff", "#e3e9f2", "#1d2939", "#65748a", "#cdd6e2")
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
        QLabel#Brand {{font-size: 21px; font-weight: 650; letter-spacing: 1px;}}
        QLabel#Eyebrow {{color: {muted}; font-size: 10px; letter-spacing: 2px;}}
        QLabel#Heading {{font-size: 22px; font-weight: 600;}}
        QLabel#Muted {{color: {muted};}}
        QLabel#Metric {{font-size: 28px; font-weight: 600; color: {accent};}}
        QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {{background: {panel}; border: 1px solid {border}; border-radius: 5px; padding: 6px; selection-background-color: {accent};}}
        QLineEdit:focus, QPlainTextEdit:focus {{border-color: {accent};}}
        QPushButton, QToolButton {{background: {raised}; border: 1px solid {border}; border-radius: 5px; padding: 7px 11px;}}
        QPushButton:hover, QToolButton:hover {{border-color: {accent};}}
        QPushButton:disabled {{color: {muted};}}
        QPushButton#Primary {{background: {accent}; color: #111c2b; border-color: {accent}; font-weight: 600;}}
        QPushButton:checked, QToolButton:checked {{border-color: {accent}; color: {accent};}}
        QTabBar::tab {{padding: 13px 16px; color: {muted}; border-bottom: 2px solid transparent;}}
        QTabBar::tab:selected {{color: {text}; border-bottom: 2px solid {accent};}}
        QTabWidget::pane {{border: 0;}}
        QTreeView, QListView, QTableView {{background: {panel}; border: 0; outline: none; selection-background-color: {raised}; alternate-background-color: {bg};}}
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
        QStatusBar {{background: {panel}; color: {muted}; border-top: 1px solid {border};}}
        QScrollBar:vertical {{background: transparent; width: 9px; margin: 0;}}
        QScrollBar::handle:vertical {{background: {border}; border-radius: 4px; min-height: 24px;}}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height: 0;}}
        QMenu {{background: {panel}; border: 1px solid {border}; padding: 5px;}}
        QMenu::item {{padding: 8px 25px;}}
        QMenu::item:selected {{background: {raised};}}
        QToolTip {{background: {raised}; color: {text}; border: 1px solid {border}; padding: 6px;}}
    ''')
