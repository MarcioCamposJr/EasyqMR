"""The same project objects appear as inputs and outputs across workspaces."""

import numpy as np
from PySide6.QtCore import QItemSelectionModel, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QWidget,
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
    def __init__(self, role):
        super().__init__()
        self.role = role
        self.setHeaderLabels(["Object", "State"])
        self.setColumnWidth(0, {"prepared": 260, "datasets": 210, "inputs": 210}.get(role, 175))
        size = 72 if role == "prepared" else 16
        self.setIconSize(QSize(size, size))
        self.setRootIsDecorated(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setMinimumWidth(210)
        self._signature = None
        self._pager = None
        self._page = 0

    def add_pager(self, layout):
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        self._pager = QWidget()
        policy = self._pager.sizePolicy()
        policy.setRetainSizeWhenHidden(self.role != "prepared")
        self._pager.setSizePolicy(policy)
        controls = QHBoxLayout(self._pager)
        controls.setContentsMargins(6, 0, 6, 6)
        self.previous_page = QPushButton("Previous")
        self.next_page = QPushButton("Next")
        self.previous_page.setAccessibleName("Previous page")
        self.next_page.setAccessibleName("Next page")
        self.page_label = QLabel()
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        controls.addWidget(self.previous_page)
        controls.addWidget(self.page_label, 1)
        controls.addWidget(self.next_page)
        self.previous_page.clicked.connect(lambda: self._paginate(step=-1))
        self.next_page.clicked.connect(lambda: self._paginate(step=1))
        layout.addWidget(self._pager)
        self._pager.hide()

        self._page_layout = QTimer(self)
        self._page_layout.setSingleShot(True)
        self._page_layout.timeout.connect(self._paginate)
        self.itemExpanded.connect(lambda _: self._page_layout.start())
        self.itemCollapsed.connect(lambda _: self._page_layout.start())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._pager is not None:
            self._page_layout.start()

    def showEvent(self, event):
        super().showEvent(event)
        if self._pager is not None:
            current = self.currentItem()
            if current is not None and current.isHidden():
                current = None
            self._paginate(anchor=current)

    def _paginate(self, *, step=0, anchor=None):
        if self._pager is None or not self.isVisible() or self.viewport().height() <= 0:
            return
        items = []
        branches = []
        heights = {}
        iterator = QTreeWidgetItemIterator(self)
        while (item := iterator.value()) is not None:
            iterator += 1
            items.append(item)
            parents = []
            parent = item.parent()
            while parent is not None and parent.isExpanded():
                parents.append(parent)
                parent = parent.parent()
            if parent is not None:
                continue
            heights[item] = self.sizeHintForIndex(self.indexFromItem(item)).height()
            branches.append({item, *parents})

        available = self.viewport().height()
        if self.role == "prepared":
            spacing = self._pager.parentWidget().layout().spacing()
            if self._pager.isVisible():
                available += self._pager.height() + spacing
            if sum(heights.values()) > available:
                available -= self._pager.sizeHint().height() + spacing

        pages = [set()]
        used = 0
        for branch in branches:
            added_height = sum(heights[row] for row in branch - pages[-1])
            if pages[-1] and used + added_height > available:
                pages.append(set())
                used = 0
                added_height = sum(heights[row] for row in branch)
            pages[-1].update(branch)
            used += added_height

        if anchor is not None and (self._page >= len(pages) or anchor not in pages[self._page]):
            self._page = next((i for i, page in enumerate(pages) if anchor in page), self._page)
        self._page = max(0, min(self._page + step, len(pages) - 1))
        for item in items:
            # Qt removes the disclosure arrow when all children are explicitly hidden.
            item.setHidden(item in heights and item not in pages[self._page])
        self.verticalScrollBar().setValue(0)
        self.previous_page.setEnabled(self._page > 0)
        self.next_page.setEnabled(self._page < len(pages) - 1)
        self.page_label.setText(f"Page {self._page + 1} of {len(pages)}")
        self._pager.setVisible(len(pages) > 1)

    def _selected_rows(self):
        # QTreeWidget.selectedItems() skips selections on other pages.
        return dict.fromkeys(
            self.itemFromIndex(index) for index in self.selectionModel().selectedIndexes()
        )

    def object_ids(self):
        ids = []
        for item in self._selected_rows():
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
                if self._pager is not None:
                    parent = item.parent()
                    while parent is not None:
                        parent.setExpanded(True)
                        parent = parent.parent()
                    self._paginate(anchor=item)
                self.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
                if self._pager is None:
                    self.scrollToItem(item)
                self.blockSignals(False)
                return
            iterator += 1

    def populate(self, project):
        states = {node.id: project.is_stale(node.id) for node in project.objects.values()}
        signature = (
            id(project),
            self.role,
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
        if self._signature is not None and signature[:2] != self._signature[:2]:
            self._page = 0
        self._signature = signature
        large_previews = self.role == "prepared"
        selected = {
            (
                item.data(0, Qt.ItemDataRole.UserRole) or item.data(0, IMPORT_GROUP_ROLE),
                item.data(0, OBSERVATION_ROLE),
            )
            for item in self._selected_rows()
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
            name = " ".join(node.name.split())
            if node.kind == ObjectKind.MAP and node.payload.unit:
                name += f" ({node.payload.unit})"
            if node.kind == ObjectKind.SEGMENTATION:
                name += "\n" + node.payload.location_label
            item = QTreeWidgetItem(parent, [name, "Outdated" if stale else "Ready"])
            item.setData(0, Qt.ItemDataRole.UserRole, node.id)
            item.setIcon(0, thumbnail(node, 72 if large_previews else 36))
            if large_previews:
                item.setSizeHint(0, QSize(0, 84))
            item.setToolTip(
                0, f"{node.name}\n{node.kind.value} · revision {node.revision}\n{node.operation}"
            )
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
                group = self if self.role == "inputs" else QTreeWidgetItem(self, ["Image sets"])
                for node in sets:
                    parent = add_node(group, node)
                    count = node.payload.observation_count
                    parent.setText(0, f"{parent.text(0)}\n{count} images · shared ROIs")
                    parent.setToolTip(
                        0, f"{node.name}\nROIs belong to this set and apply to all {count} images."
                    )
                    sources = node.payload.metadata.get("ObservationSources", [])
                    for observation in range(count):
                        caption = (
                            f"Image {observation + 1}\n"
                            f"{' '.join(node.payload.observation_label(observation).split())}"
                        )
                        child = QTreeWidgetItem(parent, [caption])
                        child.setData(0, Qt.ItemDataRole.UserRole, node.id)
                        child.setData(0, OBSERVATION_ROLE, observation)
                        child.setIcon(0, thumbnail(node, observation=observation))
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
            if individual and self.role != "inputs":
                group = QTreeWidgetItem(self, ["Individual images"])
                batches = {}
                for node in individual:
                    batch = node.payload.metadata.get("ImportGroup")
                    parent = group
                    if isinstance(batch, dict) and batch.get("id") and batch.get("name"):
                        if batch["id"] not in batches:
                            folder = QTreeWidgetItem(group, [" ".join(batch["name"].split())])
                            folder.setData(0, IMPORT_GROUP_ROLE, batch["id"])
                            folder.setToolTip(
                                0,
                                f"{batch['name']}\nSeparate import group. Select this group and "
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

        if self.role == "maps":
            shown_maps = set()
            for run in project.items(ObjectKind.FIT):
                parent = add_node(self, run)
                for node in project.maps_for_run(run.id):
                    add_node(parent, node)
                    shown_maps.add(node.id)
            for node in project.items(ObjectKind.MAP):
                if node.id not in shown_maps:
                    add_node(self, node)
        else:
            if self.role == "prepared":
                prepared = [
                    node
                    for node in dataset_roots(project)
                    if node.payload.metadata.get("ProcessingHistory")
                ]
                if prepared:
                    group = QTreeWidgetItem(self, ["Prepared images"])
                    for node in prepared:
                        add_node(group, node)
            if self.role in ("inputs", "datasets", "regions"):
                add_datasets()
            if self.role in ("prepared", "regions", "results"):
                kind, title = (
                    (ObjectKind.RESULT, "Analysis results")
                    if self.role == "results"
                    else (ObjectKind.SEGMENTATION, "Segmentations")
                )
                group = QTreeWidgetItem(self, [title])
                for node in project.items(kind):
                    add_node(group, node)
        self.expandAll()
        self._paginate(anchor=self.currentItem())
        self.blockSignals(False)
