"""Shared controls for local brain extraction and anatomical segmentation."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class BrainOptions(QWidget):
    def __init__(self, controller, *, extraction=False):
        super().__init__()
        self.controller = controller
        self.extraction = extraction
        self._source_signature = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        if extraction:
            title = QLabel("Brain extraction")
            title.setObjectName("effectTitle")
            layout.addWidget(title)
        self.source_label = QLabel("Select an image in Inputs.")
        self.source_label.setObjectName("muted")
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.source_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.source_label)
        self.setup = QWidget()
        setup = QVBoxLayout(self.setup)
        setup.setContentsMargins(0, 0, 0, 0)
        setup.setSpacing(4)
        form = QFormLayout()
        self.model_combo = QComboBox(self.setup)
        if extraction:
            self.model_combo.addItem("MindGrab · multimodal brain extraction", "mindgrab")
            self.model_combo.hide()
        else:
            self.model_combo.addItem("MindMap fast", "mindmap-fast")
            self.model_combo.addItem("MindMap", "mindmap")
            self.model_combo.setToolTip("Both models produce 18 anatomical classes")
            form.addRow("Model", self.model_combo)
        self.backend_combo = QComboBox()
        self.backend_combo.addItem("CPU · exact mode", "cpu")
        self.backend_combo.addItem("Automatic", "auto")
        self.backend_combo.setToolTip("Choose exact CPU execution or automatic hardware selection")
        form.addRow("Compute", self.backend_combo)
        setup.addLayout(form)
        self.confirm_t1 = QCheckBox("I confirm this is 3D T1 MRI")
        self.confirm_t1.setToolTip("For T1-weighted images. T2 and FLAIR are incompatible.")
        self.confirm_t1.setVisible(not extraction)
        setup.addWidget(self.confirm_t1)
        self.preview_button = QPushButton("Estimate" if extraction else "Preview")
        self.preview_button.setObjectName("primary")
        self.preview_button.clicked.connect(
            lambda: controller.preparation_actions.preview_brain(self)
        )
        self.discard_button = QPushButton("Discard")
        self.discard_button.clicked.connect(lambda: controller.preparation_actions.clear_preview())
        if extraction:
            row = QHBoxLayout()
            row.addWidget(self.preview_button)
            row.addWidget(self.discard_button)
            row.addStretch()
            setup.addLayout(row)
        else:
            setup.addWidget(self.preview_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.setup)

        self.review = QWidget()
        review = QVBoxLayout(self.review)
        review.setContentsMargins(0, 0, 0, 0)
        review.setSpacing(4)
        fields = QFormLayout()
        self.label_combo = QComboBox()
        self.label_combo.addItem("All labels", 0)
        self.label_combo.currentIndexChanged.connect(lambda: controller.render())
        if extraction:
            self.label_combo.setParent(self.review)
            self.label_combo.hide()
        else:
            fields.addRow("Label", self.label_combo)
        self.name_edit = QLineEdit("Brain extraction" if extraction else "Brain anatomy")
        fields.addRow("Output", self.name_edit)
        review.addLayout(fields)
        self.review_check = QCheckBox("I reviewed the labels")
        self.review_check.setToolTip("Review the preview in all planes before saving")
        self.review_check.toggled.connect(lambda: controller._update_controls())
        self.review_check.setVisible(not extraction)
        review.addWidget(self.review_check)
        row = QHBoxLayout()
        if extraction:
            self.apply_button = QPushButton("Apply to image")
            self.apply_button.setObjectName("primary")
            self.apply_button.setToolTip("Open a new image with the background removed")
            self.apply_button.clicked.connect(
                lambda: controller.preparation_actions.save_brain(self, as_image=True)
            )
            row.addWidget(self.apply_button)
        self.save_button = QPushButton("Save mask" if extraction else "Save segments")
        self.save_button.clicked.connect(lambda: controller.preparation_actions.save_brain(self))
        row.addWidget(self.save_button)
        if not extraction:
            self.save_button.setObjectName("primary")
            row.addWidget(self.discard_button)
        row.addStretch()
        review.addLayout(row)
        self.feedback = QLabel()
        self.feedback.setObjectName("muted")
        self.feedback.setWordWrap(True)
        review.addWidget(self.feedback)
        layout.addWidget(self.review)
        if extraction:
            self.progress_controls = QWidget()
            progress_row = QHBoxLayout(self.progress_controls)
            progress_row.setContentsMargins(0, 0, 0, 0)
            self.progress = QProgressBar()
            self.progress.setTextVisible(False)
            self.progress.setAccessibleName("Brain extraction progress")
            progress_row.addWidget(self.progress, 1)
            self.cancel_button = QPushButton("Cancel")
            self.cancel_button.clicked.connect(controller.cancel_task)
            progress_row.addWidget(self.cancel_button)
            layout.addWidget(self.progress_controls)
            self.progress_controls.hide()
        else:
            self.review.hide()
        layout.addStretch()
        for combo in (self.model_combo, self.backend_combo):
            combo.currentIndexChanged.connect(self.parameters_changed)
        self.confirm_t1.toggled.connect(self.parameters_changed)

    def parameters_changed(self):
        if hasattr(self.controller, "preparation_actions"):
            self.controller.preparation_actions.clear_preview(owner=self)
            self.controller._update_controls()

    def update_state(self, *, enabled, source, observation, has_preview):
        signature = (source.id, source.revision, observation) if source else None
        if signature != self._source_signature:
            self._source_signature = signature
            with QSignalBlocker(self.confirm_t1):
                self.confirm_t1.setChecked(False)
        description = (
            f"{source.name} · observation {observation + 1} / {source.payload.observation_count}"
            if source
            else "Select an image in Inputs."
        )
        self.source_label.setText(
            f"Observation {observation + 1} / {source.payload.observation_count}"
            if source
            else description
        )
        self.source_label.setToolTip(description)
        self.setup.setVisible(self.extraction or not has_preview)
        self.review.setVisible(self.extraction or has_preview)
        self.backend_combo.setEnabled(enabled)
        self.name_edit.setEnabled(enabled and has_preview)
        self.review_check.setEnabled(enabled and has_preview)
        self.preview_button.setEnabled(enabled and (self.extraction or self.confirm_t1.isChecked()))
        can_save = enabled and has_preview and (self.extraction or self.review_check.isChecked())
        self.save_button.setEnabled(can_save)
        if self.extraction:
            self.apply_button.setEnabled(can_save)
        self.discard_button.setEnabled(enabled and has_preview)
