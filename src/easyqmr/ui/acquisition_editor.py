"""Image-by-image protocol review for import, editing and dataset combination."""

import json
from html import escape
from types import SimpleNamespace

from PySide6.QtCore import QSize, QSortFilterProxyModel, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from easyqmr.application.acquisitions import (
    edit_parameters,
    geometry_summary,
    parameter_rows,
    suggest_group_name,
    validate_combination,
)
from easyqmr.application.project import ObjectKind
from easyqmr.core.acquisition import PARAMETERS
from easyqmr.ui.object_browser import thumbnail

TECHNIQUES = {
    "Relaxometry": ("EchoTime", "InversionTime", "RepetitionTime", "FlipAngle", "SpinLockTime"),
    "Diffusion": ("BValue",),
    "Time series": ("Time", "TriggerTime", "TemporalPosition"),
}


def _metadata_rows(value, path):
    if isinstance(value, dict) and value:
        for key, entry in value.items():
            yield from _metadata_rows(entry, f"{path}.{key}" if path else str(key))
    elif isinstance(value, (list, tuple)) and any(
        isinstance(entry, (dict, list, tuple)) for entry in value
    ):
        for index, entry in enumerate(value):
            yield from _metadata_rows(entry, f"{path}[{index}]")
    else:
        text = (
            value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        )
        yield path, text


class AcquisitionEditor(QDialog):
    def __init__(self, acquisitions, labels, *, mode="edit", parent=None):
        super().__init__(parent)
        self.acquisitions = list(acquisitions)
        self.labels = list(labels)
        self.mode = mode
        self.drafts = [parameter_rows(item) for item in acquisitions]
        self.edited_acquisitions = None
        self.prepare_after_import = False
        self._current = None
        self.setWindowTitle(
            {
                "edit": "Acquisition parameters",
                "import": "Review imported images",
                "combine": "Combine image datasets",
            }[mode]
        )
        self.resize(1120, 760)
        self.setMinimumSize(880, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        count = sum(item.observation_count for item in acquisitions)
        if mode != "import":
            title = QLabel(self.windowTitle())
            title.setObjectName("effectTitle")
            layout.addWidget(title)
            description = QLabel(
                f"{len(acquisitions)} dataset(s) · {count} images · "
                "Select an image on the left to review its acquisition parameters."
            )
            description.setWordWrap(True)
            layout.addWidget(description)
        multi_import = mode == "import" and len(acquisitions) > 1
        self.combine_check = QCheckBox("Import as one dataset")
        self._combination_error = ""
        if mode != "edit" and len(acquisitions) > 1:
            try:
                validate_combination(acquisitions, labels)
            except ValueError as error:
                self._combination_error = str(error)
        self.combine_check.setChecked(
            mode == "combine" or (multi_import and not self._combination_error)
        )
        self.combine_check.setVisible(multi_import)
        self.combine_check.setEnabled(not self._combination_error)
        self.combine_check.setToolTip(
            self._combination_error or "ROIs are shared across all images."
        )
        self.compatibility_label = QLabel(self._combination_error)
        self.compatibility_label.setTextFormat(Qt.TextFormat.PlainText)
        self.compatibility_label.setWordWrap(True)
        self.compatibility_label.setVisible(bool(self._combination_error))
        if mode != "import":
            layout.addWidget(self.compatibility_label)
        self.name_row = QWidget()
        name_layout = QFormLayout(self.name_row)
        name_layout.setContentsMargins(0, 0, 0, 0)
        self.name_edit = QLineEdit(suggest_group_name(labels))
        name_layout.addRow("Image set name", self.name_edit)
        self.name_label = name_layout.labelForField(self.name_edit)
        if mode != "import":
            layout.addWidget(self.name_row)
        self.combine_check.toggled.connect(self._update_mode)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 12, 0)
        if mode == "import":
            left_layout.addWidget(self.name_row)
        left_layout.addWidget(QLabel("IMAGES / OBSERVATION ORDER"))
        self.image_list = QListWidget()
        self.image_list.setMinimumWidth(290)
        self.image_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.image_list.setIconSize(QSize(56, 56))
        for dataset_index, acquisition in enumerate(acquisitions):
            for observation in range(acquisition.observation_count):
                item = QListWidgetItem(
                    f"{labels[dataset_index]}\nImage {observation + 1} / "
                    f"{acquisition.observation_count}"
                )
                item.setData(Qt.ItemDataRole.UserRole, (dataset_index, observation))
                item.setIcon(
                    thumbnail(
                        SimpleNamespace(kind=ObjectKind.DATASET, payload=acquisition),
                        56,
                        observation=observation,
                    )
                )
                item.setSizeHint(QSize(290, 68))
                self.image_list.addItem(item)
        self.image_list.currentItemChanged.connect(self._select_image)
        left_layout.addWidget(self.image_list, 1)
        if mode == "import":
            image_count = QLabel(f"{count} {'image' if count == 1 else 'images'}")
            image_count.setObjectName("muted")
            left_layout.addWidget(image_count, alignment=Qt.AlignmentFlag.AlignRight)
        left_layout.addWidget(self.combine_check)
        order_controls = QHBoxLayout()
        self.up_button = QPushButton("Move up")
        self.down_button = QPushButton("Move down")
        self.up_button.clicked.connect(lambda: self._move_image(-1))
        self.down_button.clicked.connect(lambda: self._move_image(1))
        order_controls.addWidget(self.up_button)
        order_controls.addWidget(self.down_button)
        left_layout.addLayout(order_controls)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(12, 0, 0, 0)
        self.image_title = QLabel()
        self.image_title.setTextFormat(Qt.TextFormat.PlainText)
        self.image_title.setWordWrap(True)
        self.image_title.setObjectName("effectTitle")
        right_layout.addWidget(self.image_title)
        self.image_info = QLabel()
        self.image_info.setTextFormat(Qt.TextFormat.PlainText)
        self.image_info.setWordWrap(True)
        self.image_info.setObjectName("muted")
        right_layout.addWidget(self.image_info)
        if mode == "import":
            right_layout.addWidget(self.compatibility_label)
        self.tabs = QTabWidget()
        self.fields = {}
        for technique, parameters in TECHNIQUES.items():
            page = QWidget()
            page_layout = QVBoxLayout(page)
            note = QLabel(
                "Enter measured values in the units shown. Leave unavailable parameters blank."
            )
            note.setWordWrap(True)
            note.setObjectName("muted")
            page_layout.addWidget(note)
            form = QFormLayout()
            form.setSpacing(16)
            for key in parameters:
                title, unit = PARAMETERS[key]
                field = QLineEdit()
                field.setPlaceholderText("Not set")
                field.setAccessibleName(f"{title} ({unit})")
                field.textEdited.connect(lambda value, parameter=key: self._edit(parameter, value))
                self.fields[key] = field
                form.addRow(f"{title} ({unit})", field)
            page_layout.addLayout(form)
            page_layout.addStretch()
            copy = QPushButton("Copy this technique to selected images")
            copy.setToolTip(
                "Select multiple images on the left with Ctrl or Shift, "
                "then copy the current image's values to them"
            )
            copy.clicked.connect(lambda checked=False, keys=parameters: self._copy_values(keys))
            page_layout.addWidget(copy)
            self.tabs.addTab(page, technique)
        self.metadata_page = QWidget()
        metadata_layout = QVBoxLayout(self.metadata_page)
        self.metadata_search = QLineEdit()
        self.metadata_search.setPlaceholderText("Search fields or values…")
        self.metadata_search.setAccessibleName("Search metadata")
        self.metadata_search.setClearButtonEnabled(True)
        metadata_layout.addWidget(self.metadata_search)
        self.metadata_model = QStandardItemModel(0, 2, self.metadata_page)
        self.metadata_model.setHorizontalHeaderLabels(["Field", "Value"])
        self._metadata_dataset = None
        metadata_filter = QSortFilterProxyModel(self.metadata_page)
        metadata_filter.setSourceModel(self.metadata_model)
        metadata_filter.setFilterKeyColumn(-1)
        metadata_filter.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.metadata_search.textChanged.connect(metadata_filter.setFilterFixedString)
        self.metadata_view = QTableView()
        self.metadata_view.setModel(metadata_filter)
        self.metadata_view.setAccessibleName("Original metadata")
        self.metadata_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.metadata_view.setWordWrap(False)
        self.metadata_view.verticalHeader().hide()
        self.metadata_view.setColumnWidth(0, 240)
        self.metadata_view.horizontalHeader().setStretchLastSection(True)
        focus_results = QShortcut(self.metadata_search)
        focus_results.setKeys([QKeySequence(Qt.Key.Key_Return), QKeySequence(Qt.Key.Key_Enter)])
        focus_results.setContext(Qt.ShortcutContext.WidgetShortcut)
        focus_results.activated.connect(self.metadata_view.setFocus)
        metadata_layout.addWidget(self.metadata_view)
        self.tabs.addTab(self.metadata_page, "Original metadata")
        self.tabs.currentChanged.connect(self._update_metadata)
        right_layout.addWidget(self.tabs, 1)
        self.protocol_status = QLabel()
        self.protocol_status.setWordWrap(True)
        right_layout.addWidget(self.protocol_status)
        splitter.addWidget(right)
        splitter.setSizes([320, 760])
        layout.addWidget(splitter, 1)
        self.error_label = QLabel()
        self.error_label.setObjectName("acquisitionError")
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(
            {
                "import": "Import images",
                "combine": "Create combined dataset",
                "edit": "Save parameters",
            }[mode]
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.prepare_button = self.buttons.addButton(
            "Import and prepare…", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.prepare_button.setVisible(multi_import)
        self.prepare_button.setToolTip(
            "Import the images separately and open Alignment to prepare a shared image set"
        )
        self.prepare_button.clicked.connect(self.import_and_prepare)
        layout.addWidget(self.buttons)
        self._update_mode()
        self.image_list.setCurrentRow(0)

    @property
    def combine(self):
        return self.mode == "combine" or (self.mode == "import" and self.combine_check.isChecked())

    def import_and_prepare(self):
        self.combine_check.setChecked(False)
        self.prepare_after_import = True
        self.accept()
        if self.result() != QDialog.DialogCode.Accepted:
            self.prepare_after_import = False

    @property
    def observation_order(self):
        return [
            tuple(self.image_list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.image_list.count())
        ]

    def _update_mode(self):
        self.name_row.setVisible(self.mode != "edit")
        self.name_label.setText("Image set name" if self.combine else "Import group name")
        if hasattr(self, "up_button"):
            self.up_button.setEnabled(self.combine and not self._combination_error)
            self.down_button.setEnabled(self.combine and not self._combination_error)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(
            not (self.combine and self._combination_error)
        )
        self._update_status()

    def _select_image(self, item, previous=None):
        if item is None:
            return
        dataset, observation = item.data(Qt.ItemDataRole.UserRole)
        self._current = (dataset, observation)
        acquisition = self.acquisitions[dataset]
        self.image_title.setText(f"{self.labels[dataset]} · image {observation + 1}")
        component = acquisition.metadata.get("ComplexImageComponent")
        source = (
            f"{acquisition.source_format} · {component.title()}"
            if component
            else acquisition.source_format
        )
        self.image_info.setText(f"{source} · {geometry_summary(acquisition)}")
        row = self.drafts[dataset][observation]
        for key, field in self.fields.items():
            value = row.get(key, "")
            field.setText(f"{value:g}" if isinstance(value, (int, float)) else str(value))
        self._update_metadata()
        self._update_status()

    def _update_metadata(self):
        if self._current is None or self.tabs.currentWidget() is not self.metadata_page:
            return
        dataset, _ = self._current
        if dataset == self._metadata_dataset:
            return
        self._metadata_dataset = dataset
        self.metadata_model.removeRows(0, self.metadata_model.rowCount())
        metadata = self.acquisitions[dataset].metadata
        if not metadata:
            return
        for field, value in _metadata_rows(metadata, ""):
            items = [QStandardItem(field), QStandardItem(value)]
            for item in items:
                item.setToolTip(f"<qt>{escape(item.text())}</qt>")
            self.metadata_model.appendRow(items)

    def _edit(self, key, value):
        if self._current is not None:
            dataset, observation = self._current
            self.drafts[dataset][observation][key] = value
            self.error_label.clear()
            self._update_status()

    def _copy_values(self, keys):
        if self._current is None:
            return
        dataset, observation = self._current
        values = self.drafts[dataset][observation]
        for item in self.image_list.selectedItems():
            target, index = item.data(Qt.ItemDataRole.UserRole)
            for key in keys:
                self.drafts[target][index][key] = values.get(key, "")
        self._update_status()

    def _move_image(self, direction):
        index = self.image_list.currentRow()
        target = index + direction
        if self.combine and 0 <= target < self.image_list.count():
            item = self.image_list.takeItem(index)
            self.image_list.insertItem(target, item)
            self.image_list.setCurrentItem(item)

    def _update_status(self):
        if self._current is None:
            return
        rows = (
            [self.drafts[i][j] for i, j in self.observation_order]
            if self.combine
            else self.drafts[self._current[0]]
        )
        recorded = [
            label
            for key, (label, _) in PARAMETERS.items()
            if any(row.get(key) not in (None, "") for row in rows)
        ]
        self.protocol_status.setText(
            f"Recorded parameters · {', '.join(recorded)}" if recorded else ""
        )

    def accept(self):
        try:
            updated = [
                edit_parameters(item, rows)
                for item, rows in zip(self.acquisitions, self.drafts, strict=True)
            ]
            if self.combine:
                validate_combination(updated, self.labels)
            if self.mode != "edit" and not self.name_edit.text().strip():
                raise ValueError("Enter a name for the image group.")
            self.edited_acquisitions = updated
        except ValueError as error:
            self.error_label.setText(str(error))
            return
        super().accept()
