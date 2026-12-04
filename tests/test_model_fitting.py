import numpy as np
import pytest

from easyqmr.application.fitting import fit_acquisition, probe_signal
from easyqmr.core.acquisition import Acquisition
from easyqmr.core.t2 import FitOptions, fit_t2, signal_model
from easyqmr.io.export import export_analysis


def test_t2star_preserves_physical_parameter_name_and_export(series, tmp_path):
    result = fit_acquisition(Acquisition.from_echo_series(series), "mono_t2star")
    assert result.report["estimated_parameter"] == "T2*"
    assert "T2*" in result.report["model"]
    assert result.report["output_units"]["t2star"] == "ms"
    assert "t2" not in result.report["output_units"]
    assert "median_t2star_ms" in result.report["summary"]
    assert "median_t2_ms" not in result.report["summary"]
    assert result.result.options.max_t2_ms == 2000
    path = export_analysis(result, tmp_path / "t2star")
    assert (path / "t2star_ms.nii.gz").is_file()
    assert not (path / "t2_ms.nii.gz").exists()
    _, probe = probe_signal(Acquisition.from_echo_series(series), "mono_t2star", voxel=(1, 1, 1))
    assert probe.report["model_id"] == "mono_t2star"
    assert "T2*" in probe.report["model"]


def test_mean_roi_fit_is_not_the_mean_of_voxelwise_parameters(echo_times):
    times = np.array([40.0, 160.0]).reshape(2, 1, 1, 1)
    data = signal_model(echo_times, 1000, times)
    acquisition = Acquisition(data, np.eye(4), {"EchoTime": echo_times})
    mask = np.ones(acquisition.shape, dtype=bool)
    signal, probe = probe_signal(acquisition, "mono_t2", mask=mask)
    np.testing.assert_allclose(signal, data.mean(axis=(0, 1, 2)))
    voxelwise = fit_acquisition(acquisition, "mono_t2")
    assert abs(probe.result.t2_ms.item() - np.mean(voxelwise.result.t2_ms)) > 1
    assert "not the mean" in probe.report["fit_scope"]


def test_robust_loss_reduces_effect_of_an_outlier(echo_times):
    data = signal_model(echo_times, 1000, 80)
    data[2] += 350
    ordinary = fit_t2(data[:, None], echo_times)
    robust = fit_t2(
        data[:, None], echo_times, options=FitOptions(loss="soft_l1", robust_scale=0.02)
    )
    assert abs(robust.t2_ms.item() - 80) < abs(ordinary.t2_ms.item() - 80)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"loss": "unknown"},
        {"max_nfev": 0},
        {"max_nfev": True},
        {"initial_t2_ms": 6000},
        {"initial_s0": -1},
        {"robust_scale": 0},
    ],
)
def test_invalid_solver_options_are_rejected(kwargs):
    with pytest.raises(ValueError):
        FitOptions(**kwargs)
