"""Neutral dark workstation palette, shared by Qt controls and dialogs."""

import os
from pathlib import Path

from PySide6.QtCore import QLocale
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette


def configure_theme(app):
    QLocale.setDefault(QLocale("en_US"))
    # Explicit loading also works when the Windows font service is unavailable.
    font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"
    if font.is_file():
        QFontDatabase.addApplicationFont(str(font))
        app.setFont(QFont("Segoe UI", 10))
    app.setStyle("Fusion")
    palette = QPalette()
    colors = {
        QPalette.ColorRole.Window: "#202226",
        QPalette.ColorRole.WindowText: "#dfe3e8",
        QPalette.ColorRole.Base: "#181a1d",
        QPalette.ColorRole.AlternateBase: "#25282c",
        QPalette.ColorRole.Text: "#dfe3e8",
        QPalette.ColorRole.Button: "#2c3035",
        QPalette.ColorRole.ButtonText: "#dfe3e8",
        QPalette.ColorRole.Highlight: "#366f6b",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#34383e",
        QPalette.ColorRole.ToolTipText: "#f0f2f4",
    }
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)


STYLESHEET = """
QMainWindow, QWidget { color: #dfe3e8; font-size: 12px; }
QMainWindow, QWidget#workspace { background: #202226; }
QLabel#muted { color: #a0a8b2; }
QLabel#section { color: #aeb6c0; font-size: 11px; font-weight: 600; }
QLabel#plotTitle { color: #dfe3e8; font-size: 12px; }
QLabel#observedLegend { color: #e2b277; padding-left: 12px; }
QLabel#fittedLegend { color: #5ec7b8; padding-left: 12px; }
QDockWidget { font-size: 12px; font-weight: 600; }
QDockWidget::title { background: #2a2d32; padding: 7px 10px; }
QDockWidget::close-button, QDockWidget::float-button { padding: 3px; }
QDockWidget[workflowSidebar="true"]::title { border: 3px solid #90aac5; border-bottom: none; }
QFrame#sidebarContent {
    background: #24272b; border: 3px solid #90aac5; border-top: none;
}
QDockWidget#acquisitionDock::title { background: #2b3744; }
QDockWidget#preparedDock::title { background: #2b3a31; }
QDockWidget#preparedDock::title, QDockWidget#preparedDock > QFrame#sidebarContent {
    border-color: #a4c4ae;
}
QDockWidget#mapsDock::title { background: #372f41; }
QDockWidget#mapsDock::title, QDockWidget#mapsDock > QFrame#sidebarContent {
    border-color: #b9a6d1;
}
QDockWidget#resultsDock::title { background: #3b312a; }
QDockWidget#resultsDock::title, QDockWidget#resultsDock > QFrame#sidebarContent {
    border-color: #c9af97;
}
QPushButton, QToolButton {
    background: #30343a; border: 1px solid #41464e; border-radius: 3px;
    padding: 6px 10px; font-weight: 500;
}
QPushButton:hover, QToolButton:hover { background: #3a3f46; border-color: #74818e; }
QPushButton:focus, QToolButton:focus { border-color: #69c7bc; }
QPushButton:checked, QToolButton:checked { background: #304d4c; border-color: #5caaa1; }
QPushButton#primary { background: #376c65; border-color: #508c83; color: #f1f6f5; }
QPushButton#primary:hover { background: #417f76; }
QPushButton:disabled, QToolButton:disabled {
    background: #282b30; color: #737b85; border-color: #34383e;
}
QToolButton#projectImport {
    background: #2a3036; border: 1px solid #424b55; border-radius: 5px; padding: 4px 3px;
}
QToolButton#projectImport[opensProject="true"] { background: #303e4d; border-color: #576c82; }
QToolButton#projectImport:hover { background: #394755; border-color: #90aac5; }
QToolButton#projectImport:focus { border-color: #90aac5; }
QToolButton#projectImport:pressed { background: #263341; }
QToolButton#projectImport:disabled {
    background: #282b30; color: #737b85; border-color: #34383e;
}
QPushButton#projectAction { text-align: left; }
QFrame#projectDivider { color: #41464e; }
QWidget#preparationTools { background: #23262a; }
QToolButton#imageTool { background: transparent; border: 1px solid transparent; padding: 4px; }
QToolButton#imageTool:hover { background: #353d43; border-color: #53616c; }
QToolButton#imageTool:checked { background: #2b4947; border-color: #69c7bc; }
QToolButton#segmentEffect {
    background: #292d32; border-color: #3d444b; padding: 4px 6px; text-align: left;
}
QToolButton#segmentEffect:hover { background: #353d43; border-color: #7b929b; }
QToolButton#segmentEffect:checked { background: #2b4947; border-color: #69c7bc; color: #d7f4ed; }
QToolButton#segmentEffect:disabled { background: #25282c; color: #68717b; border-color: #30363c; }
QLabel#effectTitle { font-size: 15px; font-weight: 600; color: #e2e8ed; }
QLabel#acquisitionError { color: #edb685; }
QFrame#preparationDivider { color: #3d444b; }
QDoubleSpinBox, QComboBox, QLineEdit {
    background: #1c1f23; border: 1px solid #41464e; border-radius: 3px;
    padding: 5px; min-height: 18px;
}
QWidget#preparationTools QDoubleSpinBox, QWidget#preparationTools QComboBox,
QWidget#preparationTools QLineEdit { padding: 3px 5px; }
QDoubleSpinBox:focus, QComboBox:focus, QLineEdit:focus { border-color: #69c7bc; }
QDoubleSpinBox:disabled, QComboBox:disabled { color: #737b85; background: #282b30; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 15px; height: 15px; }
QScrollArea { border: none; background: #24272b; }
QTabWidget::pane { border: none; background: #24272b; }
QTabBar::tab { background: #24272b; color: #a7b0bb; padding: 8px 12px; }
QTabBar::tab:selected { color: #e5eeed; background: #30363a; border-bottom: 2px solid #69c7bc; }
QTabBar::tab:hover { background: #30343a; }
QPlainTextEdit { background: #191b1f; color: #c8d0da; border: none; padding: 10px; }
QProgressBar { border: none; background: #353a40; min-height: 4px; max-height: 4px; }
QProgressBar::chunk { background: #69c7bc; }
QStatusBar { background: #25282c; color: #a0a8b2; border-top: 1px solid #363a40; }
QSlider::groove:horizontal { height: 3px; background: #454c54; }
QSlider::handle:horizontal { background: #92b9b4; width: 10px; margin: -4px 0; border-radius: 4px; }
QSplitter::handle { background: #363a40; }
QSplitter#imageSplitter, QSplitter#sliceColumn { background: #000000; }
QSplitter#imageSplitter::handle, QSplitter#sliceColumn::handle { background: #000000; }
QSplitter#imageSplitter::handle:hover, QSplitter#sliceColumn::handle:hover { background: #41464e; }
QFrame#viewport { background: #000000; border: none; }
QFrame#viewport QLabel { background: transparent; }
QLabel#viewportTitle { color: #d9e0e7; padding: 2px 4px; font-weight: 500; }
QLabel#viewportSlice { color: #99a4b1; font-size: 11px; }
QLabel#scaleLabel { color: #99a4b1; padding: 2px 6px; font-size: 10px; }
QLabel#imageCoordinates { background: #000000; color: #99a4b1; }
QComboBox#planeSelector { background: #000000; border: none; padding: 2px; min-height: 16px; }
QComboBox#planeSelector:hover { background: #1c1f23; }
QMenuBar {
    background: #282c31; color: #dfe3e8; border-bottom: 1px solid #444d58;
    padding: 0 6px; spacing: 3px;
}
QMenuBar::item { padding: 4px 11px; margin: 2px 0; border-radius: 4px; background: transparent; }
QMenuBar::item:selected { background: #373f48; }
QMenuBar::item:pressed { background: #414c58; }
QMenu { background: #25282c; color: #dfe3e8; }
QMenu::item:selected { background: #3a434b; }
QToolTip { background: #34383e; color: #f0f2f4; border: 1px solid #525963; padding: 5px; }
"""
