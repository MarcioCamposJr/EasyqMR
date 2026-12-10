"""The same project objects appear as inputs and outputs across workspaces."""

import numpy as np
from PySide6.QtCore import QItemSelectionModel, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
)

from easyqmr.application.project import ObjectKind

OBSERVATION_ROLE = Qt.ItemDataRole.UserRole + 1
IMPORT_GROUP_ROLE = Qt.ItemDataRole.UserRole + 2


def dataset_roots(project):
    datasets = project.items(ObjectKind.DATASET)
    grouped_sources = {
        source["id"]
        for node in datasets
        for source in node.payload.metadata.get("SourceDatasets", [])
        if isinstance(source, dict) and "id" in source
    }
    return [node for node in datasets if node.id not in grouped_sources]


def thumbnail(node, size=36, *, observation=0):
    payload = node.payload
    if node.kind == ObjectKind.DATASET:
        data = payload.observations[..., observation]
    elif node.kind == ObjectKind.SEGMENTATION:
        data = payload.mask
    elif node.kind == ObjectKind.MAP:
        data = payload.values
    else:
        return QIcon()
    axis = payload.plane_axis if node.kind == ObjectKind.SEGMENTATION else None
    axis = 2 if axis is None else axis
    index = data.shape[axis] // 2
    if node.kind == ObjectKind.SEGMENTATION:
        if payload.slice_index is not None:
            index = payload.slice_index
        else:
            occupied = np.flatnonzero(np.any(data, axis=tuple(i for i in range(3) if i != axis)))
            if occupied.size:
                index = int(occupied[len(occupied) // 2])
    plane = np.take(data, index, axis=axis).T[::-1]
    step = max(1, max(plane.shape) // max(size, 40))
    plane = plane[::step, ::step]
    finite = plane[np.isfinite(plane)]
    if node.kind == ObjectKind.SEGMENTATION:
        lower, upper = 0, 1
    else:
        lower, upper = np.percentile(finite, [2, 98]) if finite.size else (0, 1)
    values = np.nan_to_num((plane - lower) / max(upper - lower, 1e-12), nan=0, posinf=1, neginf=0)
    values = np.ascontiguousarray((np.clip(values, 0, 1) * 255).astype(np.uint8))
    image = QImage(
        values.data,
        values.shape[1],
        values.shape[0],
        values.shape[1],
        QImage.Format.Format_Grayscale8,
    ).copy()
    return QIcon(QPixmap.fromImage(image).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio))


class ObjectBrowser(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setHeaderLabels(["Object", "State"])
        self.setColumnWidth(0, 175)
        self.setRootIsDecorated(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setMinimumWidth(210)
        self._signature = None

    def object_ids(self):
        ids = []
        for item in self.selectedItems():
            object_id = item.data(0, Qt.ItemDataRole.UserRole)
            if object_id:
                ids.append(object_id)
            elif item.data(0, IMPORT_GROUP_ROLE):
                ids.extend(
                    item.child(i).data(0, Qt.ItemDataRole.UserRole)
                    for i in range(item.childCount())
                )
        return list(dict.fromkeys(key for key in ids if key))

    def select_object(self, object_id, *, observation=None):
        iterator = QTreeWidgetItemIterator(self)
        while iterator.value():
            item = iterator.value()
            if (
                item.data(0, Qt.ItemDataRole.UserRole) == object_id
                and item.data(0, OBSERVATION_ROLE) == observation
            ):
                self.blockSignals(True)
                self.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
                self.scrollToItem(item)
                self.blockSignals(False)
                return
            iterator += 1

    def populate(self, project, stage, side):
        states = {node.id: project.is_stale(node.id) for node in project.objects.values()}
        signature = (
            id(project),
            stage,
            side,
            tuple(
                (
                    node.id,
                    node.revision,
                    node.name,
                    states[node.id],
                    str(node.payload.metadata.get("ImportGroup"))
                    if node.kind == ObjectKind.DATASET
                    else "",
                )
                for node in project.objects.values()
            ),
        )
        # Selection changes must not destroy items inside Qt's selection event.
        if signature == self._signature:
            return
        self._signature = signature
        large_previews = stage == "preparation" and side == "outputs"
        mask_previews = stage == "quantification" and side == "inputs"
        self.setIconSize(QSize(72, 72) if large_previews or mask_previews else QSize(16, 16))
        header = self.header()
        header.setStretchLastSection(not mask_previews)
        if mask_previews:
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        else:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            self.setColumnWidth(0, 260 if large_previews else 210 if side == "inputs" else 175)
        small_preview = 16 if mask_previews else 36
        selected = {
            (
                item.data(0, Qt.ItemDataRole.UserRole) or item.data(0, IMPORT_GROUP_ROLE),
                item.data(0, OBSERVATION_ROLE),
            )
            for item in self.selectedItems()
        }
        current = self.currentItem()
        current_key = (
            (
                current.data(0, Qt.ItemDataRole.UserRole) or current.data(0, IMPORT_GROUP_ROLE),
                current.data(0, OBSERVATION_ROLE),
            )
            if current
            else None
        )
        self.blockSignals(True)
        self.clear()

        def add_node(parent, node):
            stale = states[node.id]
            name = node.name
            if node.kind == ObjectKind.MAP and node.payload.unit:
                name += f" ({node.payload.unit})"
            if node.kind == ObjectKind.SEGMENTATION:
                name += "\n" + node.payload.location_label
            item = QTreeWidgetItem(parent, [name, "Outdated" if stale else "Ready"])
            item.setData(0, Qt.ItemDataRole.UserRole, node.id)
            large_preview = large_previews or (
                mask_previews and node.kind == ObjectKind.SEGMENTATION
            )
            item.setIcon(0, thumbnail(node, 72 if large_preview else small_preview))
            if large_preview:
                item.setSizeHint(0, QSize(260 if large_previews else 0, 84))
            item.setToolTip(0, f"{node.kind.value} · revision {node.revision}\n{node.operation}")
            if node.kind == ObjectKind.SEGMENTATION:
                source = project.get(node.parents[0].id).name if node.parents else "Unknown source"
                item.setToolTip(
                    0, f"{node.name}\n{source}\n{node.payload.location_label}\n{node.operation}"
                )
            if stale:
                item.setForeground(1, QColor("#e2b277"))
            if (node.id, None) == current_key:
                self.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            item.setSelected((node.id, None) in selected)
            return item

        def add_datasets():
            datasets = dataset_roots(project)
            sets = [
                node
                for node in datasets
                if (node.payload.observation_count > 1 or "SourceDatasets" in node.payload.metadata)
            ]
            set_ids = {node.id for node in sets}
            individual = [node for node in datasets if node.id not in set_ids]
            if sets:
                group = QTreeWidgetItem(self, ["Image sets"])
                for node in sets:
                    parent = add_node(group, node)
                    count = node.payload.observation_count
                    parent.setText(0, f"{node.name}\n{count} images · shared ROIs")
                    parent.setToolTip(
                        0, f"{node.name}\nROIs belong to this set and apply to all {count} images."
                    )
                    sources = node.payload.metadata.get("ObservationSources", [])
                    for observation in range(count):
                        caption = (
                            f"Image {observation + 1}\n"
                            f"{node.payload.observation_label(observation)}"
                        )
                        child = QTreeWidgetItem(parent, [caption])
                        child.setData(0, Qt.ItemDataRole.UserRole, node.id)
                        child.setData(0, OBSERVATION_ROLE, observation)
                        child.setIcon(0, thumbnail(node, small_preview, observation=observation))
                        source = (
                            sources[observation].get("label", "")
                            if observation < len(sources)
                            else ""
                        )
                        child.setToolTip(0, f"{caption}\n{source}\nUses the ROI of {node.name}.")
                        if (node.id, observation) == current_key:
                            self.setCurrentItem(
                                child, 0, QItemSelectionModel.SelectionFlag.NoUpdate
                            )
                        child.setSelected((node.id, observation) in selected)
            if individual:
                group = QTreeWidgetItem(self, ["Individual images"])
                batches = {}
                for node in individual:
                    batch = node.payload.metadata.get("ImportGroup")
                    parent = group
                    if isinstance(batch, dict) and batch.get("id") and batch.get("name"):
                        if batch["id"] not in batches:
                            folder = QTreeWidgetItem(group, [batch["name"]])
                            folder.setData(0, IMPORT_GROUP_ROLE, batch["id"])
                            folder.setToolTip(
                                0,
                                "Separate import group. Select this group and "
                                "use Create image set to share an ROI across its images.",
                            )
                            if (batch["id"], None) == current_key:
                                self.setCurrentItem(
                                    folder, 0, QItemSelectionModel.SelectionFlag.NoUpdate
                                )
                            folder.setSelected((batch["id"], None) in selected)
                            batches[batch["id"]] = folder
                        parent = batches[batch["id"]]
                    add_node(parent, node)
                for folder in batches.values():
                    folder.setText(1, f"{folder.childCount()} images")

        if side == "outputs" and stage == "quantification":
            for run in project.items(ObjectKind.FIT):
                parent = add_node(self, run)
                for node in project.maps_for_run(run.id):
                    add_node(parent, node)
        else:
            kinds = {
                ("preparation", "inputs"): [(ObjectKind.DATASET, "Image datasets")],
                ("preparation", "outputs"): [(ObjectKind.SEGMENTATION, "Segmentations")],
                ("quantification", "inputs"): [
                    (ObjectKind.SEGMENTATION, "Masks"),
                    (ObjectKind.DATASET, "Image datasets"),
                ],
                ("analysis", "inputs"): [
                    (ObjectKind.MAP, "Parametric maps"),
                    (ObjectKind.SEGMENTATION, "Segmentations"),
                    (ObjectKind.DATASET, "Reference images"),
                ],
                ("analysis", "outputs"): [(ObjectKind.RESULT, "Analysis results")],
            }[stage, side]
            for kind, title in kinds:
                if kind == ObjectKind.DATASET:
                    add_datasets()
                    continue
                if stage == "preparation" and side == "outputs":
                    prepared = [
                        node
                        for node in dataset_roots(project)
                        if node.payload.metadata.get("ProcessingHistory")
                    ]
                    if prepared:
                        group = QTreeWidgetItem(self, ["Prepared images"])
                        for node in prepared:
                            add_node(group, node)
                group = QTreeWidgetItem(self, [title])
                for node in project.items(kind):
                    add_node(group, node)
        self.expandAll()
        self.blockSignals(False)
