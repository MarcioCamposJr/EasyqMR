"""Desktop workflow coordinator. Image adapters and fitting stay in use cases."""

from datetime import datetime
from pathlib import Path

import nibabel as nib
import numpy as np
from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QWidget,
)

from easyqmr import __version__
from easyqmr.application.fitting import fit_acquisition, probe_signal
from easyqmr.application.project import ObjectKind
from easyqmr.application.segmentation import DRAW_TOOLS
from easyqmr.application.workspace import Workspace
from easyqmr.core.models import MODELS
from easyqmr.core.spatial import acquisition_plane
from easyqmr.core.t2 import FitOptions
from easyqmr.io.acquisition import load_acquisition
from easyqmr.io.dicom import load_dicom_acquisitions
from easyqmr.io.export import export_analysis
from easyqmr.io.series import load_mask
from easyqmr.ui.layout import WorkspaceView
from easyqmr.ui.preparation_actions import PreparationActions
from easyqmr.ui.presentation import quality_text
from easyqmr.ui.project_actions import ProjectActions
from easyqmr.ui.tasks import Task


class MainWindow(QMainWindow):
    LOCKED_INPUT = (
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonRelease,
        QEvent.Type.MouseButtonDblClick,
        QEvent.Type.MouseMove,
        QEvent.Type.Wheel,
        QEvent.Type.ContextMenu,
        QEvent.Type.KeyPress,
        QEvent.Type.KeyRelease,
    )

    def __init__(self):
        super().__init__()
        self.workspace = Workspace()
        self.task = None
        self._task_panel = None
        self._handler = None
        self._after_task = None
        self._close_pending = False
        self.selected = None
        self.cursor_ijk = None
        self._active_probe = None
        self.setWindowTitle("EasyqMR · Quantitative MRI workstation")
        self.resize(1380, 920)
        self.setMinimumSize(1024, 720)
        self.view = WorkspaceView(self)
        self.setCentralWidget(self.view)
        self.project_actions = ProjectActions(self)
        self.preparation_actions = PreparationActions(self)
        self.cancel_preview_shortcut = QShortcut(QKeySequence("Escape"), self)
        self.cancel_preview_shortcut.activated.connect(self.cancel_segmentation_preview)
        self._build_menu()
        self.project_actions.switch_stage(0)
        self._update_controls()
        QApplication.instance().installEventFilter(self)
        self.statusBar().showMessage("Ready · import an image dataset from File.")

    def eventFilter(self, watched, event):
        if self._task_panel is not None:
            if event.type() == QEvent.Type.Shortcut:
                return True
            if (
                event.type() in self.LOCKED_INPUT
                and isinstance(watched, QWidget)
                and watched.window() in (self, self.view.inspection_dock)
                and watched is not self._task_panel.cancel_button
            ):
                return True
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
            and self.workspace.stage == "preparation"
            and isinstance(watched, QWidget)
            and watched.window() is self
        ):
            browser = self.view.prepared_browser
            if watched is not browser.viewport() or not browser.itemAt(event.position().toPoint()):
                self.hide_mask()
        return super().eventFilter(watched, event)

    def _build_menu(self):
        menu = self.menuBar().addMenu("File")
        action = menu.addAction("New project")
        action.setShortcut("Ctrl+N")
        action.triggered.connect(self.project_actions.new)
        self.open_project_action = menu.addAction("Open project…")
        self.open_project_action.setShortcut("Ctrl+Shift+O")
        self.open_project_action.triggered.connect(self.project_actions.open)
        for title, shortcut, callback in [
            ("Save project", "Ctrl+S", self.project_actions.save),
            (
                "Save project as…",
                "Ctrl+Shift+S",
                lambda: self.project_actions.save(choose_path=True),
            ),
        ]:
            action = QAction(title, self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            menu.addAction(action)
        menu.addSeparator()
        for name, title, shortcut, callback in [
            ("import_nifti_action", "Import NIfTI…", "Ctrl+O", self.open_nifti),
            ("import_dicom_action", "Import DICOM…", "Ctrl+D", self.open_dicom),
            ("import_mask_action", "Import segmentation…", "", self.open_mask),
            ("import_map_action", "Import quantitative map…", "", self.project_actions.import_map),
        ]:
            action = QAction(title, self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            menu.addAction(action)
            setattr(self, name, action)
        self.view.add_import_actions(
            self.open_project_action, self.import_dicom_action, self.import_nifti_action
        )
        menu.addSeparator()
        self.export_action = menu.addAction("Export analysis…")
        self.export_action.setShortcut("Ctrl+E")
        self.export_action.triggered.connect(self.export_results)
        display = self.menuBar().addMenu("View")
        for dock in self.view.side_docks:
            display.addAction(dock.toggleViewAction())
        display.addAction(self.view.inspection_dock.toggleViewAction())
        history = display.addAction("Processing history…")
        history.triggered.connect(self.project_actions.show_history)
        about = self.menuBar().addMenu("Help")
        action = about.addAction("About EasyqMR")
        action.triggered.connect(
            lambda: QMessageBox.information(
                self,
                "EasyqMR",
                f"EasyqMR {__version__}\nInbrain Lab\n\n"
                "Research software for quantitative MRI.\n"
                "Clinical validation pending. Not validated for diagnostic use.\n\n"
                "Relaxometry times are in milliseconds; R² does not establish clinical validity.",
            )
        )

    def set_interaction_mode(self, mode):
        self.view.tool_group.setExclusive(False)
        for name, button in self.view.tool_buttons.items():
            button.setChecked(name == mode)
        self.view.tool_group.setExclusive(True)
        had_draft = self.project_actions.roi_draft is not None
        self.clear_roi_draft()
        if mode not in DRAW_TOOLS:
            self.view.segmentation_panel.clear_drawing()
        for viewer in (
            self.view.source_view,
            self.view.map_view,
            self.view.plane_i_view,
            self.view.plane_j_view,
        ):
            viewer.set_mode(mode)
        if had_draft:
            self.render()

    def clear_roi_draft(self):
        self.project_actions.roi_draft = None
        for viewer in (
            self.view.source_view,
            self.view.map_view,
            self.view.plane_i_view,
            self.view.plane_j_view,
        ):
            viewer.canvas.cancel_drag()

    def cancel_segmentation_preview(self):
        if hasattr(self, "preparation_actions"):
            self.preparation_actions.clear_preview()
        self.view.segmentation_panel.preview_active = False
        if hasattr(self, "project_actions"):
            self.set_interaction_mode("cursor")
            self.render()

    def reset_views(self):
        self.view.source_view.reset_view()
        self.view.map_view.reset_view()
        self.view.plane_i_view.reset_view()
        self.view.plane_j_view.reset_view()

    def sync_camera(self, source, target, state):
        if source.plane_axis == target.plane_axis and not state["auto_fit"]:
            target.apply_camera(state)

    def reset_levels(self):
        for viewer in (
            self.view.source_view,
            self.view.map_view,
            self.view.plane_i_view,
            self.view.plane_j_view,
        ):
            viewer.reset_levels()

    def step_plane(self, axis, step):
        if self.workspace.acquisition is None:
            return
        cursor = list(self.cursor_ijk)
        cursor[axis] = int(
            np.clip(cursor[axis] + step, 0, self.workspace.acquisition.shape[axis] - 1)
        )
        self._set_cursor(cursor)

    def select_plane_voxel(self, axis, x, y):
        cursor = list(self.cursor_ijk)
        remaining = [value for value in range(3) if value != axis]
        cursor[remaining[0]], cursor[remaining[1]] = x, y
        self._set_cursor(cursor)

    def _set_cursor(self, cursor):
        self._active_probe = None
        if self.view.source_view.mode in DRAW_TOOLS:
            self.clear_roi_draft()
        self.cursor_ijk = tuple(cursor)
        self.selected = tuple(cursor[:2])
        self.render()
        self._update_controls()

    def _update_controls(self):
        busy = self.task is not None
        loaded = self.workspace.acquisition is not None
        fitting = loaded and self.workspace.series is not None
        current = (
            loaded
            and self.workspace.dataset_revision
            == self.workspace.project.get(self.workspace.dataset_id).revision
        )
        current = current and (
            self.workspace.mask_id is None
            or self.workspace.mask_revision
            == self.workspace.project.get(self.workspace.mask_id).revision
        )
        for widget in [
            self.open_project_action,
            self.import_nifti_action,
            self.import_dicom_action,
            self.import_map_action,
            self.view.input_browser,
            self.view.output_browser,
            self.view.reference_browser,
            self.view.workspace_tabs,
            self.view.protocol_button,
        ]:
            widget.setEnabled(not busy)
        self.view.protocol_button.setEnabled(loaded and not busy and current)
        self.view.parameter_panel.setEnabled(fitting and not busy and current)
        self.view.progress.setVisible(busy and self._task_panel is None)
        self.import_mask_action.setEnabled(loaded and not busy and current)
        self.view.combine_button.setEnabled(
            not busy and len(self.project_actions.selected_dataset_ids()) >= 2
        )
        self.view.clear_mask_button.setEnabled(
            loaded and not busy and self.workspace.mask_id is not None
        )
        description = self.mask_description()
        for panel in (self.view.segmentation_panel, self.view.refinement_panel):
            panel.update_state(
                enabled=loaded and not busy and current,
                mask_id=self.workspace.mask_id,
                editor=self.project_actions.editor,
                description=description,
            )
        self.preparation_actions.update_state(enabled=loaded and not busy and current)
        try:
            self.fitting_options()
            valid_options = True
        except ValueError:
            valid_options = False
        ready = valid_options and (
            fitting
            and current
            and not busy
            and not self.workspace.project.is_stale(self.workspace.dataset_id)
            and (
                not self.workspace.mask_id
                or not self.workspace.project.is_stale(self.workspace.mask_id)
            )
            and self.view.confirm_sequence.isChecked()
            and self.view.min_t2.value() < self.view.max_t2.value()
        )
        self.view.run_button.setEnabled(ready)
        self.view.probe_button.setEnabled(ready and self.selected is not None)
        self.view.roi_probe_button.setEnabled(
            ready and self.workspace.mask is not None and bool(self.workspace.mask.any())
        )
        self.export_action.setEnabled(not busy and self.workspace.analysis is not None)
        has_map = self.workspace.map_id in self.workspace.project.objects
        selected_maps = any(
            self.workspace.project.get(key).kind == ObjectKind.MAP
            for key in self.view.input_browser.object_ids()
        )
        self.view.analyze_button.setEnabled(not busy and (has_map or selected_maps))
        self.view.export_statistics_button.setEnabled(
            not busy and bool(self.workspace.project.items(ObjectKind.RESULT))
        )
        self.view.echo_combo.setEnabled(loaded)
        self.view.map_combo.setEnabled(self.workspace.run_id is not None)
        for button in [
            *self.view.tool_buttons.values(),
            self.view.reset_button,
            self.view.levels_button,
        ]:
            button.setEnabled(loaded or has_map)

    def _start_task(self, operation, handler, message, *, cancellable=False, panel=None):
        if self.task is not None:
            return
        self._handler = handler
        self._task_panel = panel
        self.task = Task(operation, self)
        self.task.succeeded.connect(self._receive_result)
        self.task.failed.connect(self._show_error)
        self.task.cancelled.connect(self._task_cancelled)
        self.task.progress.connect(self._progress_changed)
        self.task.finished.connect(self._finish_task)
        self.view.cancel_button.setVisible(cancellable and panel is None)
        if panel is None:
            self.view.progress.setRange(0, 0)
            self.view.cancel_button.setEnabled(True)
        else:
            panel.progress.setRange(0, 0)
            panel.cancel_button.setEnabled(True)
            panel.progress_controls.show()
        self._task_message(message)
        self._update_controls()
        if panel is not None:
            panel.cancel_button.setFocus()
        self.task.start()

    def _receive_result(self, result):
        self._handler(result)

    def _finish_task(self):
        task, self.task = self.task, None
        panel, self._task_panel = self._task_panel, None
        if panel is not None:
            panel.progress_controls.hide()
        self._handler = None
        task.deleteLater()
        self.view.progress.setRange(0, 100)
        self.view.progress.setValue(0)
        self.view.cancel_button.hide()
        self._update_controls()
        if self._close_pending:
            self._after_task = None
            self.close()
        elif self._after_task is not None:
            callback, self._after_task = self._after_task, None
            callback()

    def _progress_changed(self, completed, total):
        progress = self.view.progress
        if self._task_panel is not None:
            if not completed:
                return
            progress = self._task_panel.progress
        progress.setRange(0, 100)
        progress.setValue(round(completed * 100 / total) if total else 100)

    def _task_message(self, message):
        if self._task_panel is not None:
            self._task_panel.feedback.setText(message)
            self._task_panel.feedback.setToolTip("")
        else:
            self.statusBar().showMessage(message)

    def _task_cancelled(self):
        self._task_message("Processing cancelled. No partial result was published.")

    def _show_error(self, message):
        self._task_message("The operation could not be completed. Check the input and parameters.")
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Check operation")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(message)
        dialog.exec()

    def open_nifti(self):
        if self.task is not None:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import NIfTI datasets",
            "",
            "NIfTI (*.nii *.nii.gz)",
        )
        if not paths:
            return
        self._start_task(
            lambda progress, cancelled: [
                (Path(path).name, load_acquisition(path)) for path in paths
            ],
            self._review_import_when_idle,
            "Reading NIfTI images and acquisition metadata…",
        )

    def open_dicom(self):
        if self.task is not None:
            return
        path = QFileDialog.getExistingDirectory(self, "Select a folder containing DICOM MR series")
        if path:

            def read_series(progress, cancelled):
                items = []
                for acquisition in load_dicom_acquisitions(path):
                    name = acquisition.metadata.get("SeriesDescription") or "DICOM series"
                    component = acquisition.metadata["ComplexImageComponent"]
                    if component != "MAGNITUDE":
                        name += f" · {component.title()}"
                    items.append((name, acquisition))
                return items

            self._start_task(
                read_series,
                self._review_import_when_idle,
                "Reading DICOM series and checking their geometry…",
            )

    def _review_import_when_idle(self, items):
        self._after_task = lambda: self.project_actions.review_import(items)

    def set_series(self, series, source_label, mask=None):
        self.workspace.replace(series, source_label, mask)
        self.display_dataset()
        if mask is not None:
            self.display_mask(created=True)
        else:
            self.project_actions.refresh(changed=True)

    def set_acquisition(self, acquisition, label):
        node = self.workspace.project.add_dataset(acquisition, label)
        self.workspace.activate_dataset(node.id)
        self.display_dataset()
        self.project_actions.refresh(changed=True)

    def display_dataset(self, keep_analysis=False):
        self.preparation_actions.clear_preview(redraw=False)
        acquisition = self.workspace.acquisition
        if acquisition is None:
            return
        self.selected = None
        self._active_probe = None
        self.clear_roi_draft()
        self.view.segmentation_panel.preview_active = False
        self.cursor_ijk = tuple(size // 2 for size in acquisition.shape)
        self.view.source_view.show_empty("Loading acquisition…")
        self.view.plane_i_view.show_empty("Loading acquisition…")
        self.view.plane_j_view.show_empty("Loading acquisition…")
        self.view.confirm_sequence.setChecked(False)
        self.view.set_source_label(
            f"{self.workspace.label} · revision {self.workspace.dataset_revision}"
        )
        shape = " × ".join(str(value) for value in acquisition.shape)
        spacing = np.linalg.norm(acquisition.affine[:3, :3], axis=0)
        parameters = "\n".join(
            f"{key}: " + ", ".join(f"{v:g}" for v in values[:20])
            for key, values in acquisition.parameters.items()
        )
        self.view.metadata.setText(
            f"Matrix: {shape}\nVoxel: {spacing[0]:g} × {spacing[1]:g} × {spacing[2]:g} mm"
        )
        self.view.metadata.setToolTip(
            f"{acquisition.source_format}\n{self.view.metadata.text()}\n"
            f"Observations: {acquisition.observation_count}\n{parameters}"
        )
        self.view.echo_combo.blockSignals(True)
        self.view.echo_combo.clear()
        for index in range(acquisition.observation_count):
            self.view.echo_combo.addItem(
                f"{index + 1} / {acquisition.observation_count} · "
                f"{acquisition.observation_label(index)}"
            )
        self.view.echo_combo.blockSignals(False)
        for viewer in (
            self.view.source_view,
            self.view.plane_i_view,
            self.view.plane_j_view,
            self.view.map_view,
        ):
            viewer.set_plane_labels(nib.aff2axcodes(acquisition.affine))
        self.view.metric_labels[0].setText(f"{acquisition.observation_count} observations")
        self.view.segmentation_panel.set_threshold_domain(
            acquisition.observations[..., 0], reset=True
        )
        self.view.mask_label.setText(self.mask_description())
        if not keep_analysis:
            self.invalidate()
        self._update_controls()
        self.render()
        self.project_actions.refresh()
        # Fit after Qt has laid out the newly loaded image canvases.
        QTimer.singleShot(0, self.reset_views)
        self.statusBar().showMessage(
            "Acquisition selected. Original data are preserved; "
            "derived objects remain in the project."
        )

    def mask_description(self):
        if self.workspace.mask_id is None:
            return "Region: full volume"
        node = self.workspace.project.get(self.workspace.mask_id)
        return (
            f"Region: {node.name} · revision {self.workspace.mask_revision} · "
            f"{np.count_nonzero(self.workspace.mask):,} voxels · "
            f"shared across {self.workspace.acquisition.observation_count} image(s)"
        )

    def display_mask(self, *, created=False):
        if created and self.workspace.stage == "preparation":
            browser = self.view.prepared_browser
            browser.populate(self.workspace.project)
            browser.select_object(self.workspace.mask_id)
        self.view.mask_label.setText(self.mask_description())
        self.invalidate()
        self.project_actions.refresh(changed=created)

    def _mask_selected(self):
        item = self.view.prepared_browser.currentItem()
        return (
            self.workspace.mask_id is not None
            and item is not None
            and item.isSelected()
            and item.data(0, Qt.ItemDataRole.UserRole) == self.workspace.mask_id
        )

    def hide_mask(self):
        if (
            self.workspace.stage != "preparation"
            or self.task is not None
            or not self._mask_selected()
        ):
            return
        browser = self.view.prepared_browser
        with QSignalBlocker(browser):
            browser.clearSelection()
            browser.setCurrentItem(None)
        self.render()

    def open_mask(self):
        if self.task is not None or self.workspace.acquisition is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open binary mask",
            "",
            "NIfTI (*.nii *.nii.gz)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if path:
            self._start_task(
                lambda progress, cancelled: load_mask(path, self.workspace.acquisition),
                self._set_mask,
                "Checking mask and geometry…",
            )

    def _set_mask(self, mask):
        self.workspace.set_mask(mask)
        self.display_mask(created=True)
        self.statusBar().showMessage(
            "Segmentation imported. It can be reused in Quantification and Quantitative Analysis."
        )

    def clear_mask(self):
        if self.task is not None:
            return
        self.workspace.set_mask(None)
        self.view.input_browser.setCurrentItem(None)
        self.display_mask()

    def invalidate(self):
        self._active_probe = None
        self.workspace.invalidate()
        self.view.map_combo.blockSignals(True)
        self.view.map_combo.clear()
        self.view.map_combo.blockSignals(False)
        self.view.metric_labels[1].setText("—")
        self.view.metric_labels[2].setText("—")
        self.view.report_view.setPlainText(
            "No active fitting result. Previous fits are available in Parametric maps."
        )
        self._update_controls()
        self.render()

    def fitting_options(self):
        return FitOptions(
            self.view.min_t2.value(),
            self.view.max_t2.value(),
            self.view.threshold.value(),
            loss=self.view.solver_combo.currentData(),
            max_nfev=self.view.max_evaluations.value(),
            initial_t2_ms=self.view.initial_time.value() or None,
            initial_s0=self.view.initial_s0.value() or None,
            robust_scale=self.view.robust_scale.value(),
        )

    def model_changed(self):
        model = MODELS[self.view.model_combo.currentData()]
        self.view.equation_label.setText(model.equation)
        self.view.confirm_sequence.setText(model.acquisition_confirmation)
        self.view.confirm_sequence.setChecked(False)
        self.view.min_t2.setValue(model.default_bounds[0])
        self.view.max_t2.setValue(model.default_bounds[1])
        self.view.run_button.setText(f"Fit {model.estimated_parameter}")
        self.invalidate()

    def run_analysis(self):
        if not self.view.run_button.isEnabled():
            return
        acquisition, mask, options = (
            self.workspace.acquisition,
            self.workspace.mask,
            self.fitting_options(),
        )
        model_id = self.view.model_combo.currentData()
        self._start_task(
            lambda progress, cancelled: fit_acquisition(
                acquisition,
                model_id,
                mask=mask,
                options=options,
                progress=progress,
                cancelled=cancelled,
            ),
            self._analysis_ready,
            "Fitting quantitative model…",
            cancellable=True,
        )

    def probe_fit(self, mean_roi=False):
        if self.task is not None or self.workspace.series is None:
            return
        voxel = self.cursor_ijk if self.selected is not None else None
        acquisition, options = self.workspace.acquisition, self.fitting_options()
        model_id, mask = self.view.model_combo.currentData(), self.workspace.mask

        def completed(result):
            signal, analysis = result
            title = "Mean ROI signal fit" if mean_roi else f"Voxel {voxel} test fit"
            self._active_probe = (acquisition, signal, analysis, title, mean_roi)
            self.view.decay_view.show_signal(acquisition, signal, analysis, title)
            self.view.residual_view.show_signal(acquisition, signal, analysis, title)
            self.view.inspection_tabs.setCurrentWidget(self.view.decay_view)
            self.statusBar().showMessage(
                "Local test only. No parametric maps were generated. "
                + analysis.report["fit_scope"]
            )

        self._start_task(
            lambda progress, cancelled: probe_signal(
                acquisition,
                model_id,
                voxel=None if mean_roi else voxel,
                mask=mask if mean_roi else None,
                options=options,
            ),
            completed,
            "Testing fitting configuration…",
        )

    def _analysis_ready(self, analysis, publish=True):
        self._active_probe = None
        if publish:
            self.workspace.publish(analysis)
        else:
            self.workspace.analysis = analysis
        analysis = self.workspace.analysis
        summary = analysis.report["summary"]
        valid = summary["status_counts"]["valid"]
        selected = (
            int(np.count_nonzero(self.workspace.mask))
            if self.workspace.mask is not None
            else int(np.prod(self.workspace.acquisition.shape))
        )
        self.view.metric_labels[1].setText(f"{valid / selected * 100 if selected else 0:.1f}%")
        median = summary.get("median_t2star_ms", summary.get("median_t2_ms"))
        self.view.metric_labels[2].setText(
            f"{median:.1f} ms" if median is not None else "No valid fit"
        )
        self.view.report_view.setPlainText(quality_text(analysis))
        selected_map = self.workspace.map_id
        self.view.map_combo.blockSignals(True)
        self.view.map_combo.clear()
        for node in self.workspace.project.maps_for_run(self.workspace.run_id):
            self.view.map_combo.addItem(
                f"{node.name} ({node.payload.unit})" if node.payload.unit else node.name, node.id
            )
        self.view.map_combo.setCurrentIndex(max(0, self.view.map_combo.findData(selected_map)))
        self.view.map_combo.blockSignals(False)
        stale = self.workspace.project.is_stale(self.workspace.run_id)
        self.statusBar().showMessage(
            f"{'Outdated inputs' if stale else 'Analysis complete'} · {valid:,} valid voxels. "
            "Results available in Parametric maps."
        )
        self.project_actions.refresh(changed=publish)
        self.render()

    def cancel_task(self):
        if self.task is not None:
            self.task.requestInterruption()
            panel = self._task_panel or self.view
            panel.cancel_button.setEnabled(False)
            self._task_message("Cancelling the current operation…")

    def export_results(self):
        if self.task is not None or self.workspace.analysis is None:
            return
        parent = QFileDialog.getExistingDirectory(
            self, "Select a results folder", options=QFileDialog.Option.DontUseNativeDialog
        )
        if not parent:
            return
        name = "easyqmr-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output = Path(parent) / name
        analysis = self.workspace.analysis
        self._start_task(
            lambda progress, cancelled: export_analysis(analysis, output),
            lambda path: self.statusBar().showMessage(f"Analysis exported: {path}"),
            "Exporting maps and report…",
        )

    def select_voxel(self, x, y):
        if self.cursor_ijk is not None:
            self._set_cursor((x, y, self.cursor_ijk[2]))

    def select_observation(self, index):
        self.preparation_actions.clear_preview()
        if self.view.source_view.mode in DRAW_TOOLS:
            self.clear_roi_draft()
        acquisition = self.workspace.acquisition
        if acquisition is not None and index >= 0:
            self.view.segmentation_panel.set_threshold_domain(acquisition.observations[..., index])
        self.render()
        self._update_controls()
        mask_selected = (
            self.workspace.stage == "quantification" and self.workspace.mask_id is not None
        )
        if self.workspace.dataset_id is not None and not mask_selected:
            self.view.dataset_browser.select_object(self.workspace.dataset_id, observation=index)

    def render(self):
        self.project_actions.update_viewers()
        acquisition = self.workspace.acquisition
        if acquisition is None:
            return
        observation = max(0, self.view.echo_combo.currentIndex())
        volume = acquisition.observations[..., observation]
        source = volume[:, :, self.cursor_ijk[2]]
        finite = source[np.isfinite(source)]
        maximum = max(float(np.percentile(finite, 99)), 1e-10) if finite.size else 1
        signed = acquisition.metadata.get("ComplexImageComponent", "MAGNITUDE") != "MAGNITUDE"
        minimum = min(0.0, float(np.percentile(finite, 1))) if signed and finite.size else 0.0
        units = (
            acquisition.metadata.get("DICOMIntensityUnit", "Intensity") if signed else "Intensity"
        )
        mask_node = self.workspace.project.versions.get(
            (self.workspace.mask_id, self.workspace.mask_revision)
        )
        mask_color = QColor(mask_node.payload.color if mask_node else "#5ec7b8").getRgbF()[:3]
        show_mask = self.workspace.stage != "preparation" or self._mask_selected()
        for viewer in (self.view.source_view, self.view.plane_i_view, self.view.plane_j_view):
            axis = viewer.plane_axis
            position = self.cursor_ijk[axis]
            plane, transform = acquisition_plane(volume, acquisition.affine, axis, position)
            mask = None
            if show_mask and self.workspace.mask is not None:
                mask, _ = acquisition_plane(self.workspace.mask, acquisition.affine, axis, position)
            remaining = [value for value in range(3) if value != axis]
            crosshair = tuple(self.cursor_ijk[value] for value in remaining)
            title = "Source"
            limits = (minimum, maximum)
            preview = self.project_actions.preview_for_plane(axis, position, observation)
            preparation = self.preparation_actions.display_plane(plane, axis, position)
            if preparation is not None:
                plane, display_limits, title, preview = preparation
                limits = display_limits or limits
                mask = None
            viewer.show_image(
                plane,
                transform,
                title=title,
                limits=limits,
                units="Display comparison"
                if preparation is not None and preparation[1] is not None
                else units,
                selected=crosshair,
                mask=mask,
                mask_color=mask_color,
                preview=preview,
            )
            if preparation is not None and preparation[1] is not None:
                viewer.scale_label.setText(
                    "Display comparison · intensities scaled for viewing only"
                )
            viewer.slice_label.setText(f"{position + 1} / {acquisition.shape[axis]}")
        map_id = self.view.map_combo.currentData()
        if self.workspace.run_id and any(
            node.id == map_id for node in self.workspace.project.maps_for_run(self.workspace.run_id)
        ):
            self.workspace.map_id = map_id
        node = self.workspace.project.objects.get(self.workspace.map_id)
        if node is None:
            self.view.map_view.show_empty("Select a parametric map from project outputs")
        else:
            payload = node.payload
            key = node.id
            if key not in self.project_actions.display_limits:
                values = payload.values[np.isfinite(payload.values) & payload.valid]
                self.project_actions.display_limits[key] = (
                    0,
                    max(float(np.percentile(values, 98)), 1e-10) if values.size else 1,
                )
            limits = self.project_actions.display_limits[key]
            status = payload.parameter == "Status"
            cmap = (
                "quality"
                if payload.parameter == "R²"
                else "error"
                if payload.parameter == "RMSE"
                else "gray"
                if payload.parameter in ("S0", "Status")
                else "thermal"
            )
            if payload.parameter == "R²":
                limits = (-1, 1)
            axis = self.view.map_view.plane_axis
            position = self.cursor_ijk[axis]
            plane, affine = acquisition_plane(payload.values, payload.affine, axis, position)
            selected = tuple(self.cursor_ijk[value] for value in range(3) if value != axis)
            stale = self.workspace.project.is_stale(node.id)
            self.view.map_view.show_image(
                plane,
                affine,
                title=node.name + (" · Outdated inputs" if stale else ""),
                cmap=cmap,
                limits=limits,
                colorbar=payload.unit or payload.parameter,
                selected=selected,
                statuses=status,
            )
            self.view.map_view.slice_label.setText(f"{position + 1} / {payload.values.shape[axis]}")
        axes = " / ".join(nib.aff2axcodes(acquisition.affine))
        self.view.orientation_label.setText(f"Acquisition plane · volume axes: {axes}")
        if self._active_probe is not None:
            source, signal, probe, title, _ = self._active_probe
            self.view.decay_view.show_signal(source, signal, probe, title)
            self.view.residual_view.show_signal(source, signal, probe, title)
        elif self.selected is not None:
            voxel = self.cursor_ijk
            world = (acquisition.affine @ [*voxel, 1])[:3]
            self.view.orientation_label.setText(
                f"Voxel {voxel} · RAS ({world[0]:.2f}, {world[1]:.2f}, {world[2]:.2f}) mm"
            )
            self.view.decay_view.show_acquisition(acquisition, self.workspace.analysis, voxel)
            self.view.residual_view.show_acquisition(acquisition, self.workspace.analysis, voxel)
        else:
            self.view.decay_view.show_empty()
            self.view.residual_view.show_empty()

    def closeEvent(self, event):
        if self.task is not None:
            self._close_pending = True
            self.task.requestInterruption()
            self.statusBar().showMessage("Waiting for the current operation before closing…")
            event.ignore()
        else:
            if not self.project_actions.confirm_discard():
                event.ignore()
                return
            QApplication.instance().removeEventFilter(self)
            self.view.shutdown()
            event.accept()
