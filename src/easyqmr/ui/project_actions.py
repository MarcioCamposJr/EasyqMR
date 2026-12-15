"""Project and workflow actions. Scientific operations stay in application services."""

import csv
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QInputDialog,
    QMenu,
    QMessageBox,
    QTableWidgetItem,
)

from easyqmr.application.acquisitions import (
    combine_datasets,
    import_acquisitions,
    organize_datasets,
    parameter_rows,
    suggest_group_name,
)
from easyqmr.application.project import ObjectKind, ParametricMap, Project
from easyqmr.application.regional import analyze_regions
from easyqmr.application.segmentation import (
    DRAW_TOOLS,
    MaskEditor,
    roi_footprint,
    roi_plane,
    threshold_mask,
)
from easyqmr.application.workspace import Workspace
from easyqmr.core.acquisition import readonly
from easyqmr.io.acquisition import load_acquisition
from easyqmr.io.project import load_project, save_project
from easyqmr.ui.acquisition_editor import AcquisitionEditor
from easyqmr.ui.object_browser import IMPORT_GROUP_ROLE, OBSERVATION_ROLE, dataset_roots


class ProjectActions:
    def __init__(self, window):
        self.window = window
        self.path = None
        self.dirty = False
        self.editor = MaskEditor(window.workspace.project)
        self.display_limits = {}
        self.roi_draft = None

    @property
    def state(self):
        return self.window.workspace

    def refresh(self, *, changed=False):
        self.dirty |= changed
        view = self.window.view
        view.layout_combo.setVisible(self.state.stage != "preparation")
        view.input_browser.populate(self.state.project)
        view.output_browser.populate(self.state.project)
        if self.state.stage != "preparation":
            view.reference_browser.populate(self.state.project)
        self.window._update_controls()

    def show_history(self):
        if self.window.task is not None:
            return
        from easyqmr.ui.history import ProcessingHistory

        self.history_dialog = ProcessingHistory(self.state.project, self.window)
        self.history_dialog.show()

    def switch_stage(self, index):
        stage = ("preparation", "quantification", "analysis")[index]
        self.state.stage = stage
        view = self.window.view
        view.set_sidebar_stage(index)
        if stage != "preparation" and view.source_view.mode in DRAW_TOOLS:
            self.window.set_interaction_mode("cursor")
        model_index = view.inspection_tabs.indexOf(view.parameter_panel)
        view.inspection_tabs.setTabVisible(model_index, stage == "quantification")
        reference_index = view.inspection_tabs.indexOf(view.reference_tab)
        view.inspection_tabs.setTabText(
            reference_index, "Regions and images" if stage == "analysis" else "Reference images"
        )
        view.reference_browser.role = "regions" if stage == "analysis" else "datasets"
        if stage == "quantification":
            view.inspection_tabs.setCurrentWidget(view.parameter_panel)
        elif stage == "analysis":
            self.maximized = None
            with QSignalBlocker(view.layout_combo):
                view.layout_combo.setCurrentIndex(1)
            view.inspection_tabs.setCurrentWidget(view.reference_tab)
        view.inspection_stack.setCurrentWidget(
            view.preparation_tabs if stage == "preparation" else view.inspection_tabs
        )
        view.inspection_dock.setWindowTitle(
            "Preparation tools" if stage == "preparation" else "Quantitative inspection"
        )
        view.analysis_tools.setVisible(stage == "analysis")
        self.refresh()
        self.window.render()

    def apply_layout(self, index):
        self.maximized = None
        self.update_viewers()
        self.window.render()

    def update_viewers(self):
        view = self.window.view
        has_map = (
            self.state.stage != "preparation" and self.state.map_id in self.state.project.objects
        )
        visible = [view.source_view]
        if self.state.stage == "preparation" or view.layout_combo.currentIndex() == 0:
            visible += [view.plane_j_view, view.map_view if has_map else view.plane_i_view]
        else:
            visible += [view.map_view if has_map else view.plane_j_view]
        maximized = getattr(self, "maximized", None)
        if maximized in visible:
            visible = [maximized]
        else:
            self.maximized = None
        view.slice_column.setVisible(any(item is not view.source_view for item in visible))
        for viewer in (view.source_view, view.plane_j_view, view.plane_i_view, view.map_view):
            viewer.setVisible(viewer in visible)
        view.map_combo.setVisible(has_map)

    def maximize_viewer(self, viewer):
        if getattr(self, "maximized", None) is viewer:
            self.maximized = None
        else:
            self.maximized = viewer
        self.update_viewers()

    def selected(self, browser):
        if self.window.task is not None:
            return
        item = browser.currentItem()
        object_id = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not object_id:
            return
        try:
            node = self.state.project.get(object_id)
            if node.kind == ObjectKind.DATASET:
                if self.state.dataset_id != node.id or self.state.dataset_revision != node.revision:
                    self.state.activate_dataset(node.id)
                    self.window.display_dataset()
                observation = item.data(0, OBSERVATION_ROLE)
                if observation is not None:
                    self.window.view.echo_combo.setCurrentIndex(observation)
            elif node.kind == ObjectKind.SEGMENTATION:
                if self.state.stage != "analysis":
                    self.window.cancel_segmentation_preview()
                    parent = node.parents[0]
                    if (self.state.dataset_id, self.state.dataset_revision) != (
                        parent.id,
                        parent.revision,
                    ):
                        self.state.activate_dataset(parent.id, parent.revision)
                        self.window.display_dataset()
                    self.state.activate_mask(node.id)
                    if node.payload.focus_ijk is not None:
                        self.window._set_cursor(node.payload.focus_ijk)
                    if node.payload.observation_index is not None:
                        self.window.view.echo_combo.setCurrentIndex(node.payload.observation_index)
                    if node.payload.plane_axis is not None:
                        viewers = (
                            self.window.view.source_view,
                            self.window.view.plane_i_view,
                            self.window.view.plane_j_view,
                        )
                        if not any(
                            viewer.plane_axis == node.payload.plane_axis for viewer in viewers
                        ):
                            combo = self.window.view.source_view.plane_combo
                            combo.setCurrentIndex(combo.findData(node.payload.plane_axis))
                        self.maximized = None
                    self.window.display_mask()
            elif node.kind == ObjectKind.FIT:
                self.activate_run(node.id)
            elif node.kind == ObjectKind.MAP:
                if (
                    node.parents
                    and self.state.project.get(node.parents[0].id).kind == ObjectKind.FIT
                ):
                    self.activate_run(node.parents[0].id, map_id=node.id)
                else:
                    self.state.activate_dataset(node.payload.dataset_id)
                    self.window.display_dataset()
                    self.state.map_id = node.id
                    self.window.render()
            else:
                self.show_result(node)
        except ValueError as error:
            self.window._show_error(str(error))
        self.window._update_controls()

    def activate_run(self, run_id, map_id=None):
        self.state.activate_run(run_id)
        if map_id:
            self.state.map_id = map_id
        self.window.display_dataset(keep_analysis=True)
        view = self.window.view
        report = self.state.analysis.report
        model_id = report.get("model_id", "mono_t2")
        from easyqmr.core.models import MODELS

        controls = [
            (view.model_combo, model_id),
            (view.solver_combo, report["options"].get("loss", "linear")),
        ]
        for widget, value in controls:
            widget.blockSignals(True)
            widget.setCurrentIndex(max(0, widget.findData(value)))
            widget.blockSignals(False)
        model = MODELS[model_id]
        view.equation_label.setText(model.equation)
        view.confirm_sequence.setText(model.acquisition_confirmation)
        view.run_button.setText(f"Fit {model.estimated_parameter}")
        for widget, key, default in [
            (view.min_t2, "min_t2_ms", 0.1),
            (view.max_t2, "max_t2_ms", 5000),
            (view.threshold, "signal_threshold", 0),
            (view.initial_time, "initial_t2_ms", 0),
            (view.initial_s0, "initial_s0", 0),
            (view.robust_scale, "robust_scale", 0.05),
            (view.max_evaluations, "max_nfev", 2000),
        ]:
            widget.blockSignals(True)
            widget.setValue(report["options"].get(key) or default)
            widget.blockSignals(False)
        self.window._analysis_ready(self.state.analysis, publish=False)

    def context_menu(self, browser, position):
        if self.window.task is not None:
            return
        item = browser.itemAt(position)
        object_id = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if item and item.data(0, IMPORT_GROUP_ROLE):
            menu = QMenu(browser)
            create = menu.addAction("Create image set…")
            create.setEnabled(item.childCount() >= 2)
            rename_group = menu.addAction("Rename group…")
            action = menu.exec(browser.viewport().mapToGlobal(position))
            if action in (create, rename_group):
                browser.setCurrentItem(item)
                if action == create:
                    self.combine_selected(browser=browser)
                else:
                    self.organize_selected(name=item.text(0), browser=browser)
            return
        if not object_id:
            return
        if item.data(0, OBSERVATION_ROLE) is not None:
            return
        node = self.state.project.get(object_id)
        menu = QMenu(browser)
        rename = menu.addAction("Rename…")
        duplicate = menu.addAction("Duplicate")
        remove = menu.addAction("Remove")
        combine = None
        organize = None
        if node.kind == ObjectKind.DATASET:
            menu.addSeparator()
            combine = menu.addAction("Create image set from selection…")
            combine.setEnabled(len(self.selected_dataset_ids(browser)) >= 2)
            organize = menu.addAction("Organize selected images…")
            organize.setEnabled(
                all(
                    self.state.project.get(key).payload.observation_count == 1
                    and "SourceDatasets" not in self.state.project.get(key).payload.metadata
                    for key in self.selected_dataset_ids(browser)
                )
            )
        action = menu.exec(browser.viewport().mapToGlobal(position))
        try:
            if organize is not None and action == organize:
                self.organize_selected(browser=browser)
                return
            if combine is not None and action == combine:
                self.combine_selected(browser=browser)
                return
            if action == rename:
                name, accepted = QInputDialog.getText(
                    self.window, "Rename object", "Name:", text=node.name
                )
                if accepted:
                    self.state.project.rename(object_id, name)
                    if self.state.dataset_id == object_id:
                        self.state.label = name
                        self.window.view.set_source_label(name)
                    if self.state.mask_id == object_id:
                        self.window.view.mask_label.setText(self.window.mask_description())
            elif action == duplicate:
                self.state.project.duplicate(object_id)
            elif action == remove:
                self.state.project.remove(object_id)
                if object_id in (
                    self.state.dataset_id,
                    self.state.mask_id,
                    self.state.run_id,
                    self.state.map_id,
                ):
                    datasets = dataset_roots(self.state.project)
                    if datasets:
                        self.state.activate_dataset(datasets[0].id)
                        self.window.display_dataset()
                    else:
                        self.adopt(self.state.project, self.path)
            else:
                return
            self.refresh(changed=True)
        except ValueError as error:
            self.window._show_error(str(error))

    def create_threshold(self):
        if self.state.acquisition is None or self.window.task is not None:
            return
        view = self.window.view
        panel = view.segmentation_panel
        mask = threshold_mask(
            self.state.acquisition,
            max(0, view.echo_combo.currentIndex()),
            panel.threshold_lower.value(),
            panel.threshold_upper.value(),
        )
        axis = panel.region_scope.currentData()
        index = None
        if axis is not None:
            index = self.window.cursor_ijk[axis]
            selection = [slice(None)] * 3
            selection[axis] = index
            selected = mask[tuple(selection)].copy()
            mask[:] = False
            mask[tuple(selection)] = selected
        focus = list(self.window.cursor_ijk)
        for dimension in range(3):
            occupied = np.flatnonzero(
                np.any(mask, axis=tuple(i for i in range(3) if i != dimension))
            )
            if occupied.size:
                focus[dimension] = int(occupied[len(occupied) // 2])
        self.state.set_mask(
            mask,
            f"Threshold ROI {len(self.state.project.items(ObjectKind.SEGMENTATION)) + 1}",
            method=f"threshold observation {view.echo_combo.currentIndex()}, "
            f"range [{panel.threshold_lower.value()}, {panel.threshold_upper.value()}]",
            plane_axis=axis,
            slice_index=index,
            observation_index=view.echo_combo.currentIndex(),
            focus_ijk=tuple(focus),
        )
        panel.preview_active = False
        self.window.display_mask(created=True)

    def preview_roi(self, tool, points, axis):
        if self.state.acquisition is None or self.window.task is not None:
            return
        if self.window.view.segmentation_panel.region_scope.currentData() not in (None, axis):
            return
        footprint = roi_footprint(self.state.acquisition, axis, tool, points, preview=True)
        self.roi_draft = (axis, self.window.cursor_ijk[axis], footprint)
        self.window.render()

    def finish_roi_preview(self):
        if self.roi_draft is not None:
            self.roi_draft = None
            self.window.render()

    def preview_for_plane(self, axis, index, observation):
        panel = self.window.view.segmentation_panel
        if self.state.stage != "preparation" or self.window.task is not None:
            return None
        if not panel.preview_toggle.isChecked():
            panel.feedback.setText("Preview hidden")
            return None
        acquisition = self.state.acquisition
        target_axis = panel.region_scope.currentData()
        if self.roi_draft is not None:
            drawing_axis, drawing_index, footprint = self.roi_draft
            panel.feedback.setText("Release to save · Esc to cancel")
            return roi_plane(
                footprint,
                acquisition.shape,
                drawing_axis,
                drawing_index,
                target_axis is None,
                axis,
                index,
            )
        if not panel.preview_active or panel.current_effect != "threshold":
            hint = ""
            if panel.current_effect in DRAW_TOOLS:
                hint = "Drag on an image to draw an ROI."
                if target_axis is not None:
                    hint = f"Draw in plane {'IJK'[target_axis]}."
            panel.feedback.setText(hint)
            return None
        lower, upper = panel.threshold_lower.value(), panel.threshold_upper.value()
        if lower > upper:
            panel.feedback.setText("Lower bound exceeds upper bound")
            return None
        selection = [slice(None)] * 3
        selection[axis] = index
        plane = acquisition.observations[tuple(selection) + (observation,)]
        mask = np.isfinite(plane) & (plane >= lower) & (plane <= upper)
        scope = "all slices"
        if target_axis is not None:
            target_index = self.window.cursor_ijk[target_axis]
            plane_axes = [value for value in range(3) if value != axis]
            if axis == target_axis:
                if index != target_index:
                    mask[:] = False
            else:
                coordinates = np.arange(mask.shape[plane_axes.index(target_axis)])
                shape = [1, 1]
                shape[plane_axes.index(target_axis)] = len(coordinates)
                mask &= (coordinates == target_index).reshape(shape)
            scope = f"plane {'IJK'[target_axis]} · slice {target_index + 1}"
        panel.feedback.setText(f"Preview · {scope} · unsaved")
        return mask

    def rectangle(self, x0, y0, x1, y1, *, axis=2):
        self.draw_roi("rectangle", ((x0, y0), (x1, y1)), axis=axis)

    def draw_roi(self, tool, points, *, axis):
        acquisition = self.state.acquisition
        if acquisition is None or self.window.task is not None:
            return
        panel = self.window.view.segmentation_panel
        target_axis = panel.region_scope.currentData()
        if target_axis not in (None, axis):
            return
        footprint = roi_footprint(acquisition, axis, tool, points)
        occupied = np.argwhere(footprint)
        if not len(occupied):
            return
        self.roi_draft = None
        panel.preview_active = False
        mask = np.zeros(acquisition.shape, dtype=bool)
        fixed = self.window.cursor_ijk[axis]
        remaining = [value for value in range(3) if value != axis]
        slices = [slice(None)] * 3
        all_slices = target_axis is None
        slices[axis] = slice(None) if all_slices else slice(fixed, fixed + 1)
        mask[tuple(slices)] = np.expand_dims(footprint, axis)
        lower, upper = occupied.min(axis=0), occupied.max(axis=0)
        center = (lower + upper) // 2
        if not footprint[tuple(center)]:
            center = occupied[np.argmin(np.sum((occupied - center) ** 2, axis=1))]
        focus = list(self.window.cursor_ijk)
        focus[remaining[0]], focus[remaining[1]] = map(int, center)
        self.state.set_mask(
            mask,
            f"{tool.title()} ROI {len(self.state.project.items(ObjectKind.SEGMENTATION)) + 1}",
            method=f"{tool} axis {axis}, {lower.tolist()} to {upper.tolist()}, "
            f"scope {'all slices' if all_slices else fixed}",
            plane_axis=axis,
            slice_index=None if all_slices else fixed,
            observation_index=self.window.view.echo_combo.currentIndex(),
            focus_ijk=tuple(focus),
        )
        self.window.view.tool_buttons["cursor"].click()
        self.window.display_mask(created=True)

    def edit_mask(self, operation):
        if not self.state.mask_id or self.window.task is not None:
            return
        if operation == "undo":
            self.editor.undo(self.state.mask_id)
        elif operation == "redo":
            self.editor.redo(self.state.mask_id)
        else:
            self.editor.morphology(self.state.mask_id, operation)
        self.state.activate_mask(self.state.mask_id)
        self.window.display_mask()
        self.refresh(changed=True)

    def edit_protocol(self):
        if self.state.acquisition is None or self.window.task is not None:
            return
        ids = self.selected_dataset_ids() or [self.state.dataset_id]
        nodes = [self.state.project.get(key, ObjectKind.DATASET) for key in ids]
        dialog = AcquisitionEditor(
            [node.payload for node in nodes], [node.name for node in nodes], parent=self.window
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        changed = False
        for node, updated in zip(nodes, dialog.edited_acquisitions, strict=True):
            if parameter_rows(node.payload) != parameter_rows(updated):
                self.state.project.revise(node.id, updated, "edit acquisition parameters")
                changed = True
        if changed:
            self.state.activate_dataset(self.state.dataset_id)
            self.window.display_dataset()
            self.refresh(changed=True)

    def selected_dataset_ids(self, browser=None):
        if browser is None:
            browser = self.window.view.dataset_browser
        return [
            key
            for key in browser.object_ids()
            if self.state.project.get(key).kind == ObjectKind.DATASET
        ]

    def organize_selected(self, *, name=None, browser=None):
        if self.window.task is not None:
            return
        ids = self.selected_dataset_ids(browser)
        if not ids:
            return
        labels = [self.state.project.get(key).name for key in ids]
        value, accepted = QInputDialog.getText(
            self.window, "Organize images", "Group name:", text=name or suggest_group_name(labels)
        )
        if accepted:
            try:
                organize_datasets(self.state.project, ids, value)
                self.refresh(changed=True)
            except ValueError as error:
                self.window._show_error(str(error))

    def _datasets_ready(self, nodes):
        node = nodes[-1] if isinstance(nodes, list) else nodes
        self.state.activate_dataset(node.id)
        self.window.display_dataset()
        self.window.view.dataset_browser.select_object(node.id)
        self.refresh(changed=True)

    def review_import(self, items):
        labels, acquisitions = zip(*items, strict=True)
        dialog = AcquisitionEditor(acquisitions, labels, mode="import", parent=self.window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated, combine = dialog.edited_acquisitions, dialog.combine
        name, order = dialog.name_edit.text(), dialog.observation_order
        prepare = dialog.prepare_after_import

        def imported(nodes):
            self._datasets_ready(nodes)
            if prepare:
                ids = [node.id for node in nodes]
                panel = self.window.view.processing_panel
                panel.reference_combo.setCurrentIndex(panel.reference_combo.findData(ids[0]))
                self.window.preparation_actions.open_alignment(ids)

        self.window._start_task(
            lambda progress, cancelled: import_acquisitions(
                self.state.project,
                updated,
                labels,
                combine=combine,
                name=name,
                order=order,
            ),
            imported,
            "Importing reviewed datasets…",
        )

    def combine_selected(self, *, browser=None):
        if self.window.task is not None:
            return
        ids = self.selected_dataset_ids(browser)
        if len(ids) < 2:
            self.window._show_error("Select two or more image datasets with Ctrl or Shift.")
            return
        nodes = [self.state.project.get(key, ObjectKind.DATASET) for key in ids]
        dialog = AcquisitionEditor(
            [node.payload for node in nodes],
            [node.name for node in nodes],
            mode="combine",
            parent=self.window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated, name = dialog.edited_acquisitions, dialog.name_edit.text()
        order = dialog.observation_order
        self.window._start_task(
            lambda progress, cancelled: combine_datasets(
                self.state.project,
                ids,
                name,
                acquisitions=updated,
                order=order,
            ),
            self._datasets_ready,
            "Combining image observations…",
        )

    def analyze(self):
        if self.window.task is not None:
            return
        view = self.window.view
        maps = [
            key
            for key in view.input_browser.object_ids()
            if self.state.project.get(key).kind == ObjectKind.MAP
        ]
        regions = [
            key
            for key in view.reference_browser.object_ids()
            if self.state.project.get(key).kind == ObjectKind.SEGMENTATION
        ]
        if not maps and self.state.map_id:
            maps = [self.state.map_id]
        self.window._start_task(
            lambda progress, cancelled: analyze_regions(self.state.project, maps, regions),
            self._result_ready,
            "Computing regional statistics…",
        )

    def _result_ready(self, node):
        self.show_result(node)
        self.refresh(changed=True)

    def show_result(self, node):
        table = self.window.view.statistics_table
        columns = [
            "map",
            "region",
            "unit",
            "valid_voxels",
            "excluded_voxels",
            "mean",
            "median",
            "std",
            "min",
            "max",
            "p05",
            "p95",
            "iqr",
            "valid_volume_mm3",
        ]
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels([name.replace("_", " ").title() for name in columns])
        table.setRowCount(len(node.payload.rows))
        for row, values in enumerate(node.payload.rows):
            for column, key in enumerate(columns):
                value = values[key]
                text = (
                    "—"
                    if value is None
                    else f"{value:.6g}"
                    if isinstance(value, float)
                    else str(value)
                )
                table.setItem(row, column, QTableWidgetItem(text))
        self.window.view.distribution_view.show_distributions(node.payload)
        self.window.view.inspection_tabs.setCurrentWidget(self.window.view.statistics_page)
        self.window.statusBar().showMessage(
            node.name + (" · Outdated inputs" if self.state.project.is_stale(node.id) else "")
        )

    def export_statistics(self):
        results = self.state.project.items(ObjectKind.RESULT)
        if not results:
            return
        node = results[-1]
        selected = self.window.view.output_browser.object_ids()
        if selected and self.state.project.get(selected[0]).kind == ObjectKind.RESULT:
            node = self.state.project.get(selected[0])
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Export regional statistics",
            "statistics.csv",
            "CSV (*.csv)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if path:
            try:
                with Path(path).open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(node.payload.rows[0]))
                    writer.writeheader()
                    writer.writerows(node.payload.rows)
                self.window.statusBar().showMessage(f"Statistics exported: {path}")
            except OSError as error:
                self.window._show_error(f"Cannot export statistics: {error}")

    def import_map(self):
        if self.window.task is not None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self.window,
            "Import quantitative map",
            "",
            "NIfTI (*.nii *.nii.gz)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not path:
            return
        unit, accepted = QInputDialog.getText(
            self.window, "Map units", "Physical unit (for example ms or mm²/s):"
        )
        if not accepted:
            return

        def loaded(acquisition):
            if acquisition.observation_count != 1:
                self.window._show_error("Import one scalar map at a time.")
                return
            node = self.state.project.add_dataset(acquisition, Path(path).name + " · reference")
            self.state.activate_dataset(node.id)
            payload = ParametricMap(
                readonly(acquisition.observations[..., 0]),
                acquisition.affine,
                readonly(np.isfinite(acquisition.observations[..., 0])),
                Path(path).name,
                unit,
                node.id,
            )
            mapped = self.state.project._add(
                Path(path).name, ObjectKind.MAP, payload, (node.id,), "import external map"
            )
            self.window.display_dataset()
            self.state.map_id = mapped.id
            self.window.view.workspace_tabs.setCurrentIndex(2)
            self.refresh(changed=True)
            self.window.render()

        self.window._start_task(
            lambda progress, cancelled: load_acquisition(path), loaded, "Importing map…"
        )

    def save(self, *, choose_path=False):
        if self.window.task is not None:
            return
        path = str(self.path) if self.path and not choose_path else ""
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self.window,
                "Save project",
                "research.easyqmr",
                "EasyqMR project (*.easyqmr)",
                options=QFileDialog.Option.DontUseNativeDialog,
            )
        if path:

            def done(saved):
                self.path, self.dirty = Path(saved), False
                self.window.statusBar().showMessage(f"Project saved: {saved}")

            self.window._start_task(
                lambda progress, cancelled: save_project(self.state.project, path),
                done,
                "Saving project and version history…",
            )

    def confirm_discard(self):
        if not self.dirty:
            return True
        answer = QMessageBox.question(
            self.window,
            "Unsaved project",
            "The project has unsaved changes. Save it before replacing or closing it, "
            "or discard the changes.",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    def open(self):
        if self.window.task is not None or not self.confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self.window,
            "Open project",
            "",
            "EasyqMR project (*.easyqmr)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if path:
            self.window._start_task(
                lambda progress, cancelled: load_project(path),
                lambda project: self.adopt(project, Path(path)),
                "Opening project…",
            )

    def adopt(self, project, path=None):
        self.window.cancel_segmentation_preview()
        for browser in (*self.window.view.side_browsers, self.window.view.reference_browser):
            browser.blockSignals(True)
            browser.clearSelection()
            browser.setCurrentItem(None)
            browser.blockSignals(False)
        self.window.workspace = Workspace(project=project)
        self.maximized = None
        self.window.view.layout_combo.setCurrentIndex(0)
        self.path, self.dirty, self.editor = path, False, MaskEditor(project)
        self.display_limits.clear()
        self.window.view.distribution_view.show_empty()
        self.window.view.statistics_table.setRowCount(0)
        datasets = dataset_roots(project)
        if datasets:
            self.state.activate_dataset(datasets[0].id)
            self.window.display_dataset()
        else:
            self.window.selected = self.window.cursor_ijk = None
            self.window._active_probe = None
            view = self.window.view
            for viewer in (view.source_view, view.map_view, view.plane_i_view, view.plane_j_view):
                viewer.show_empty("Open an image dataset")
            view.decay_view.show_empty()
            view.residual_view.show_empty()
            view.report_view.clear()
            view.echo_combo.clear()
            view.map_combo.clear()
            view.set_source_label("No acquisition loaded")
            view.mask_label.setText(self.window.mask_description())
            view.metadata.setText("Import a dataset to begin.")
            view.metadata.setToolTip("")
            for metric in view.metric_labels:
                metric.setText("—")
        self.window.view.workspace_tabs.setCurrentIndex(0)
        self.switch_stage(0)

    def new(self):
        if self.window.task is None and self.confirm_discard():
            self.adopt(Project())
