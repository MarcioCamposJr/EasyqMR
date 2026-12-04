"""Native VTK signal plots, styled for a dark quantitative workstation."""

import numpy as np
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from vtkmodules.vtkChartsCore import vtkChart, vtkChartXY, vtkPlotPoints
from vtkmodules.vtkViewsContext2D import vtkContextView

from easyqmr.core.t2 import FitStatus, signal_model
from easyqmr.ui.vtk_canvas import VTKCanvas
from easyqmr.ui.vtk_support import ACCENT, BACKGROUND, MUTED, TEXT, table_data


class DecayViewer(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(180)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 0)
        heading = QHBoxLayout()
        self.title = QLabel("Signal inspection")
        self.title.setObjectName("plotTitle")
        heading.addWidget(self.title, 1)
        observed = QLabel("● Observed")
        observed.setObjectName("observedLegend")
        fitted = QLabel("— T2 model")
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
        self.canvas.render_scene()

    def show_voxel(self, series, analysis, voxel):
        self.chart.ClearPlots()
        self._tables.clear()
        times, data = series.echo_times_ms, series.data[voxel]
        finite = np.isfinite(times) & np.isfinite(data)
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
                t2, s0 = result.t2_ms[voxel], result.s0[voxel]
                line = np.linspace(min(times), max(times), 200)
                fitted = table_data(TE=line, Model=signal_model(line, s0, t2))
                self._tables.append(fitted)
                curve = self.chart.AddPlot(vtkChart.LINE)
                curve.SetInputData(fitted, 0, 1)
                curve.SetColor(*[round(channel * 255) for channel in ACCENT], 255)
                curve.SetWidth(2)
                curve.SetTooltipLabelFormat("TE: %x ms\nModel: %y")
                title = f"Voxel {voxel}    T2 {t2:.1f} ms    R² {result.r_squared[voxel]:.4f}"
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

    def shutdown(self):
        self.canvas.shutdown()
