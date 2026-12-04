"""Model selection and local fitting probes share the numerical implementation."""

from dataclasses import replace

import numpy as np

from easyqmr.application.analysis import analyze
from easyqmr.core.models import MODELS
from easyqmr.io.series import EchoSeries


def fit_acquisition(
    acquisition, model_id, *, mask=None, options=None, progress=None, cancelled=None
):
    model = MODELS[model_id]
    series = acquisition.echo_series()
    analysis = analyze(series, mask=mask, options=options, progress=progress, cancelled=cancelled)
    report = {
        **analysis.report,
        "model_id": model_id,
        "model_name": model.name,
        "model": model.equation,
        "equation": model.equation,
        "estimated_parameter": model.estimated_parameter,
        "model_reference": model.reference,
        "model_limitations": list(model.limitations),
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
    analysis = analyze(probe, options=options)
    return signal, replace(
        analysis,
        report={
            **analysis.report,
            "fit_scope": scope,
            "estimated_parameter": MODELS[model_id].estimated_parameter,
        },
    )
