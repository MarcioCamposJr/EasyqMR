"""Contextual processing tools and review controls below the acquisition views."""

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from easyqmr.application.project import ObjectKind
from easyqmr.ui.brain_options import BrainOptions
from easyqmr.ui.icons import tool_icon


class ProcessingPanel(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self._datasets = []
        self._signature = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll)
        layout = QHBoxLayout(content)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(12)
        palette = QVBoxLayout()
        title = QLabel("PROCESSING TOOLS")
        title.setObjectName("section")
        palette.addWidget(title)
        self.tools = QButtonGroup(self)
        self.tool_buttons = {}
        for name, text, icon, tooltip in [
            (
                "alignment",
                "Alignment",
                "alignment",
                "Register images or resample onto a reference grid",
            ),
            (
                "brain",
                "Brain extraction",
                "brain",
                "Create an editable brain mask with Brainchop MindGrab",
            ),
        ]:
            button = QToolButton()
            button.setObjectName("segmentEffect")
            button.setIcon(tool_icon(icon))
            button.setIconSize(QSize(24, 24))
            button.setText(text)
            button.setToolTip(tooltip)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setCheckable(True)
            button.setMinimumSize(135, 46)
            button.clicked.connect(lambda checked=False, tool=name: self.select_tool(tool))
            self.tools.addButton(button)
            self.tool_buttons[name] = button
            palette.addWidget(button)
        palette.addStretch()
        layout.addLayout(palette)
        self.pages = QStackedWidget()
        self.alignment_page = QWidget()
        page = QVBoxLayout(self.alignment_page)
        page.setContentsMargins(0, 0, 0, 0)
        columns = QHBoxLayout()
        inputs = QFormLayout()
        self.reference_combo = QComboBox()
        self.reference_combo.setMinimumContentsLength(14)
        self.reference_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        inputs.addRow("Reference image", self.reference_combo)
        self.moving_list = QListWidget()
        self.moving_list.setMaximumHeight(92)
        self.moving_list.setMinimumWidth(160)
        inputs.addRow("Moving images", self.moving_list)
        self.selection_button = QPushButton("Use selected images")
        self.selection_button.clicked.connect(self.use_selection)
        inputs.addRow("", self.selection_button)
        columns.addLayout(inputs, 1)
        settings = QFormLayout()
        self.method_combo = QComboBox()
        self.method_combo.addItem("Rigid registration", "rigid")
        self.method_combo.addItem("Resample only", "resample")
        self.method_combo.setToolTip(
            "Rigid registration estimates alignment from anatomy and then resamples. "
            "Resample only uses the existing header coordinates without estimating alignment."
        )
        settings.addRow("Operation", self.method_combo)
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
        columns.addLayout(settings, 1)
        page.addLayout(columns)
        output = QHBoxLayout()
        output.addWidget(QLabel("Output name"))
        self.name_edit = QLineEdit("Aligned images")
        output.addWidget(self.name_edit)
        self.create_set = QCheckBox("Create image set with reference")
        self.create_set.setToolTip("The reference and prepared images will share ROIs")
        output.addWidget(self.create_set)
        page.addLayout(output)
        self.alignment_footer = QWidget()
        footer = QVBoxLayout(self.alignment_footer)
        footer.setContentsMargins(14, 0, 14, 8)
        self.comparison_controls = QWidget()
        review = QHBoxLayout(self.comparison_controls)
        review.setContentsMargins(0, 0, 0, 0)
        self.preview_button = QPushButton("Preview")
        self.preview_button.clicked.connect(
            lambda: controller.preparation_actions.preview_alignment()
        )
        self.preview_combo = QComboBox()
        self.preview_combo.setMinimumWidth(145)
        review.addWidget(self.preview_combo, 1)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Blend", "Checkerboard", "Reference", "Prepared image"])
        review.addWidget(self.mode_combo)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(50)
        self.opacity_slider.setMaximumWidth(110)
        self.opacity_slider.setToolTip("Prepared image opacity")
        review.addWidget(self.opacity_slider)
        self.discard_button = QPushButton("Discard preview")
        self.discard_button.clicked.connect(lambda: controller.preparation_actions.clear_preview())
        footer.addWidget(self.comparison_controls)
        save_row = QHBoxLayout()
        save_row.addWidget(self.preview_button)
        self.review_check = QCheckBox("I reviewed the alignment")
        save_row.addWidget(self.review_check)
        save_row.addStretch()
        self.save_button = QPushButton("Save outputs")
        self.save_button.clicked.connect(lambda: controller.preparation_actions.save_alignment())
        save_row.addWidget(self.save_button)
        save_row.addWidget(self.discard_button)
        footer.addLayout(save_row)
        outer.addWidget(self.alignment_footer)
        self.feedback = QLabel(
            "Select a reference and moving images. Each transform applies to all observations in "
            "its image; registration does not estimate motion between observations."
        )
        self.feedback.setWordWrap(True)
        self.feedback.setObjectName("muted")
        page.addWidget(self.feedback)
        page.addStretch()
        self.pages.addWidget(self.alignment_page)
        self.brain_options = BrainOptions(controller, extraction=True)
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

    def select_tool(self, tool):
        self.controller.cancel_segmentation_preview()
        self.pages.setCurrentWidget(
            self.alignment_page if tool == "alignment" else self.brain_options
        )
        self.alignment_footer.setVisible(tool == "alignment")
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
                item.setData(Qt.ItemDataRole.UserRole, node.id)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Checked if node.id in checked else Qt.CheckState.Unchecked
                )
                self.moving_list.addItem(item)
        counts = [node.payload.observation_count for node in self._datasets if node.id in checked]
        with QSignalBlocker(self.moving_observation):
            self.moving_observation.setMaximum(min(counts) if counts else 1)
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
            self.controller._update_controls()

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
