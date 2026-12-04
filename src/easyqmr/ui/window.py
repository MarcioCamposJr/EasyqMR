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
        self.setWindowTitle("EasyqMR · Estação de pesquisa quantitativa")
        self.resize(1380, 920)
        self.setMinimumSize(1024, 720)
        self.view = WorkspaceView(self)
        self.setCentralWidget(self.view)
        self._build_menu()
        self._update_controls()
        self.statusBar().showMessage("Pronto · abra uma aquisição ou explore os dados sintéticos.")

    def _build_menu(self):
        menu = self.menuBar().addMenu("Arquivo")
        for title, shortcut, callback in [
            ("Abrir NIfTI…", "Ctrl+O", self.open_nifti),
            ("Abrir DICOM…", "Ctrl+D", self.open_dicom),
            ("Exportar análise…", "Ctrl+E", self.export_results),
        ]:
            action = QAction(title, self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            menu.addAction(action)
        about = self.menuBar().addMenu("Ajuda")
        action = about.addAction("Sobre o EasyqMR")
        action.triggered.connect(
            lambda: QMessageBox.information(
                self,
                "EasyqMR",
                f"EasyqMR {__version__}\nInbrain Lab\n\n"
                "Mapeamento quantitativo T2 para pesquisa.\nNão validado para diagnóstico.\n\n"
                "TE e T2 em milissegundos; R² não constitui validação clínica.",
            )
        )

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

    def _start_task(self, operation, handler, message, *, cancellable=False):
        if self.task is not None:
            return
        self._handler = handler
        self.task = Task(operation, self)
        self.task.succeeded.connect(self._receive_result)
        self.task.failed.connect(self._show_error)
        self.task.cancelled.connect(
            lambda: self.statusBar().showMessage(
                "Processamento cancelado. Nenhum resultado parcial foi publicado."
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
            "A operação não foi concluída. Confira os dados e os parâmetros."
        )
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Verificar operação")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(message)
        dialog.exec()

    def open_nifti(self):
        if self.task is not None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir NIfTI multi-eco", "", "NIfTI (*.nii *.nii.gz)"
        )
        if not path:
            return
        text, accepted = QInputDialog.getText(
            self,
            "Tempos de eco",
            "TE em ms, na ordem dos volumes, separados por espaço.\n"
            "Deixe vazio para usar EchoTime do JSON adjacente (em segundos).",
        )
        if not accepted:
            return
        try:
            times = [float(value) for value in text.split()] if text.strip() else None
        except ValueError:
            self._show_error("Use tempos de eco numéricos separados por espaço e ponto decimal.")
            return
        self._start_task(
            lambda progress, cancelled: load_nifti(path, times),
            lambda series: self.set_series(series, Path(path).name),
            "Importando NIfTI…",
        )

    def open_dicom(self):
        if self.task is not None:
            return
        path = QFileDialog.getExistingDirectory(self, "Selecionar uma série DICOM clássica")
        if path:
            self._start_task(
                lambda progress, cancelled: load_dicom(path),
                lambda series: self.set_series(series, "Série DICOM"),
                "Conferindo série e geometria DICOM…",
            )

    def open_demo(self):
        if self.task is not None:
            return
        series, mask = create_demo()
        self.set_series(series, "Demonstração · dados inteiramente sintéticos", mask=mask)
        self.view.confirm_sequence.setChecked(True)

    def set_series(self, series, source_label, mask=None):
        self.workspace.replace(series, source_label, mask)
        self.view.confirm_sequence.setChecked(False)
        self.selected = None
        self.view.source_label.setText(source_label)
        shape = " × ".join(str(value) for value in series.shape)
        spacing = np.linalg.norm(series.affine[:3, :3], axis=0)
        times = ", ".join(f"{value:g}" for value in series.echo_times_ms)
        self.view.metadata.setText(
            f"{series.source_format}\nMatriz: {shape}\n"
            f"Voxel: {spacing[0]:g} × {spacing[1]:g} × {spacing[2]:g} mm\nTE: {times} ms"
        )
        self.view.mask_label.setText(
            "Região: máscara sintética" if mask is not None else "Região: volume completo"
        )
        self.view.echo_combo.blockSignals(True)
        self.view.echo_combo.clear()
        self.view.echo_combo.addItems(
            [f"Eco {i + 1} · {te:g} ms" for i, te in enumerate(series.echo_times_ms)]
        )
        self.view.echo_combo.blockSignals(False)
        self.view.slice_slider.setRange(0, series.shape[2] - 1)
        self.view.slice_slider.setValue(series.shape[2] // 2)
        self.view.metric_labels[0].setText(f"{series.data.shape[-1]} ecos")
        axes = " / ".join(nib.aff2axcodes(series.affine))
        self.view.orientation_label.setText(
            f"Plano de aquisição · eixos do volume: {axes} · clique para inspecionar um voxel"
        )
        self.invalidate()
        self.statusBar().showMessage(
            "Aquisição carregada. Confira o protocolo, os ecos e a região antes de gerar mapas."
        )

    def open_mask(self):
        if self.task is not None or self.workspace.series is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir máscara binária", "", "NIfTI (*.nii *.nii.gz)"
        )
        if path:
            self._start_task(
                lambda progress, cancelled: load_mask(path, self.workspace.series),
                self._set_mask,
                "Conferindo máscara e geometria…",
            )

    def _set_mask(self, mask):
        self.workspace.set_mask(mask)
        self.view.mask_label.setText(f"Região: máscara binária · {np.count_nonzero(mask):,} voxels")
        self.invalidate()
        self.statusBar().showMessage(
            "Máscara carregada. Gere novamente os mapas para aplicar a região."
        )

    def clear_mask(self):
        if self.task is not None:
            return
        self.workspace.set_mask(None)
        self.view.mask_label.setText("Região: volume completo")
        self.invalidate()

    def invalidate(self):
        self.workspace.invalidate()
        self.view.metric_labels[1].setText("—")
        self.view.metric_labels[2].setText("—")
        self.view.report_view.setPlainText(
            "Análise pendente. Os resultados são invalidados quando os parâmetros "
            "ou a região mudam."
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
            "Ajustando modelo T2…",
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
            f"{median:.1f} ms" if median is not None else "Sem ajuste"
        )
        self.view.report_view.setPlainText(quality_text(analysis))
        self.statusBar().showMessage(
            f"Análise concluída · {valid:,} de {selected:,} voxels na região têm ajuste válido. "
            "Revise os mapas e as curvas."
        )
        self.render()

    def cancel_task(self):
        if self.task is not None:
            self.task.requestInterruption()
            self.view.cancel_button.setEnabled(False)
            self.statusBar().showMessage("Cancelando após o voxel atual…")

    def export_results(self):
        if self.task is not None or self.workspace.analysis is None:
            return
        parent = QFileDialog.getExistingDirectory(self, "Selecionar pasta para os resultados")
        if not parent:
            return
        name = "easyqmr-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output = Path(parent) / name
        analysis = self.workspace.analysis
        self._start_task(
            lambda progress, cancelled: export_analysis(analysis, output),
            lambda path: self.statusBar().showMessage(f"Análise exportada: {path}"),
            "Exportando mapas e relatório…",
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
        echo = max(0, self.view.echo_combo.currentIndex())
        self.view.slice_label.setText(f"Plano {z + 1} / {series.shape[2]}")
        source = series.data[:, :, z, echo]
        finite = source[np.isfinite(source)]
        maximum = max(float(np.percentile(finite, 99)), 1e-10) if finite.size else 1
        self.view.source_view.show_image(
            source,
            series.affine,
            title=f"Sinal · TE {series.echo_times_ms[echo]:g} ms",
            limits=(0, maximum),
            selected=self.selected,
            mask=self.workspace.mask[:, :, z] if self.workspace.mask is not None else None,
        )
        analysis = self.workspace.analysis
        if analysis is None:
            self.view.map_view.show_empty("Confira a aquisição e gere os mapas T2")
        else:
            result = analysis.result
            index = self.view.map_combo.currentIndex()
            if index == 0:
                data, cmap, units = result.t2_ms, "inferno", "T2 (ms)"
                limits = self._map_limits["t2_ms"]
            elif index == 1:
                data, cmap, units, limits = result.r_squared, "viridis", "R²", (-1, 1)
            elif index == 2:
                data, cmap, units = result.rmse, "magma", "RMSE"
                limits = self._map_limits["rmse"]
            else:
                data, cmap, units, limits = result.status, "viridis", "Código de status", None
            self.view.map_view.show_image(
                data[:, :, z],
                series.affine,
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
            self.statusBar().showMessage("Aguardando a operação em andamento para encerrar…")
            event.ignore()
        else:
            event.accept()
