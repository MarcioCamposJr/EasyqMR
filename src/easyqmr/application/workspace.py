"""Transient workstation state; input changes invalidate derived results."""

from dataclasses import dataclass

import numpy as np

from easyqmr.application.analysis import Analysis
from easyqmr.io.series import EchoSeries


@dataclass
class Workspace:
    series: EchoSeries | None = None
    mask: np.ndarray | None = None
    analysis: Analysis | None = None
    label: str = "Nenhum volume aberto"

    def replace(self, series: EchoSeries, label: str, mask=None):
        self.series, self.label, self.mask = series, label, mask
        self.invalidate()

    def invalidate(self):
        self.analysis = None

    def set_mask(self, mask):
        self.mask = mask
        self.invalidate()
