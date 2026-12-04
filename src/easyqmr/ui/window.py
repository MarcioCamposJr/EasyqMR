"""Desktop workflow coordinator. Image adapters and fitting stay in use cases."""

from datetime import datetime
from pathlib import Path

import nibabel as nib
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFileDialog,
    QInputDialog,
    QMainWindow,
    QMessageBox,
)

from easyqmr import __version__
from easyqmr.application.analysis import analyze
from easyqmr.application.demo import create_demo
from easyqmr.application.workspace import Workspace
from easyqmr.core.t2 import FitOptions
from easyqmr.io.dicom import load_dicom
from easyqmr.io.export import export_analysis
from easyqmr.io.nifti import load_nifti
from easyqmr.io.series import load_mask
from easyqmr.ui.layout import WorkspaceView
from easyqmr.ui.presentation import quality_text
from easyqmr.ui.tasks import Task


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.workspace = Workspace()
        self.task = None
        self._handler = None
        self._close_pending = False
        self._map_limits = {}
        self.selected = None
        self.setWindowTitle("EasyqMR · Quantitative MRI workstation")
        self.resize(1380, 920)
        self.setMinimumSize(1024, 720)
        self.view = WorkspaceView(self)
        self.setCentralWidget(self.view)
        self._build_menu()
        self._update_controls()
        self.statusBar().showMessage("Ready · open an acquisition or explore the synthetic demo.")

    def _build_menu(self):
        menu = self.menuBar().addMenu("File")
        for title, shortcut, callback in [
            ("Open NIfTI…", "Ctrl+O", self.open_nifti),
            ("Open DICOM…", "Ctrl+D", self.open_dicom),
            ("Export analysis…", "Ctrl+E", self.export_results),
        ]:
            action = QAction(title, self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            menu.addAction(action)
        about = self.menuBar().addMenu("Help")
        action = about.addAction("About EasyqMR")
        action.triggered.connect(
            lambda: QMessageBox.information(
                self,
                "EasyqMR",
                f"EasyqMR {__version__}\nInbrain Lab\n\n"
                "Quantitative T2 mapping for research.\nNot validated for diagnostic use.\n\n"
                "TE and T2 are in milliseconds; R² does not establish clinical validity.",
            )
        )
        display = self.menuBar().addMenu("View")
        display.addAction(self.view.acquisition_dock.toggleViewAction())
        display.addAction(self.view.inspection_dock.toggleViewAction())

    def set_interaction_mode(self, mode):
        for viewer in (self.view.source_view, self.view.map_view):
            viewer.set_mode(mode)

    def reset_views(self):
        self.view.source_view.reset_view()
        self.view.map_view.apply_camera(self.view.source_view.camera_state())

    def reset_levels(self):
        for viewer in (self.view.source_view, self.view.map_view):
            viewer.reset_levels()

    def step_slice(self, step):
        slider = self.view.slice_slider
        slider.setValue(slider.value() + step)

    def _update_controls(self):
        busy = self.task is not None
        loaded = self.workspace.series is not None
        for widget in [self.view.nifti_button, self.view.dicom_button, self.view.demo_button]:
            widget.setEnabled(not busy)
        self.view.parameter_panel.setEnabled(loaded)
        for widget in [
            self.view.min_t2,
            self.view.max_t2,
            self.view.threshold,
            self.view.confirm_sequence,
            self.view.mask_button,
        ]:
            widget.setEnabled(loaded and not busy)
        self.view.clear_mask_button.setEnabled(
            loaded and not busy and self.workspace.mask is not None
        )
        self.view.run_button.setEnabled(
            loaded
            and not busy
            and self.view.confirm_sequence.isChecked()
            and self.view.min_t2.value() < self.view.max_t2.value()
        )
        self.view.export_button.setEnabled(not busy and self.workspace.analysis is not None)
        self.view.slice_slider.setEnabled(loaded)
        self.view.echo_combo.setEnabled(loaded)
        self.view.map_combo.setEnabled(self.workspace.analysis is not None)
        for button in [
            *self.view.tool_buttons.values(),
            self.view.reset_button,
            self.view.levels_button,
        ]:
            button.setEnabled(loaded)

    def _start_task(self, operation, handler, message, *, cancellable=False):
        if self.task is not None:
            return
        self._handler = handler
        self.task = Task(operation, self)
        self.task.succeeded.connect(self._receive_result)
        self.task.failed.connect(self._show_error)
        self.task.cancelled.connect(
            lambda: self.statusBar().showMessage(
                "Processing cancelled. No partial result was published."
            )
        )
        self.task.progress.connect(self._progress_changed)
        self.task.finished.connect(self._finish_task)
        self.view.progress.setRange(0, 0)
        self.view.cancel_button.setVisible(cancellable)
        self.view.cancel_button.setEnabled(True)
        self.statusBar().showMessage(message)
        self._update_controls()
        self.task.start()

    def _receive_result(self, result):
        self._handler(result)

    def _finish_task(self):
        task, self.task = self.task, None
        self._handler = None
        task.deleteLater()
        self.view.progress.setRange(0, 100)
        self.view.progress.setValue(0)
        self.view.cancel_button.hide()
        self._update_controls()
        if self._close_pending:
            self.close()

    def _progress_changed(self, completed, total):
        self.view.progress.setRange(0, 100)
        self.view.progress.setValue(round(completed * 100 / total) if total else 100)

    def _show_error(self, message):
        self.statusBar().showMessage(
            "The operation could not be completed. Check the input and parameters."
        )
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Check operation")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(message)
        dialog.exec()

    def open_nifti(self):
        if self.task is not None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open multi-echo NIfTI",
            "",
            "NIfTI (*.nii *.nii.gz)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not path:
            return
        text, accepted = QInputDialog.getText(
            self,
            "Echo times",
            "Echo times in ms, in volume order, separated by spaces.\n"
            "Leave blank to use EchoTime from the JSON sidecar (in seconds).",
        )
        if not accepted:
            return
        try:
            times = [float(value) for value in text.split()] if text.strip() else None
        except ValueError:
            self._show_error("Use numeric echo times separated by spaces, with a decimal point.")
            return
        self._start_task(
            lambda progress, cancelled: load_nifti(path, times),
            lambda series: self.set_series(series, Path(path).name),
            "Importing NIfTI…",
        )

    def open_dicom(self):
        if self.task is not None:
            return
        path = QFileDialog.getExistingDirectory(
            self,
            "Select one classic DICOM MR series",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if path:
            self._start_task(
                lambda progress, cancelled: load_dicom(path),
                lambda series: self.set_series(series, "DICOM series"),
                "Checking DICOM series and geometry…",
            )

    def open_demo(self):
        if self.task is not None:
            return
        series, mask = create_demo()
        self.set_series(series, "Demo · entirely synthetic data", mask=mask)
        self.view.confirm_sequence.setChecked(True)

    def set_series(self, series, source_label, mask=None):
        self.workspace.replace(series, source_label, mask)
        self.view.source_view.show_empty("Loading acquisition…")
        self.view.confirm_sequence.setChecked(False)
        self.selected = None
        self.view.source_label.setText(source_label)
        shape = " × ".join(str(value) for value in series.shape)
        spacing = np.linalg.norm(series.affine[:3, :3], axis=0)
        times = ", ".join(f"{value:g}" for value in series.echo_times_ms)
        self.view.metadata.setText(
            f"{series.source_format}\nMatrix: {shape}\n"
            f"Voxel: {spacing[0]:g} × {spacing[1]:g} × {spacing[2]:g} mm\nTE: {times} ms"
        )
        self.view.mask_label.setText(
            "Region: synthetic mask" if mask is not None else "Region: full volume"
        )
        self.view.echo_combo.blockSignals(True)
        self.view.echo_combo.clear()
        self.view.echo_combo.addItems(
            [f"Echo {i + 1} · {te:g} ms" for i, te in enumerate(series.echo_times_ms)]
        )
        self.view.echo_combo.blockSignals(False)
        self.view.slice_slider.setRange(0, series.shape[2] - 1)
        self.view.slice_slider.setValue(series.shape[2] // 2)
        self.view.metric_labels[0].setText(f"{series.data.shape[-1]} echoes")
        axes = " / ".join(nib.aff2axcodes(series.affine))
        self.view.orientation_label.setText(
            f"Acquisition plane · volume axes: {axes} · click to inspect a voxel"
        )
        self.invalidate()
        self.view.source_view.reset_view()
        self.statusBar().showMessage(
            "Acquisition loaded. Check the protocol, echoes and region before fitting."
        )

    def open_mask(self):
        if self.task is not None or self.workspace.series is None:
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
                lambda progress, cancelled: load_mask(path, self.workspace.series),
                self._set_mask,
                "Checking mask and geometry…",
            )

    def _set_mask(self, mask):
        self.workspace.set_mask(mask)
        self.view.mask_label.setText(f"Region: binary mask · {np.count_nonzero(mask):,} voxels")
        self.invalidate()
        self.statusBar().showMessage("Mask loaded. Run the analysis again to apply the region.")

    def clear_mask(self):
        if self.task is not None:
            return
        self.workspace.set_mask(None)
        self.view.mask_label.setText("Region: full volume")
        self.invalidate()

    def invalidate(self):
        self.workspace.invalidate()
        self.view.metric_labels[1].setText("—")
        self.view.metric_labels[2].setText("—")
        self.view.report_view.setPlainText(
            "Analysis pending. Results are invalidated when the parameters or region change."
        )
        self._update_controls()
        self.render()

    def run_analysis(self):
        if not self.view.run_button.isEnabled():
            return
        options = FitOptions(
            self.view.min_t2.value(), self.view.max_t2.value(), self.view.threshold.value()
        )
        series, mask = self.workspace.series, self.workspace.mask
        self._start_task(
            lambda progress, cancelled: analyze(
                series, mask=mask, options=options, progress=progress, cancelled=cancelled
            ),
            self._analysis_ready,
            "Fitting T2 model…",
            cancellable=True,
        )

    def _analysis_ready(self, analysis):
        self.workspace.analysis = analysis
        for name in ("t2_ms", "rmse"):
            data = getattr(analysis.result, name)
            values = data[np.isfinite(data)]
            self._map_limits[name] = (
                0,
                max(float(np.percentile(values, 98)), 1e-10) if values.size else 1,
            )
        summary = analysis.report["summary"]
        valid = summary["status_counts"]["valid"]
        selected = (
            int(np.count_nonzero(self.workspace.mask))
            if self.workspace.mask is not None
            else self.workspace.series.data[..., 0].size
        )
        percentage = valid / selected * 100 if selected else 0
        self.view.metric_labels[1].setText(f"{percentage:.1f}%")
        median = summary["median_t2_ms"]
        self.view.metric_labels[2].setText(
            f"{median:.1f} ms" if median is not None else "No valid fit"
        )
        self.view.report_view.setPlainText(quality_text(analysis))
        self.statusBar().showMessage(
            f"Analysis complete · {valid:,} of {selected:,} selected voxels have a valid fit. "
            "Review the maps and signal curves."
        )
        self.render()
        self.view.map_view.apply_camera(self.view.source_view.camera_state())

    def cancel_task(self):
        if self.task is not None:
            self.task.requestInterruption()
            self.view.cancel_button.setEnabled(False)
            self.statusBar().showMessage("Cancelling after the current voxel…")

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

    def _slice_changed(self):
        self.selected = None
        self.view.decay_view.show_empty()
        self.render()

    def select_voxel(self, x, y):
        self.selected = (x, y)
        self.render()

    def render(self):
        series = self.workspace.series
        if series is None:
            return
        z = self.view.slice_slider.value()
        plane_affine = series.affine.copy()
        plane_affine[:3, 3] += z * series.affine[:3, 2]
        echo = max(0, self.view.echo_combo.currentIndex())
        self.view.slice_label.setText(f"Slice {z + 1} / {series.shape[2]}")
        source = series.data[:, :, z, echo]
        finite = source[np.isfinite(source)]
        maximum = max(float(np.percentile(finite, 99)), 1e-10) if finite.size else 1
        self.view.source_view.show_image(
            source,
            plane_affine,
            title=f"Signal · TE {series.echo_times_ms[echo]:g} ms",
            limits=(0, maximum),
            selected=self.selected,
            mask=self.workspace.mask[:, :, z] if self.workspace.mask is not None else None,
        )
        analysis = self.workspace.analysis
        if analysis is None:
            self.view.map_view.show_empty("Review the acquisition and run T2 fitting")
        else:
            result = analysis.result
            index = self.view.map_combo.currentIndex()
            if index == 0:
                data, cmap, units = result.t2_ms, "thermal", "T2 (ms)"
                limits = self._map_limits["t2_ms"]
            elif index == 1:
                data, cmap, units, limits = result.r_squared, "quality", "R²", (-1, 1)
            elif index == 2:
                data, cmap, units = result.rmse, "error", "RMSE"
                limits = self._map_limits["rmse"]
            else:
                data, cmap, units, limits = result.status, "gray", "Status code", None
            self.view.map_view.show_image(
                data[:, :, z],
                plane_affine,
                title=self.view.map_combo.currentText(),
                cmap=cmap,
                limits=limits,
                colorbar=units,
                selected=self.selected,
                statuses=index == 3,
            )
        if self.selected is not None:
            self.view.decay_view.show_voxel(series, analysis, (*self.selected, z))
        else:
            self.view.decay_view.show_empty()

    def closeEvent(self, event):
        if self.task is not None:
            self._close_pending = True
            self.task.requestInterruption()
            self.statusBar().showMessage("Waiting for the current operation before closing…")
            event.ignore()
        else:
            self.view.shutdown()
            event.accept()
