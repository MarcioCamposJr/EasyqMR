"""Acquisition-plane image display and voxel decay inspection."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.figure import Figure
from PySide6.QtCore import Signal

from easyqmr.core.t2 import FitStatus, signal_model


class ImageViewer(FigureCanvasQTAgg):
    voxel_clicked = Signal(int, int)

    def __init__(self, title):
        self.figure = Figure(facecolor="#101f30", layout="constrained")
        super().__init__(self.figure)
        self.title = title
        self.setMinimumSize(230, 240)
        self._shape = None
        self.mpl_connect("button_press_event", self._click)
        self.show_empty("Importe um volume ou abra a demonstração")

    def show_empty(self, message):
        self.figure.clear()
        self.axes = self.figure.add_subplot()
        self.axes.set_facecolor("#101f30")
        self.axes.set_axis_off()
        self.axes.text(
            0.5,
            0.52,
            self.title,
            color="#d8e5f0",
            fontsize=15,
            ha="center",
            transform=self.axes.transAxes,
        )
        self.axes.text(
            0.5,
            0.42,
            message,
            color="#7890a6",
            fontsize=10,
            ha="center",
            wrap=True,
            transform=self.axes.transAxes,
        )
        self._shape = None
        self.draw_idle()

    def show_image(
        self,
        image,
        affine,
        *,
        title,
        cmap="gray",
        limits=None,
        colorbar=None,
        selected=None,
        statuses=False,
        mask=None,
    ):
        self.figure.clear()
        self.axes = self.figure.add_subplot()
        self.axes.set_facecolor("#101f30")
        aspect = np.linalg.norm(affine[:3, 1]) / np.linalg.norm(affine[:3, 0])
        kwargs = {"cmap": cmap}
        if statuses:
            kwargs = {
                "cmap": ListedColormap(
                    ["#24364a", "#37b9a5", "#e29d49", "#df6a74", "#a88cdd", "#ead675"]
                ),
                "norm": BoundaryNorm(np.arange(-0.5, 6.5), 6),
            }
        elif limits is not None:
            kwargs.update(vmin=limits[0], vmax=limits[1])
        displayed = self.axes.imshow(
            image.T, origin="lower", interpolation="nearest", aspect=aspect, **kwargs
        )
        if mask is not None and np.any(mask) and not np.all(mask):
            self.axes.contour(mask.T, levels=[0.5], colors=["#5bd5c5"], linewidths=0.8)
        self.axes.set_title(title, color="#d8e5f0", fontsize=10, loc="left", pad=14)
        self.axes.set_axis_off()
        if selected is not None:
            self.axes.axvline(selected[0], color="#5bd5c5", linewidth=0.6, alpha=0.7)
            self.axes.axhline(selected[1], color="#5bd5c5", linewidth=0.6, alpha=0.7)
        if colorbar:
            bar = self.figure.colorbar(displayed, ax=self.axes, fraction=0.035, pad=0.04)
            bar.ax.tick_params(colors="#9fb3c6", labelsize=8)
            bar.set_label(colorbar, color="#9fb3c6", fontsize=9)
            bar.outline.set_visible(False)
            if statuses:
                bar.set_ticks(range(6))
        self._shape = image.shape
        self.draw_idle()

    def _click(self, event):
        if event.inaxes != self.axes or self._shape is None or event.xdata is None:
            return
        x, y = int(np.floor(event.xdata + 0.5)), int(np.floor(event.ydata + 0.5))
        if 0 <= x < self._shape[0] and 0 <= y < self._shape[1]:
            self.voxel_clicked.emit(x, y)


class DecayViewer(FigureCanvasQTAgg):
    def __init__(self):
        self.figure = Figure(figsize=(7, 2), facecolor="white", layout="constrained")
        super().__init__(self.figure)
        self.setMinimumHeight(160)
        self.show_empty()

    def show_empty(self):
        self.figure.clear()
        axes = self.figure.add_subplot()
        axes.set_axis_off()
        axes.text(
            0.5,
            0.5,
            "Clique em um voxel para inspecionar o sinal e o ajuste.",
            color="#718397",
            ha="center",
            transform=axes.transAxes,
        )
        self.draw_idle()

    def show_voxel(self, series, analysis, voxel):
        self.figure.clear()
        axes = self.figure.add_subplot()
        times = series.echo_times_ms
        data = series.data[voxel]
        axes.scatter(times, data, s=22, color="#147d70", label="Sinal observado", zorder=3)
        title = f"Voxel {voxel} · sinal original"
        if analysis is not None:
            result = analysis.result
            status = FitStatus(int(result.status[voxel]))
            if status == FitStatus.VALID:
                t2, amplitude = result.t2_ms[voxel], result.s0[voxel]
                line = np.linspace(min(times), max(times), 200)
                axes.plot(
                    line,
                    signal_model(line, amplitude, t2),
                    color="#d88746",
                    label="Ajuste monoexponencial",
                )
                title = f"Voxel {voxel} · T2 {t2:.1f} ms · R² {result.r_squared[voxel]:.4f}"
            else:
                labels = {
                    FitStatus.EXCLUDED: "fora da análise",
                    FitStatus.INVALID_SIGNAL: "sinal inválido",
                    FitStatus.NON_DECAYING: "sem decaimento",
                    FitStatus.FIT_FAILED: "falha de ajuste",
                    FitStatus.AT_BOUND: "limite do ajuste",
                }
                title = f"Voxel {voxel} · {labels[status]}"
        axes.set_title(title, loc="left", fontsize=10, color="#183047")
        axes.set_xlabel("Tempo de eco (ms)", fontsize=9)
        axes.set_ylabel("Intensidade", fontsize=9)
        axes.spines[["top", "right"]].set_visible(False)
        axes.tick_params(labelsize=8, colors="#718397")
        axes.legend(fontsize=8, frameon=False, loc="upper right")
        self.draw_idle()
