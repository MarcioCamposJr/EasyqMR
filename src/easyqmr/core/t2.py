"""Monoexponential T2 fitting in milliseconds: S(TE) = S0 * exp(-TE / T2)."""

import warnings
from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum

import numpy as np
from scipy.optimize import OptimizeWarning, curve_fit


class FitStatus(IntEnum):
    EXCLUDED = 0
    VALID = 1
    INVALID_SIGNAL = 2
    NON_DECAYING = 3
    FIT_FAILED = 4
    AT_BOUND = 5


class ProcessingCancelled(Exception):
    """Raised cooperatively between voxels; no partial result is published."""


@dataclass(frozen=True)
class FitOptions:
    min_t2_ms: float = 0.1
    max_t2_ms: float = 5000.0
    signal_threshold: float = 0.0
    loss: str = "linear"
    max_nfev: int = 2000
    initial_t2_ms: float | None = None
    initial_s0: float | None = None
    robust_scale: float = 0.05

    def __post_init__(self):
        if not (np.isfinite(self.min_t2_ms) and np.isfinite(self.max_t2_ms)):
            raise ValueError("T2 bounds must be finite.")
        if not 0 < self.min_t2_ms < self.max_t2_ms:
            raise ValueError("T2 bounds must satisfy 0 < minimum < maximum.")
        if not np.isfinite(self.signal_threshold) or self.signal_threshold < 0:
            raise ValueError("Signal threshold must be finite and nonnegative.")
        if self.loss not in ("linear", "soft_l1", "huber"):
            raise ValueError("Unsupported least-squares loss.")
        if (
            not isinstance(self.max_nfev, int)
            or isinstance(self.max_nfev, bool)
            or self.max_nfev < 1
        ):
            raise ValueError("Maximum evaluations must be a positive integer.")
        if not np.isfinite(self.robust_scale) or self.robust_scale <= 0:
            raise ValueError("Robust scale must be a positive fraction of the voxel signal scale.")
        if (
            self.initial_t2_ms is not None
            and not self.min_t2_ms < self.initial_t2_ms < self.max_t2_ms
        ):
            raise ValueError("Initial relaxation time must lie strictly inside the fitting bounds.")
        if self.initial_s0 is not None and (
            not np.isfinite(self.initial_s0) or self.initial_s0 <= 0
        ):
            raise ValueError("Initial S0 must be finite and positive.")


@dataclass(frozen=True)
class T2Result:
    t2_ms: np.ndarray
    s0: np.ndarray
    r_squared: np.ndarray
    rmse: np.ndarray
    status: np.ndarray
    echo_times_ms: np.ndarray
    options: FitOptions

    def summary(self) -> dict:
        counts = {
            status.name.lower(): int(np.count_nonzero(self.status == status))
            for status in FitStatus
        }
        values = self.t2_ms[self.status == FitStatus.VALID]
        return {
            "voxel_count": int(self.status.size),
            "status_counts": counts,
            "median_t2_ms": float(np.median(values)) if values.size else None,
        }


def signal_model(echo_times_ms, s0, t2_ms):
    return s0 * np.exp(-np.asarray(echo_times_ms, dtype=np.float64) / t2_ms)


def validate_echo_times(echo_times_ms, echo_count: int) -> np.ndarray:
    times = np.asarray(echo_times_ms, dtype=np.float64)
    if times.ndim != 1 or times.size != echo_count or times.size < 3:
        raise ValueError("Provide at least three echo times, one per image.")
    if not np.all(np.isfinite(times)) or np.any(times <= 0):
        raise ValueError("Echo times must be finite, positive values in milliseconds.")
    if np.unique(times).size != times.size:
        raise ValueError("Echo times must be distinct; repeated echoes require explicit averaging.")
    return times


def fit_t2(
    data,
    echo_times_ms,
    *,
    mask=None,
    options: FitOptions | None = None,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> T2Result:
    """Fit echo-first data, preserving spatial axes and original signal scale.

    Invalid/excluded outputs are NaN, with the reason in ``status``. R² can be
    negative and is descriptive, not a claim of accuracy. No offset or noise
    correction is fitted. All echoes must have finite, strictly positive signal.
    """
    options = options or FitOptions()
    data = np.asarray(data, dtype=np.float64)
    if data.ndim < 2 or any(size == 0 for size in data.shape):
        raise ValueError("Data must have shape (echo, spatial...) with nonempty axes.")
    times = validate_echo_times(echo_times_ms, data.shape[0])
    order = np.argsort(times)
    times, data = times[order], data[order]
    spatial_shape = data.shape[1:]
    if mask is None:
        mask = np.ones(spatial_shape, dtype=bool)
    else:
        mask = np.asarray(mask)
        if mask.shape != spatial_shape or mask.dtype != np.bool_:
            raise ValueError("Mask must be boolean and match the spatial shape exactly.")

    maps = [np.full(spatial_shape, np.nan) for _ in range(4)]
    t2_map, s0_map, r2_map, rmse_map = [item.reshape(-1) for item in maps]
    status = np.full(spatial_shape, FitStatus.EXCLUDED, dtype=np.uint8)
    flat_status = status.reshape(-1)
    voxels = data.reshape(data.shape[0], -1)
    selected = np.flatnonzero(mask)
    if progress:
        progress(0, len(selected))

    for completed, index in enumerate(selected, start=1):
        if cancelled and cancelled():
            raise ProcessingCancelled("Processing cancelled.")
        y = voxels[:, index]
        if not np.all(np.isfinite(y)) or np.any(y <= 0):
            flat_status[index] = FitStatus.INVALID_SIGNAL
        elif y[0] <= options.signal_threshold:
            flat_status[index] = FitStatus.EXCLUDED
        else:
            # One shared scale per voxel improves conditioning without changing decay.
            scale = float(np.max(y))
            normalized = y / scale
            slope, intercept = np.polyfit(times, np.log(normalized), 1)
            if slope >= 0 or np.ptp(normalized) <= np.finfo(float).eps * 10:
                flat_status[index] = FitStatus.NON_DECAYING
            else:
                initial_t2 = float(
                    np.clip(
                        -1 / slope,
                        np.nextafter(options.min_t2_ms, options.max_t2_ms),
                        np.nextafter(options.max_t2_ms, options.min_t2_ms),
                    )
                )
                initial_s0 = float(np.exp(np.clip(intercept, -100, 100)))
                if options.initial_t2_ms is not None:
                    initial_t2 = options.initial_t2_ms
                if options.initial_s0 is not None:
                    initial_s0 = options.initial_s0 / scale
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("error", OptimizeWarning)
                        params, _ = curve_fit(
                            signal_model,
                            times,
                            normalized,
                            p0=(initial_s0, initial_t2),
                            bounds=((0, options.min_t2_ms), (np.inf, options.max_t2_ms)),
                            x_scale=(max(initial_s0, 1), initial_t2),
                            max_nfev=options.max_nfev,
                            loss=options.loss,
                            f_scale=options.robust_scale,
                        )
                    amplitude, t2 = params
                    at_bound = np.isclose(t2, options.min_t2_ms, rtol=1e-4) or np.isclose(
                        t2, options.max_t2_ms, rtol=1e-4
                    )
                    if not np.all(np.isfinite(params)):
                        flat_status[index] = FitStatus.FIT_FAILED
                    elif at_bound:
                        flat_status[index] = FitStatus.AT_BOUND
                    else:
                        residual = normalized - signal_model(times, amplitude, t2)
                        ss_res = float(np.sum(residual**2))
                        ss_total = float(np.sum((normalized - np.mean(normalized)) ** 2))
                        t2_map[index], s0_map[index] = t2, amplitude * scale
                        r2_map[index] = 1 - ss_res / ss_total
                        rmse_map[index] = np.sqrt(ss_res / len(times)) * scale
                        flat_status[index] = FitStatus.VALID
                except (RuntimeError, ValueError, FloatingPointError, OptimizeWarning):
                    flat_status[index] = FitStatus.FIT_FAILED
        if progress and (completed % 128 == 0 or completed == len(selected)):
            progress(completed, len(selected))

    return T2Result(*maps, status, times, options)
