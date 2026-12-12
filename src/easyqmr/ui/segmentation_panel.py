"""Contextual segmentation effects and their options for Image Preparation."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from easyqmr.ui.brain_options import BrainOptions
from easyqmr.ui.icons import tool_icon


class SegmentationPanel(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("segmentationEditor")
        self.current_effect = None
        self.preview_active = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(10)
        header = QHBoxLayout()
        caption = QLabel("ACTIVE SEGMENT")
        caption.setObjectName("section")
        header.addWidget(caption)
        self.segment_label = QLabel("No segment selected")
        self.segment_label.setTextFormat(Qt.TextFormat.PlainText)
        header.addWidget(self.segment_label, 1)
        self.history_buttons = {}
        for name, shortcut in [("undo", "Ctrl+Z"), ("redo", "Ctrl+Shift+Z")]:
            button = QToolButton()
            button.setIcon(tool_icon(name))
            button.setIconSize(QSize(20, 20))
            button.setAccessibleName(name.title() + " segmentation edit")
            button.setToolTip(f"{name.title()} segmentation edit ({shortcut})")
            button.setShortcut(shortcut)
            button.clicked.connect(
                lambda checked=False, operation=name: controller.project_actions.edit_mask(
                    operation
                )
            )
            self.history_buttons[name] = button
            header.addWidget(button)
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(18)
        palette = QWidget()
        palette.setFixedWidth(294)
        palette_layout = QVBoxLayout(palette)
        palette_layout.setContentsMargins(0, 0, 0, 0)
        palette_layout.setSpacing(6)
        self.effect_group = QButtonGroup(self)
        self.effect_buttons = {}
        for heading, effects in [
            (
                "CREATE",
                [("threshold", "Threshold"), ("rectangle", "Rectangle"), ("brain", "Brainchop")],
            ),
            ("REFINE", [("dilate", "Dilate"), ("erode", "Erode"), ("fill holes", "Fill holes")]),
        ]:
            title = QLabel(heading)
            title.setObjectName("section")
            palette_layout.addWidget(title)
            row = QGridLayout()
            row.setSpacing(5)
            for index, (name, text) in enumerate(effects):
                button = QToolButton()
                button.setObjectName("segmentEffect")
                button.setText(text)
                button.setAccessibleName(text)
                button.setIcon(tool_icon(name))
                button.setIconSize(QSize(24, 24))
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                button.setCheckable(True)
                button.setFixedSize(94, 61)
                button.clicked.connect(
                    lambda checked=False, effect=name: self.select_effect(effect)
                )
                self.effect_group.addButton(button)
                self.effect_buttons[name] = button
                row.addWidget(button, 0, index)
            row.setColumnMinimumWidth(2, 94)
            palette_layout.addLayout(row)
        palette_layout.addStretch()
        body.addWidget(palette)
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setObjectName("segmentDivider")
        body.addWidget(divider)

        options = QVBoxLayout()
        options.setSpacing(8)
        self.effect_title = QLabel()
        self.effect_title.setObjectName("effectTitle")
        options.addWidget(self.effect_title)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.description.setObjectName("muted")
        options.addWidget(self.description)
        self.options = QStackedWidget()
        self.options.addWidget(QWidget())
        threshold_page = QWidget()
        bounds = QFormLayout(threshold_page)
        bounds.setContentsMargins(0, 0, 0, 0)
        self.threshold_lower = self._number(1)
        self.threshold_upper = self._number(1000)
        bounds.addRow("Lower intensity", self.threshold_lower)
        bounds.addRow("Upper intensity", self.threshold_upper)
        self.plane_combo = QComboBox()
        for text, axis in [("Plane K", 2), ("Plane J", 1), ("Plane I", 0)]:
            self.plane_combo.addItem(text, axis)
        bounds.addRow("Target plane", self.plane_combo)
        self.options.addWidget(threshold_page)
        self.brain_options = BrainOptions(controller)
        self.options.addWidget(self.brain_options)
        self.region_scope = QComboBox()
        self.region_scope.addItems(["Current slice", "All slices"])
        options.addWidget(self.options)
        self.scope_options = QWidget()
        scope_layout = QFormLayout(self.scope_options)
        scope_layout.setContentsMargins(0, 0, 0, 0)
        scope_layout.addRow("Slice extent", self.region_scope)
        options.addWidget(self.scope_options)
        options.addStretch()
        self.apply_button = QPushButton("Create segment")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self.apply)
        footer = QHBoxLayout()
        footer.addWidget(self.apply_button)
        self.preview_toggle = QCheckBox("Live preview")
        self.preview_toggle.setChecked(True)
        self.preview_toggle.setToolTip("Preview changes without saving or modifying a segment")
        footer.addWidget(self.preview_toggle)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setToolTip("Cancel the draft (Esc)")
        self.cancel_button.clicked.connect(controller.cancel_segmentation_preview)
        footer.addWidget(self.cancel_button)
        footer.addStretch()
        options.addLayout(footer)
        self.feedback = QLabel("Choose a tool to preview a new ROI.")
        self.feedback.setObjectName("muted")
        self.feedback.setWordWrap(True)
        options.addWidget(self.feedback)
        body.addLayout(options, 1)
        layout.addLayout(body, 1)
        self.select_effect("threshold", activate=False)
        for widget in (self.threshold_lower, self.threshold_upper):
            widget.valueChanged.connect(self.parameters_changed)
        self.plane_combo.currentIndexChanged.connect(self.parameters_changed)
        self.region_scope.currentIndexChanged.connect(self.parameters_changed)
        self.preview_toggle.toggled.connect(self.parameters_changed)

    @staticmethod
    def _number(value):
        widget = QDoubleSpinBox()
        widget.setRange(-1e12, 1e12)
        widget.setDecimals(3)
        widget.setValue(value)
        widget.setMaximumWidth(210)
        return widget

    def select_effect(self, name, *, activate=True):
        if activate and hasattr(self.controller, "preparation_actions"):
            self.controller.preparation_actions.clear_preview()
        self.current_effect = name
        self.effect_buttons[name].setChecked(True)
        titles = {
            "threshold": "Threshold",
            "rectangle": "Rectangle",
            "dilate": "Dilate",
            "erode": "Erode",
            "fill holes": "Fill holes",
            "brain": "Brainchop anatomical segmentation",
        }
        descriptions = {
            "threshold": "Use the displayed image to define a threshold ROI. "
            "The saved ROI applies to all images in this set.",
            "rectangle": "Draw a shared ROI on any image in the set. "
            "Slice extent controls spatial slices; the ROI applies to all images.",
            "dilate": "Expand the active segment by one voxel, respecting its slice extent.",
            "erode": "Shrink the active segment by one voxel, respecting its slice extent.",
            "fill holes": "Fill enclosed holes, respecting the segment's slice extent.",
            "brain": "Generate anatomical labels locally from a 3D T1-weighted MRI, "
            "then review and refine the saved segments.",
        }
        for key, button in self.effect_buttons.items():
            button.setToolTip(descriptions[key])
        self.effect_title.setText(titles[name])
        self.description.setText(descriptions[name])
        self.options.setCurrentIndex(2 if name == "brain" else 1 if name == "threshold" else 0)
        self.scope_options.setVisible(name in ("threshold", "rectangle"))
        self.preview_toggle.setVisible(name in ("threshold", "rectangle"))
        self.apply_button.setVisible(name not in ("rectangle", "brain"))
        self.apply_button.setText("Create segment" if name == "threshold" else "Apply to segment")
        if activate:
            self.preview_active = name != "brain"
            self.controller.set_interaction_mode("rectangle" if name == "rectangle" else "cursor")
            self.controller._update_controls()
            self.controller.render()

    def parameters_changed(self):
        self.preview_active = True
        if hasattr(self.controller, "project_actions"):
            self.controller.project_actions.rectangle_draft = None
            self.controller.render()

    def clear_rectangle(self):
        if self.current_effect == "rectangle":
            self.effect_group.setExclusive(False)
            self.effect_buttons["rectangle"].setChecked(False)
            self.effect_group.setExclusive(True)
            self.current_effect = None
            self.effect_title.setText("Choose a segmentation tool")
            self.description.setText(
                "Create a segment or select one in Prepared images and masks to refine it."
            )
            self.options.setCurrentIndex(0)
            self.scope_options.hide()
            self.preview_toggle.hide()
            self.apply_button.hide()

    def update_state(self, *, enabled, mask_id, editor, description):
        self.setEnabled(enabled)
        self.segment_label.setText(
            description.removeprefix("Region: ") if mask_id else "No segment selected"
        )
        for name in ("dilate", "erode", "fill holes"):
            self.effect_buttons[name].setEnabled(bool(mask_id))
        self.apply_button.setEnabled(self.current_effect == "threshold" or bool(mask_id))
        self.history_buttons["undo"].setEnabled(bool(editor.undo_states.get(mask_id)))
        self.history_buttons["redo"].setEnabled(bool(editor.redo_states.get(mask_id)))

    def apply(self):
        try:
            if self.current_effect == "threshold":
                self.controller.project_actions.create_threshold()
            elif self.current_effect in ("dilate", "erode", "fill holes"):
                self.controller.project_actions.edit_mask(self.current_effect)
        except ValueError as error:
            self.controller._show_error(str(error))
