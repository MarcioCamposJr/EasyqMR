"""Native VTK signal plots, styled for a dark quantitative workstation."""

from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from vtkmodules.vtkChartsCore import vtkChart, vtkChartXY, vtkPlotPoints
from vtkmodules.vtkViewsContext2D import vtkContextView

from easyqmr.core.t2 import FitStatus, signal_model
from easyqmr.ui.vtk_canvas import VTKCanvas
from easyqmr.ui.vtk_support import ACCENT, BACKGROUND, MUTED, TEXT, table_data


class ChartPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(180)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 0)
        heading = QHBoxLayout()
        self.heading = heading
        self.title = QLabel("Signal inspection")
        self.title.setObjectName("plotTitle")
        heading.addWidget(self.title, 1)
        observed = QLabel("● Observed")
        self.observed_legend = observed
        observed.setObjectName("observedLegend")
        fitted = QLabel("— T2 model")
        self.fitted_legend = fitted
        fitted.setObjectName("fittedLegend")
        heading.addWidget(observed)
        heading.addWidget(fitted)
        layout.addLayout(heading)
        self.canvas = VTKCanvas(self)
        layout.addWidget(self.canvas, 1)
        self.context = vtkContextView()
        self.context.SetRenderWindow(self.canvas.GetRenderWindow())
        self.context.SetInteractor(self.canvas.GetRenderWindow().GetInteractor())
        self.context.GetRenderer().SetBackground(*BACKGROUND)
        self.chart = vtkChartXY()
        self.chart.SetShowLegend(False)
        self.chart.SetLeftBorder(65)
        self.chart.SetBottomBorder(42)
        self.chart.SetTopBorder(12)
        self.chart.SetRightBorder(18)
        self.context.GetScene().AddItem(self.chart)
        self._tables = []
        for index in range(4):
            axis = self.chart.GetAxis(index)
            axis.GetLabelProperties().SetColor(*MUTED)
            axis.GetLabelProperties().SetFontSize(11)
            axis.GetTitleProperties().SetColor(*TEXT)
            axis.GetTitleProperties().SetFontSize(11)
            axis.GetGridPen().SetColor(48, 52, 57, 255)
            axis.GetPen().SetColor(78, 83, 90, 255)
        self.chart.GetAxis(0).SetTitle("Intensity")
        self.chart.GetAxis(1).SetTitle("Echo time (ms)")
        self.chart.GetAxis(2).SetVisible(False)
        self.chart.GetAxis(3).SetVisible(False)
        self.chart.GetTooltip().GetTextProperties().SetColor(*TEXT)
        self.show_empty()

    def show_empty(self):
        self.chart.ClearPlots()
        self._tables.clear()
        self.title.setText("Select an image voxel to inspect its signal")
        self.observed_legend.hide()
        self.fitted_legend.hide()
        self.canvas.render_scene()

    def shutdown(self):
        self.canvas.shutdown()


class DecayViewer(ChartPanel):
    observation_selected = Signal(int)

    def __init__(self, *, residuals=False):
        self.residuals = residuals
        super().__init__()
        self._point_data = None
        self.canvas.clicked.connect(self._select_observation)

    def show_empty(self):
        self._point_data = None
        super().show_empty()
        if self.residuals:
            self.title.setText("Select a fitted voxel to inspect its residuals")

    def show_acquisition(self, acquisition, analysis, voxel):
        key = (
            "EchoTime"
            if "EchoTime" in acquisition.parameters
            else next(iter(acquisition.parameters), None)
        )
        from easyqmr.core.acquisition import PARAMETERS

        name, unit = PARAMETERS.get(key, (key or "Observation", ""))
        x = acquisition.parameters[key] if key else np.arange(1, acquisition.observation_count + 1)
        proxy = SimpleNamespace(echo_times_ms=x, data=acquisition.observations)
        self.show_voxel(proxy, analysis if key == "EchoTime" else None, voxel)
        self.chart.GetAxis(1).SetTitle(f"{name} ({unit})" if unit else name)
        if self.chart.GetNumberOfPlots():
            value = "Residual" if self.residuals else "Signal"
            self.chart.GetPlot(0).SetTooltipLabelFormat(f"{name}: %x {unit}\n{value}: %y")
        self.canvas.render_scene()

    def show_signal(self, acquisition, signal, analysis, title):
        proxy = SimpleNamespace(
            echo_times_ms=acquisition.parameters["EchoTime"],
            data=np.asarray(signal).reshape(1, 1, 1, -1),
        )
        self.show_voxel(proxy, analysis, (0, 0, 0))
        self.title.setText(title + " · " + self.title.text().split("    ", 1)[-1])

    def show_voxel(self, series, analysis, voxel):
        if self.residuals and (
            analysis is None or analysis.result.status[voxel] != FitStatus.VALID
        ):
            self.show_empty()
            return
        self.chart.ClearPlots()
        self._tables.clear()
        self.observed_legend.show()
        self.fitted_legend.hide()
        times, data = series.echo_times_ms, series.data[voxel]
        self.chart.GetAxis(0).SetTitle("Residual (a.u.)" if self.residuals else "Intensity")
        self.observed_legend.setText("● Observed − model" if self.residuals else "● Observed")
        if self.residuals:
            result = analysis.result
            data = data - signal_model(times, result.s0[voxel], result.t2_ms[voxel])
        finite = np.isfinite(times) & np.isfinite(data)
        self._point_data = (times[finite], data[finite], np.flatnonzero(finite))
        self.chart.GetAxis(1).SetTitle("Echo time (ms)")
        observed = table_data(TE=times[finite], Signal=data[finite])
        self._tables.append(observed)
        points = self.chart.AddPlot(vtkChart.POINTS)
        points.SetInputData(observed, 0, 1)
        points.SetColor(226, 178, 119, 255)
        points.SetMarkerStyle(vtkPlotPoints.CIRCLE)
        points.SetMarkerSize(7)
        points.SetTooltipLabelFormat("TE: %x ms\nSignal: %y")
        title = f"Voxel {voxel} · original signal"
        if analysis is not None:
            result = analysis.result
            status = FitStatus(int(result.status[voxel]))
            if status == FitStatus.VALID:
                self.fitted_legend.show()
                t2, s0 = result.t2_ms[voxel], result.s0[voxel]
                line = np.linspace(min(times), max(times), 200)
                fitted = table_data(
                    TE=line,
                    Model=np.zeros_like(line) if self.residuals else signal_model(line, s0, t2),
                )
                self._tables.append(fitted)
                curve = self.chart.AddPlot(vtkChart.LINE)
                curve.SetInputData(fitted, 0, 1)
                curve.SetColor(*[round(channel * 255) for channel in ACCENT], 255)
                curve.SetWidth(2)
                curve.SetTooltipLabelFormat(
                    "TE: %x ms\nReference: 0" if self.residuals else "TE: %x ms\nModel: %y"
                )
                parameter = analysis.report.get("estimated_parameter", "T2")
                self.fitted_legend.setText(
                    "— Zero reference" if self.residuals else f"— {parameter} model"
                )
                title = (
                    f"Voxel {voxel}    {parameter} {t2:.1f} ms    S₀ {s0:.4g}    "
                    f"RMSE {result.rmse[voxel]:.4g}    R² {result.r_squared[voxel]:.4f}"
                )
            else:
                names = {
                    FitStatus.EXCLUDED: "excluded",
                    FitStatus.INVALID_SIGNAL: "invalid signal",
                    FitStatus.NON_DECAYING: "non-decaying signal",
                    FitStatus.FIT_FAILED: "fit failed",
                    FitStatus.AT_BOUND: "fit bound reached",
                }
                title = f"Voxel {voxel} · {names[status]}"
        self.title.setText(title)
        self.chart.RecalculateBounds()
        self.canvas.render_scene()

    def _select_observation(self, x, y):
        if self._point_data is None or not len(self._point_data[0]):
            return
        xs, ys, indices = self._point_data
        x_axis, y_axis = self.chart.GetAxis(1), self.chart.GetAxis(0)
        p0, p1 = x_axis.GetPoint1(), x_axis.GetPoint2()
        q0, q1 = y_axis.GetPoint1(), y_axis.GetPoint2()
        screen_x = p0[0] + (xs - x_axis.GetMinimum()) / max(
            x_axis.GetMaximum() - x_axis.GetMinimum(), 1e-12
        ) * (p1[0] - p0[0])
        screen_y = q0[1] + (ys - y_axis.GetMinimum()) / max(
            y_axis.GetMaximum() - y_axis.GetMinimum(), 1e-12
        ) * (q1[1] - q0[1])
        width, height = self.canvas.GetRenderWindow().GetSize()
        x *= width / max(self.canvas.width(), 1)
        y = (self.canvas.height() - y - 1) * height / max(self.canvas.height(), 1)
        distance = (screen_x - x) ** 2 + (screen_y - y) ** 2
        index = int(np.argmin(distance))
        if distance[index] <= (12 * self.canvas.devicePixelRatioF()) ** 2:
            self.observation_selected.emit(int(indices[index]))


class DistributionViewer(ChartPanel):
    def __init__(self):
        super().__init__()
        self.observed_legend.hide()
        self.fitted_legend.hide()
        self.title.setText("Select a regional analysis to inspect distributions")
        self.chart.GetAxis(0).SetTitle("Voxel count")
        self.chart.GetAxis(1).SetTitle("Parameter value")
        self.unit_combo = QComboBox()
        self.heading.addWidget(self.unit_combo)
        self._result = None
        self.unit_combo.currentIndexChanged.connect(self._unit_changed)

    def show_empty(self):
        self._result = None
        if hasattr(self, "unit_combo"):
            self.unit_combo.blockSignals(True)
            self.unit_combo.clear()
            self.unit_combo.blockSignals(False)
        super().show_empty()
        self.chart.SetShowLegend(False)
        self.title.setText("Select a regional analysis to inspect distributions")

    def _unit_changed(self):
        if self._result is not None:
            self.show_distributions(self._result)

    def show_distributions(self, result):
        if result is not self._result:
            self._result = result
            self.unit_combo.blockSignals(True)
            self.unit_combo.clear()
            for unit in dict.fromkeys(row["unit"] for row in result.rows):
                self.unit_combo.addItem(unit or "Dimensionless", unit)
            self.unit_combo.blockSignals(False)
        unit = self.unit_combo.currentData()
        self.chart.ClearPlots()
        self._tables.clear()
        self.chart.SetShowLegend(True)
        self.chart.GetLegend().GetLabelProperties().SetColor(*TEXT)
        self.chart.GetLegend().GetBrush().SetColor(30, 34, 38, 240)
        self.chart.GetLegend().GetPen().SetColor(62, 69, 76, 255)
        palette = [(94, 199, 184), (226, 178, 119), (174, 151, 217), (142, 185, 225)]
        for index, (row, values) in enumerate(zip(result.rows, result.samples, strict=True)):
            if row["unit"] != unit:
                continue
            if not len(values):
                continue
            counts, edges = np.histogram(values, bins=32)
            table = table_data(Value=np.repeat(edges, 2)[1:-1], Count=np.repeat(counts, 2))
            self._tables.append(table)
            plot = self.chart.AddPlot(vtkChart.LINE)
            plot.SetInputData(table, 0, 1)
            plot.SetColor(*palette[index % len(palette)], 255)
            plot.SetWidth(2)
            plot.SetLabel(f"{row['map']} / {row['region']} ({row['unit']})")
        self.title.setText(f"Regional distributions · {unit or 'dimensionless'} · valid voxels")
        self.chart.RecalculateBounds()
        self.canvas.render_scene()
