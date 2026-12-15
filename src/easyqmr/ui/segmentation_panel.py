"""Contextual segmentation effects and their options for Image Preparation."""

import numpy as np
from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from easyqmr.application.segmentation import DRAW_TOOLS
from easyqmr.ui.icons import tool_icon
from easyqmr.ui.model_segmentation_options import ModelSegmentationOptions
from easyqmr.ui.preparation_tools import preparation_layout
from easyqmr.ui.threshold_slider import ThresholdSlider


class SegmentHeader(QWidget):
    def __init__(self, controller):
        super().__init__()
        header = QHBoxLayout(self)
        header.setContentsMargins(0, 0, 0, 0)
        self.segment_label = QLabel("No segment selected")
        self.segment_label.setObjectName("muted")
        self.segment_label.setTextFormat(Qt.TextFormat.PlainText)
        self.segment_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        header.addWidget(self.segment_label, 1)
        self.history_buttons = {}
        for name, shortcut in [("undo", "Ctrl+Z"), ("redo", "Ctrl+Shift+Z")]:
            button = QToolButton()
            button.setIcon(tool_icon(name))
            button.setIconSize(QSize(16, 16))
            button.setFixedSize(28, 28)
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

    def update_state(self, mask_id, editor, description):
        self.segment_label.setText(editor.project.get(mask_id).name if mask_id else "No segment")
        self.segment_label.setToolTip(description)
        self.history_buttons["undo"].setEnabled(bool(editor.undo_states.get(mask_id)))
        self.history_buttons["redo"].setEnabled(bool(editor.redo_states.get(mask_id)))


class SegmentationPanel(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.current_effect = None
        self.preview_active = False
        self.effect_group = QButtonGroup(self)
        self.tool_search, self.effect_buttons, options = preparation_layout(
            self,
            self.effect_group,
            (
                ("threshold", "Threshold"),
                ("rectangle", "Rectangle"),
                ("circle", "Circle"),
                ("freehand", "Freehand"),
                ("brain", "Brainchop"),
                ("total_segmentation", "TotalSegmentator"),
            ),
            self.select_effect,
        )
        self.segment_header = SegmentHeader(controller)
        options.addWidget(self.segment_header)
        self.effect_title = QLabel()
        self.effect_title.setObjectName("effectTitle")
        options.addWidget(self.effect_title)
        self.threshold_options = QWidget()
        bounds = QFormLayout(self.threshold_options)
        bounds.setContentsMargins(0, 0, 0, 0)
        bounds.setVerticalSpacing(4)
        self.threshold_lower = self._number(1)
        self.threshold_upper = self._number(1000)
        self.threshold_lower.setAccessibleName("Lower intensity threshold")
        self.threshold_upper.setAccessibleName("Upper intensity threshold")
        self.threshold_slider = ThresholdSlider(self.threshold_lower, self.threshold_upper)
        bounds.addRow(self.threshold_slider)
        bounds.addRow("Lower", self.threshold_lower)
        bounds.addRow("Upper", self.threshold_upper)
        options.addWidget(self.threshold_options)
        self.brain_options = ModelSegmentationOptions(controller)
        options.addWidget(self.brain_options)
        self.total_options = ModelSegmentationOptions(controller, total_segmentation=True)
        options.addWidget(self.total_options)
        self.region_scope = QComboBox()
        self.region_scope.addItem("All slices")
        for axis in (2, 1, 0):
            self.region_scope.addItem(f"Current slice · Plane {'IJK'[axis]}", axis)
        self.region_scope.setToolTip(
            "Apply across the volume or only to the current slice of the selected plane"
        )
        self.scope_options = QWidget()
        scope_layout = QFormLayout(self.scope_options)
        scope_layout.setContentsMargins(0, 0, 0, 0)
        scope_layout.addRow("Apply to", self.region_scope)
        options.addWidget(self.scope_options)
        self.effect_controls = QWidget()
        controls = QVBoxLayout(self.effect_controls)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(4)
        self.apply_button = QPushButton("Create segment")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self.apply)
        footer = QHBoxLayout()
        footer.addWidget(self.apply_button)
        self.preview_toggle = QCheckBox("Live preview")
        self.preview_toggle.setChecked(True)
        self.preview_toggle.setToolTip("Preview changes without saving or modifying a segment")
        controls.addWidget(self.preview_toggle)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setToolTip("Cancel the draft (Esc)")
        self.cancel_button.clicked.connect(controller.cancel_segmentation_preview)
        footer.addWidget(self.cancel_button)
        footer.addStretch()
        controls.addLayout(footer)
        self.feedback = QLabel()
        self.feedback.setObjectName("muted")
        self.feedback.setWordWrap(True)
        controls.addWidget(self.feedback)
        options.addWidget(self.effect_controls)
        options.addStretch()
        self.select_effect("threshold", activate=False)
        for widget in (self.threshold_lower, self.threshold_upper):
            widget.valueChanged.connect(self.parameters_changed)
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

    def set_threshold_domain(self, volume, *, reset=False):
        finite = volume[np.isfinite(volume)]
        if not finite.size:
            self.threshold_slider.set_domain(0, 0)
            return
        minimum, maximum = float(finite.min()), float(finite.max())
        if reset:
            lower = minimum
            if maximum > 0:
                positive = finite if minimum > 0 else finite[finite > 0]
                lower = float(np.percentile(positive, 5))
            with QSignalBlocker(self.threshold_lower), QSignalBlocker(self.threshold_upper):
                self.threshold_lower.setValue(lower)
                self.threshold_upper.setValue(maximum)
        self.threshold_slider.set_domain(minimum, maximum)

    def select_effect(self, name, *, activate=True):
        if activate and hasattr(self.controller, "preparation_actions"):
            self.controller.preparation_actions.clear_preview()
            self.controller.hide_mask()
        self.current_effect = name
        self.effect_buttons[name].setChecked(True)
        descriptions = {
            "threshold": "Use the displayed image to define a threshold ROI. "
            "The saved ROI applies to all images in this set.",
            "rectangle": "Draw in the selected plane, or in any plane for All slices. "
            "The saved ROI applies to all images in this set.",
            "circle": "Drag from the center to the edge of the circle in the selected plane.",
            "freehand": "Trace the boundary and release to close and fill the region.",
            "brain": "Generate anatomical labels locally from a 3D T1-weighted MRI, "
            "then review and refine the saved segments.",
            "total_segmentation": "Segment anatomical structures in the current MRI observation.",
        }
        for key, button in self.effect_buttons.items():
            button.setToolTip(descriptions[key])
        self.effect_title.setText(self.effect_buttons[name].text())
        self.effect_title.setToolTip(descriptions[name])
        self.threshold_options.setVisible(name == "threshold")
        self.brain_options.setVisible(name == "brain")
        self.total_options.setVisible(name == "total_segmentation")
        uses_scope = name == "threshold" or name in DRAW_TOOLS
        self.effect_controls.setVisible(uses_scope)
        self.scope_options.setVisible(uses_scope)
        self.preview_toggle.setVisible(uses_scope)
        self.cancel_button.setVisible(uses_scope)
        self.apply_button.setVisible(name == "threshold")
        if activate:
            self.preview_active = uses_scope
            self.controller.set_interaction_mode(name if name in DRAW_TOOLS else "cursor")
            self.controller._update_controls()
            self.controller.render()

    def parameters_changed(self):
        self.preview_active = True
        if hasattr(self.controller, "project_actions"):
            self.controller.clear_roi_draft()
            self.controller.hide_mask()
            self.controller.render()

    def clear_drawing(self):
        if self.current_effect in DRAW_TOOLS:
            self.effect_group.setExclusive(False)
            self.effect_buttons[self.current_effect].setChecked(False)
            self.effect_group.setExclusive(True)
            self.current_effect = None
            self.effect_title.setText("Choose a tool")
            self.effect_title.setToolTip("Choose a tool to create a segment.")
            self.scope_options.hide()
            self.preview_toggle.hide()
            self.cancel_button.hide()
            self.apply_button.hide()

    def update_state(self, *, enabled, mask_id, editor, description):
        self.setEnabled(enabled or self.controller._task_panel is self.total_options)
        self.segment_header.update_state(mask_id, editor, description)

    def apply(self):
        try:
            if self.current_effect == "threshold":
                self.controller.project_actions.create_threshold()
        except ValueError as error:
            self.controller._show_error(str(error))


class RefinementPanel(QWidget):
    EFFECTS = {
        "dilate": ("Dilate", "Expand the active segment by one voxel."),
        "erode": ("Erode", "Shrink the active segment by one voxel."),
        "fill holes": ("Fill holes", "Fill enclosed holes in the active segment."),
        "largest region": ("Largest region", "Keep only the largest connected region."),
    }

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.effect_group = QButtonGroup(self)
        self.tool_search, self.effect_buttons, options = preparation_layout(
            self,
            self.effect_group,
            [(name, title) for name, (title, _) in self.EFFECTS.items()],
            self.select_effect,
        )
        for name, button in self.effect_buttons.items():
            button.setToolTip(self.EFFECTS[name][1])
        self.segment_header = SegmentHeader(controller)
        options.addWidget(self.segment_header)
        self.effect_title = QLabel()
        self.effect_title.setObjectName("effectTitle")
        options.addWidget(self.effect_title)
        self.description = QLabel()
        self.description.setObjectName("muted")
        self.description.setWordWrap(True)
        options.addWidget(self.description)
        self.apply_button = QPushButton("Apply to segment")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self.apply)
        options.addWidget(self.apply_button, alignment=Qt.AlignmentFlag.AlignLeft)
        options.addStretch()
        self.select_effect("dilate")

    def select_effect(self, name):
        self.current_effect = name
        self.effect_buttons[name].setChecked(True)
        title, description = self.EFFECTS[name]
        self.effect_title.setText(title)
        self.description.setText(description)

    def update_state(self, *, enabled, mask_id, editor, description):
        self.setEnabled(enabled)
        self.segment_header.update_state(mask_id, editor, description)
        for button in self.effect_buttons.values():
            button.setEnabled(bool(mask_id))
        self.apply_button.setEnabled(bool(mask_id))
        if mask_id:
            self.description.setText(self.EFFECTS[self.current_effect][1])
        else:
            self.description.setText("Select a mask in Prepared images and masks.")

    def apply(self):
        try:
            self.controller.project_actions.edit_mask(self.current_effect)
        except ValueError as error:
            self.controller._show_error(str(error))
