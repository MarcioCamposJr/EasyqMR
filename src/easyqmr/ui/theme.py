"""Shared desktop colors, spacing and accessible control states."""

from pathlib import Path

from matplotlib import get_data_path
from PySide6.QtGui import QFontDatabase


def configure_theme(app):
    # A bundled font also works on systems without a configured desktop font service.
    fonts = Path(get_data_path()) / "fonts" / "ttf"
    for filename in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSansMono.ttf"):
        QFontDatabase.addApplicationFont(str(fonts / filename))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)


STYLESHEET = """
QMainWindow, QWidget {
    background: #eef2f5;
    color: #183047;
    font-family: 'DejaVu Sans';
    font-size: 13px;
}
QFrame#header { background: #ffffff; border-bottom: 1px solid #dce4eb; }
QFrame#header QLabel { background: transparent; }
QLabel#brand { font-size: 26px; font-weight: 700; letter-spacing: -1px; }
QLabel#subtitle { color: #718397; font-size: 12px; }
QLabel#badge {
    background: #e7f5f2;
    color: #157464;
    border-radius: 5px;
    padding: 6px 12px;
    font-weight: 600;
}
QFrame#panel { background: white; border: 1px solid #dce4eb; border-radius: 8px; }
QFrame#panel QLabel, QFrame#panel QCheckBox { background: transparent; }
QLabel#section { color: #718397; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
QLabel#muted { color: #718397; }
QLabel#metric { font-size: 24px; font-weight: 700; }
QPushButton {
    background: white;
    border: 1px solid #d0dce5;
    border-radius: 5px;
    padding: 9px 14px;
    font-weight: 600;
}
QPushButton:hover { border-color: #198e80; background: #edf8f6; }
QPushButton:pressed { background: #d9eee9; }
QPushButton#primary { background: #147d70; color: white; border-color: #147d70; }
QPushButton#primary:hover { background: #116b60; }
QPushButton:disabled { background: #e9eef2; color: #8a9baa; border-color: #dce4eb; }
QDoubleSpinBox, QComboBox, QLineEdit {
    background: white;
    border: 1px solid #cedbe5;
    border-radius: 4px;
    padding: 6px;
    min-height: 20px;
}
QDoubleSpinBox:focus, QComboBox:focus, QLineEdit:focus { border: 1px solid #147d70; }
QDoubleSpinBox:disabled, QComboBox:disabled { background: #f1f4f6; color: #8a9baa; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QTabWidget::pane { border: 1px solid #dce4eb; border-radius: 6px; background: white; }
QTabBar::tab { background: #e5ebf0; padding: 8px 16px; margin-right: 3px; }
QTabBar::tab:selected { background: white; color: #147d70; font-weight: 600; }
QPlainTextEdit {
    background: white;
    border: none;
    padding: 12px;
    font-family: 'DejaVu Sans Mono';
    font-size: 12px;
}
QProgressBar {
    border: none;
    border-radius: 3px;
    background: #dce7ed;
    text-align: center;
    min-height: 7px;
}
QProgressBar::chunk { background: #198e80; border-radius: 3px; }
QStatusBar { background: white; color: #64798d; border-top: 1px solid #dce4eb; }
QSlider::groove:horizontal { height: 4px; background: #d3dee7; border-radius: 2px; }
QSlider::handle:horizontal { background: #147d70; width: 14px; margin: -5px 0; border-radius: 7px; }
QToolTip { background: #183047; color: white; border: none; padding: 6px; }
"""
