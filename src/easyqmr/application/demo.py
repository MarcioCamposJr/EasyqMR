"""Deterministic synthetic demonstration; never presented as a clinical examination."""

import numpy as np

from easyqmr.core.t2 import signal_model
from easyqmr.io.series import EchoSeries


def create_demo() -> tuple[EchoSeries, np.ndarray]:
    x, y, z = np.mgrid[-1:1:64j, -1:1:64j, -1:1:4j]
    radius = (x / 0.8) ** 2 + (y / 0.9) ** 2 + (z / 3) ** 2
    mask = radius < 1
    t2 = np.where(radius < 0.60, 75.0, 105.0)
    ventricles = ((x - 0.12) / 0.12) ** 2 + (y / 0.35) ** 2 < 1
    ventricles |= ((x + 0.12) / 0.12) ** 2 + (y / 0.35) ** 2 < 1
    t2[ventricles] = 1100
    times = np.array([10.0, 25.0, 40.0, 60.0, 85.0, 115.0])
    signal = signal_model(times, 1000, t2[..., None])
    signal += np.random.default_rng(42).normal(0, 4, signal.shape)
    signal[~mask] = 0
    affine = np.diag([1.5, 1.5, 4.0, 1.0])
    return EchoSeries(signal, affine, times, (), "Synthetic demonstration"), mask
