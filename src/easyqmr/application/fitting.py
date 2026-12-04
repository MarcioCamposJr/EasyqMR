"""Model selection and local fitting probes share the numerical implementation."""

from dataclasses import replace

import numpy as np

from easyqmr.application.analysis import analyze
from easyqmr.core.models import MODELS
from easyqmr.core.t2 import FitOptions
from easyqmr.io.series import EchoSeries


def fit_acquisition(
    acquisition, model_id, *, mask=None, options=None, progress=None, cancelled=None
):
    model = MODELS[model_id]
    series = acquisition.echo_series()
    options = options or FitOptions(*model.default_bounds)
    analysis = analyze(series, mask=mask, options=options, progress=progress, cancelled=cancelled)
    parameter = "t2star" if model_id == "mono_t2star" else "t2"
    units, summary = dict(analysis.report["output_units"]), dict(analysis.report["summary"])
    units[parameter] = units.pop("t2")
    summary[f"median_{parameter}_ms"] = summary.pop("median_t2_ms")
    report = {
        **analysis.report,
        "model_id": model_id,
        "model_name": model.name,
        "model": model.equation,
        "equation": model.equation,
        "estimated_parameter": model.estimated_parameter,
        "model_reference": model.reference,
        "model_limitations": list(model.limitations),
        "output_units": units,
        "summary": summary,
    }
    return replace(analysis, report=report)


def probe_signal(acquisition, model_id, *, voxel=None, mask=None, options=None):
    if voxel is not None:
        signal = acquisition.observations[voxel]
        scope = "single voxel"
    elif (
        mask is not None
        and mask.dtype == np.bool_
        and mask.shape == acquisition.shape
        and mask.any()
    ):
        signal = np.mean(acquisition.observations[mask], axis=0)
        scope = "mean ROI signal (not the mean of voxel-wise fitted parameters)"
    else:
        raise ValueError("Select a voxel or a nonempty, compatible ROI.")
    series = acquisition.echo_series()
    probe = EchoSeries(
        signal.reshape(1, 1, 1, -1), series.affine, series.echo_times_ms, (), series.source_format
    )
    analysis = fit_acquisition(type(acquisition).from_echo_series(probe), model_id, options=options)
    return signal, replace(
        analysis,
        report={
            **analysis.report,
            "fit_scope": scope,
        },
    )
