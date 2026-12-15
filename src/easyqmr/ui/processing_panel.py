"""Contextual processing tools and review controls below the acquisition views."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from easyqmr.application.project import ObjectKind
from easyqmr.ui.model_segmentation_options import ModelSegmentationOptions
from easyqmr.ui.preparation_tools import preparation_layout


class ProcessingPanel(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self._datasets = []
        self._signature = None
        self.tools = QButtonGroup(self)
        self.tool_search, self.tool_buttons, layout = preparation_layout(
            self,
            self.tools,
            (("alignment", "Alignment"), ("brain", "Brain extraction")),
            self.select_tool,
        )
        self.tool_buttons["alignment"].setToolTip("Register or resample images to a reference grid")
        self.tool_buttons["brain"].setToolTip("Create an editable Brainchop MindGrab mask")
        self.pages = QStackedWidget()
        self.alignment_page = QWidget()
        page = QVBoxLayout(self.alignment_page)
        page.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Alignment")
        title.setObjectName("effectTitle")
        page.addWidget(title)

        self.alignment_setup = QWidget()
        setup = QVBoxLayout(self.alignment_setup)
        setup.setContentsMargins(0, 0, 0, 0)
        inputs = QFormLayout()
        self.reference_combo = QComboBox()
        self.reference_combo.setMinimumContentsLength(10)
        self.reference_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        inputs.addRow("Reference", self.reference_combo)
        self.moving_button = QPushButton("Choose images…")
        inputs.addRow("Moving", self.moving_button)
        moving_dialog, moving_layout = self._dialog("Moving images")
        self.moving_button.clicked.connect(moving_dialog.open)
        self.moving_list = QListWidget()
        self.moving_list.setMinimumWidth(260)
        moving_layout.addWidget(self.moving_list)
        self.selection_button = QPushButton("Use selected images")
        self.selection_button.clicked.connect(self.use_selection)
        moving_layout.addWidget(self.selection_button)
        self.method_combo = QComboBox()
        self.method_combo.addItem("Rigid registration", "rigid")
        self.method_combo.addItem("Resample only", "resample")
        self.method_combo.setToolTip(
            "Rigid registration estimates alignment from anatomy and then resamples. "
            "Resample only uses the existing header coordinates without estimating alignment. "
            "Each transform applies to all observations of the moving image."
        )
        inputs.addRow("Operation", self.method_combo)
        setup.addLayout(inputs)
        settings_dialog, settings_layout = self._dialog("Alignment settings")
        settings = QFormLayout()
        self.interpolation_combo = QComboBox()
        self.interpolation_combo.addItem("Linear", "linear")
        self.interpolation_combo.addItem("Nearest neighbor", "nearest")
        settings.addRow("Interpolation", self.interpolation_combo)
        self.observations_widget = QWidget()
        observations = QHBoxLayout(self.observations_widget)
        observations.setContentsMargins(0, 0, 0, 0)
        self.reference_observation = QSpinBox()
        self.moving_observation = QSpinBox()
        for label, spin in (
            ("Reference", self.reference_observation),
            ("Moving", self.moving_observation),
        ):
            spin.setMinimum(1)
            observations.addWidget(QLabel(label))
            observations.addWidget(spin)
        settings.addRow("Observations", self.observations_widget)
        self.observations_label = settings.labelForField(self.observations_widget)
        self.iterations_spin = QSpinBox()
        self.iterations_spin.setRange(1, 1000)
        self.iterations_spin.setValue(150)
        settings.addRow("Iterations / level", self.iterations_spin)
        settings_layout.addLayout(settings)
        settings_button = QPushButton("Settings…")
        settings_button.clicked.connect(settings_dialog.open)
        self.preview_button = QPushButton("Preview")
        self.preview_button.setObjectName("primary")
        self.preview_button.clicked.connect(
            lambda: controller.preparation_actions.preview_alignment()
        )
        setup_buttons = QHBoxLayout()
        setup_buttons.addWidget(settings_button)
        setup_buttons.addWidget(self.preview_button)
        setup_buttons.addStretch()
        setup.addLayout(setup_buttons)
        page.addWidget(self.alignment_setup)

        self.comparison_controls = QWidget()
        review = QVBoxLayout(self.comparison_controls)
        review.setContentsMargins(0, 0, 0, 0)
        review.setSpacing(4)
        comparison = QFormLayout()
        comparison.setVerticalSpacing(4)
        self.preview_combo = QComboBox()
        self.preview_combo.setMinimumContentsLength(10)
        self.preview_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        comparison.addRow("Image", self.preview_combo)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Blend", "Checkerboard", "Reference", "Prepared image"])
        comparison.addRow("View", self.mode_combo)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(50)
        self.opacity_slider.setMaximumWidth(140)
        self.opacity_slider.setToolTip("Prepared image opacity")
        comparison.addRow("Opacity", self.opacity_slider)
        self.name_edit = QLineEdit("Aligned images")
        comparison.addRow("Image set name", self.name_edit)
        comparison.setRowVisible(self.name_edit, False)
        review.addLayout(comparison)
        self.create_set = QCheckBox("Create image set")
        self.create_set.setToolTip("The reference and prepared images will share ROIs")
        self.create_set.toggled.connect(
            lambda checked: comparison.setRowVisible(self.name_edit, checked)
        )
        review.addWidget(self.create_set)
        self.review_check = QCheckBox("Reviewed all planes")
        self.review_check.setToolTip("Review all three planes for every image before saving")
        review.addWidget(self.review_check)
        save_row = QHBoxLayout()
        self.save_button = QPushButton("Apply alignment")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(lambda: controller.preparation_actions.save_alignment())
        save_row.addWidget(self.save_button)
        self.discard_button = QPushButton("Discard")
        self.discard_button.clicked.connect(lambda: controller.preparation_actions.clear_preview())
        save_row.addWidget(self.discard_button)
        save_row.addStretch()
        review.addLayout(save_row)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setObjectName("muted")
        review.addWidget(self.feedback)
        page.addWidget(self.comparison_controls)
        self.comparison_controls.hide()
        page.addStretch()
        self.pages.addWidget(self.alignment_page)
        self.brain_options = ModelSegmentationOptions(controller, extraction=True)
        self.pages.addWidget(self.brain_options)
        layout.addWidget(self.pages, 1)
        self.tool_buttons["alignment"].setChecked(True)
        self.reference_combo.currentIndexChanged.connect(self.reference_changed)
        self.moving_list.itemChanged.connect(self.parameters_changed)
        for combo in (self.method_combo, self.interpolation_combo):
            combo.currentIndexChanged.connect(self.parameters_changed)
        for spin in (self.reference_observation, self.moving_observation, self.iterations_spin):
            spin.valueChanged.connect(self.parameters_changed)
        for combo in (self.preview_combo, self.mode_combo):
            combo.currentIndexChanged.connect(lambda: controller.render())
        self.opacity_slider.valueChanged.connect(lambda: controller.render())
        self.review_check.toggled.connect(lambda: controller._update_controls())

    def _dialog(self, title):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        content = QVBoxLayout()
        layout.addLayout(content)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return dialog, content

    def select_tool(self, tool):
        self.controller.cancel_segmentation_preview()
        self.pages.setCurrentWidget(
            self.alignment_page if tool == "alignment" else self.brain_options
        )
        self.tool_buttons[tool].setChecked(True)
        self.controller._update_controls()

    def moving_ids(self):
        return [
            self.moving_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.moving_list.count())
            if self.moving_list.item(i).checkState() == Qt.CheckState.Checked
        ]

    def sync(self, project, active_id):
        signature = (
            id(project),
            tuple(
                (node.id, node.revision, node.name) for node in project.items(ObjectKind.DATASET)
            ),
        )
        if signature == self._signature:
            return
        previous_project = self._signature[0] if self._signature else None
        checked = set(self.moving_ids()) if previous_project == id(project) else set()
        current = self.reference_combo.currentData() if previous_project == id(project) else None
        self._signature = signature
        self._datasets = project.items(ObjectKind.DATASET)
        with QSignalBlocker(self.reference_combo):
            self.reference_combo.clear()
            for node in self._datasets:
                self.reference_combo.addItem(node.name, node.id)
            index = self.reference_combo.findData(current or active_id)
            self.reference_combo.setCurrentIndex(max(0, index))
        self._fill_moving(checked)

    def _fill_moving(self, checked):
        reference_id = self.reference_combo.currentData()
        with QSignalBlocker(self.moving_list):
            self.moving_list.clear()
            for node in self._datasets:
                if node.id == reference_id:
                    with QSignalBlocker(self.reference_observation):
                        self.reference_observation.setMaximum(node.payload.observation_count)
                    continue
                item = QListWidgetItem(node.name)
                item.setToolTip(node.name)
                item.setData(Qt.ItemDataRole.UserRole, node.id)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Checked if node.id in checked else Qt.CheckState.Unchecked
                )
                self.moving_list.addItem(item)
        counts = [node.payload.observation_count for node in self._datasets if node.id in checked]
        with QSignalBlocker(self.moving_observation):
            self.moving_observation.setMaximum(min(counts) if counts else 1)
        self.reference_combo.setToolTip(self.reference_combo.currentText())
        self._update_moving_button()
        show_observations = any(node.payload.observation_count > 1 for node in self._datasets)
        self.observations_widget.setVisible(show_observations)
        self.observations_label.setVisible(show_observations)

    def reference_changed(self):
        self._fill_moving(set(self.moving_ids()))
        self.parameters_changed()

    def parameters_changed(self):
        if hasattr(self.controller, "preparation_actions"):
            self.controller.preparation_actions.clear_preview(owner=self)
            counts = [
                node.payload.observation_count
                for node in self._datasets
                if node.id in self.moving_ids()
            ]
            with QSignalBlocker(self.moving_observation):
                self.moving_observation.setMaximum(min(counts) if counts else 1)
            self._update_moving_button()
            self.controller._update_controls()

    def _update_moving_button(self):
        count = len(self.moving_ids())
        self.moving_button.setText(f"{count} selected…" if count else "Choose images…")

    def use_selection(self):
        self.select_inputs(self.controller.project_actions.selected_dataset_ids())

    def select_inputs(self, ids):
        if not ids:
            return
        reference = self.reference_combo.currentData()
        if reference not in ids:
            reference = ids[0]
        with QSignalBlocker(self.reference_combo):
            self.reference_combo.setCurrentIndex(self.reference_combo.findData(reference))
        self._fill_moving(set(ids) - {reference})
        self.parameters_changed()
