"""Shared controls for local brain extraction and anatomical segmentation."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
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
        self.source_label = QLabel("Select an image in Inputs.")
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.source_label.setWordWrap(True)
        layout.addWidget(self.source_label)
        form = QFormLayout()
        self.model_combo = QComboBox()
        if extraction:
            self.model_combo.addItem("MindGrab · multimodal brain extraction", "mindgrab")
        else:
            self.model_combo.addItem("MindMap fast · 18 classes", "mindmap-fast")
            self.model_combo.addItem("MindMap · 18 classes", "mindmap")
        form.addRow("Model", self.model_combo)
        self.backend_combo = QComboBox()
        self.backend_combo.addItem("CPU · exact mode", "cpu")
        self.backend_combo.addItem("Automatic hardware selection", "auto")
        form.addRow("Compute", self.backend_combo)
        self.name_edit = QLineEdit("Brain mask" if extraction else "Brain anatomy")
        form.addRow("Output name", self.name_edit)
        layout.addLayout(form)
        self.confirm_t1 = QCheckBox("I confirm the displayed image is a 3D T1-weighted MRI")
        self.confirm_t1.setVisible(not extraction)
        layout.addWidget(self.confirm_t1)
        note = QLabel(
            "Create an editable brain mask from the displayed observation. "
            "The saved mask applies to all observations on this image grid."
            if extraction
            else "Create editable anatomical segments from a T1-weighted observation. "
            "Review the labels before saving; T2 and FLAIR are not inputs for these models."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        self.label_combo = QComboBox()
        self.label_combo.addItem("All labels", 0)
        self.label_combo.setVisible(not extraction)
        self.label_combo.currentIndexChanged.connect(lambda: controller.render())
        layout.addWidget(self.label_combo)
        row = QHBoxLayout()
        self.preview_button = QPushButton("Preview")
        self.preview_button.clicked.connect(
            lambda: controller.preparation_actions.preview_brain(self)
        )
        row.addWidget(self.preview_button)
        self.review_check = QCheckBox(
            "I reviewed the mask" if extraction else "I reviewed the labels"
        )
        self.review_check.toggled.connect(lambda: controller._update_controls())
        row.addWidget(self.review_check)
        self.save_button = QPushButton("Save mask" if extraction else "Save segments")
        self.save_button.clicked.connect(lambda: controller.preparation_actions.save_brain(self))
        row.addWidget(self.save_button)
        self.discard_button = QPushButton("Discard preview")
        self.discard_button.clicked.connect(lambda: controller.preparation_actions.clear_preview())
        row.addWidget(self.discard_button)
        row.addStretch()
        layout.addLayout(row)
        self.feedback = QLabel("Inference runs locally; original image intensities are preserved.")
        self.feedback.setObjectName("muted")
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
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
        self.source_label.setText(
            f"{source.name} · observation {observation + 1} / {source.payload.observation_count}"
            if source
            else "Select an image in Inputs."
        )
        self.preview_button.setEnabled(enabled and (self.extraction or self.confirm_t1.isChecked()))
        self.save_button.setEnabled(enabled and has_preview and self.review_check.isChecked())
        self.discard_button.setEnabled(enabled and has_preview)
