"""Shared tool search and options layout for the preparation tabs."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from easyqmr.ui.icons import tool_icon


def preparation_layout(panel, group, tools, select):
    panel.setObjectName("preparationTools")
    layout = QHBoxLayout(panel)
    layout.setContentsMargins(10, 8, 10, 8)
    layout.setSpacing(10)
    palette = QWidget()
    palette.setFixedWidth(130)
    layout.addWidget(palette)
    choices = QVBoxLayout(palette)
    choices.setContentsMargins(0, 0, 0, 0)
    choices.setSpacing(4)
    search = QLineEdit()
    search.setPlaceholderText("Search tools…")
    search.setAccessibleName("Search tools")
    search.setClearButtonEnabled(True)
    choices.addWidget(search)
    buttons = {}
    for name, title in tools:
        button = QToolButton()
        button.setObjectName("segmentEffect")
        button.setText(title)
        button.setAccessibleName(title)
        button.setIcon(tool_icon(name))
        button.setIconSize(QSize(16, 16))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setCheckable(True)
        button.clicked.connect(lambda checked=False, name=name: select(name))
        group.addButton(button)
        buttons[name] = button
        choices.addWidget(button)
    empty = QLabel("No matching tools")
    empty.setObjectName("muted")
    choices.addWidget(empty)
    empty.hide()
    choices.addStretch()

    def filter_tools(text):
        query = text.strip().casefold()
        matched = False
        for button in buttons.values():
            visible = query in button.text().casefold()
            button.setVisible(visible)
            matched |= visible
        empty.setVisible(not matched)

    search.textChanged.connect(filter_tools)
    divider = QFrame()
    divider.setFrameShape(QFrame.Shape.VLine)
    divider.setObjectName("preparationDivider")
    layout.addWidget(divider)
    details = QWidget()
    details.setMaximumWidth(600)
    options = QVBoxLayout(details)
    options.setContentsMargins(0, 0, 0, 0)
    options.setSpacing(4)
    layout.addWidget(details, 1)
    layout.addStretch()
    return search, buttons, options
