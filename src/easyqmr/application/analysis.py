"""Run analysis with explicit parameters and a report of reproducibility information."""

import hashlib
import platform
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np

from easyqmr import __version__
from easyqmr.core.t2 import FitOptions, FitStatus, T2Result, fit_t2
from easyqmr.io.series import EchoSeries


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def array_digest(array) -> str:
    array = np.ascontiguousarray(array)
    digest = hashlib.sha256()
    digest.update(str(array.shape).encode("ascii"))
    digest.update(array.dtype.str.encode("ascii"))
    digest.update(memoryview(array).cast("B"))
    return digest.hexdigest()


@dataclass(frozen=True)
class Analysis:
    result: T2Result
    affine: np.ndarray
    report: dict


def analyze(
    series: EchoSeries,
    *,
    mask=None,
    options: FitOptions | None = None,
    progress=None,
    cancelled=None,
) -> Analysis:
    options = options or FitOptions()
    started = datetime.now(UTC).isoformat()
    # Hash the actual in-memory values used in the fit, not patient names or file paths.
    input_digest = array_digest(series.data)
    result = fit_t2(
        np.moveaxis(series.data, -1, 0),
        series.echo_times_ms,
        mask=mask,
        options=options,
        progress=progress,
        cancelled=cancelled,
    )
    report = {
        "schema_version": 1,
        "software": {
            "name": "EasyqMR",
            "version": __version__,
            "python": platform.python_version(),
            "dependencies": {
                name: version(name) for name in ("numpy", "scipy", "nibabel", "pydicom")
            },
        },
        "intended_use": "Research; not validated for diagnostic use",
        "started_at_utc": started,
        "completed_at_utc": datetime.now(UTC).isoformat(),
        "model": "S(TE) = S0 * exp(-TE / T2)",
        "method": f"bounded nonlinear least squares ({options.loss} loss); "
        "no offset; no noise correction",
        "echo_times_ms": result.echo_times_ms.tolist(),
        "source_echo_times_ms": series.echo_times_ms.tolist(),
        "options": asdict(options),
        "input": {
            "format": series.source_format,
            "shape": list(series.data.shape),
            "data_sha256": input_digest,
            "affine_ras_mm": series.affine.tolist(),
            "mask_sha256": array_digest(mask) if mask is not None else None,
            "mask_scope": "supplied binary mask" if mask is not None else "full volume",
        },
        "output_units": {
            "t2": "ms",
            "s0": "source intensity",
            "r2": "dimensionless",
            "rmse": "source intensity",
        },
        "status_codes": {str(int(status)): status.name.lower() for status in FitStatus},
        "invalid_value": "NaN in quantitative maps; reason in status map",
        "summary": result.summary(),
        "limitations": [
            "Synthetic verification does not establish clinical accuracy.",
            "R-squared is descriptive and is not a diagnostic acceptance criterion.",
            "Acquisition type must be confirmed by the operator; T2* is not T2.",
            "No registration, denoising, stimulated-echo or noise-floor correction.",
        ],
    }
    return Analysis(result, series.affine.copy(), report)
