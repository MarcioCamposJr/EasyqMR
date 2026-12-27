import numpy as np
import pytest

from easyqmr.core.t2 import FitOptions, FitStatus, ProcessingCancelled, fit_t2, signal_model


def test_recovers_t2_not_decay_rate(series):
    result = fit_t2(np.moveaxis(series.data, -1, 0), series.echo_times_ms)
    expected = np.linspace(35, 180, 24).reshape(series.shape)
    np.testing.assert_allclose(result.t2_ms, expected, rtol=1e-6)
    np.testing.assert_allclose(result.s0, 1200, rtol=1e-6)
    np.testing.assert_allclose(result.r_squared, 1, atol=1e-12)
    assert np.all(result.status == FitStatus.VALID)


def test_unsorted_echoes_and_intensity_scale(echo_times):
    order = [4, 1, 3, 0, 2]
    for amplitude in [0.001, 1, 50000, 1e9]:
        data = signal_model(echo_times, amplitude, 80)[:, None]
        result = fit_t2(data[order], echo_times[order])
        np.testing.assert_allclose(result.t2_ms, 80, rtol=1e-5)
        np.testing.assert_allclose(result.s0, amplitude, rtol=1e-5)


def test_quality_metrics_match_residuals(echo_times):
    data = signal_model(echo_times, 100, 75) + np.array([0, 1, -2, 3, -1])
    result = fit_t2(data[:, None], echo_times)
    residual = data - signal_model(echo_times, result.s0[0], result.t2_ms[0])
    expected_r2 = 1 - np.sum(residual**2) / np.sum((data - data.mean()) ** 2)
    assert result.r_squared[0] == pytest.approx(expected_r2)
    assert result.rmse[0] == pytest.approx(np.sqrt(np.mean(residual**2)))


def test_mask_threshold_and_bad_signals(echo_times):
    good = signal_model(echo_times, 100, 80)
    data = np.stack([good, good, good * 0.01, good, np.ones(5), np.arange(1, 6)], axis=1)
    data[2, 3] = np.nan
    mask = np.array([True, False, True, True, True, True])
    result = fit_t2(data, echo_times, mask=mask, options=FitOptions(signal_threshold=1))
    assert result.status.tolist() == [1, 0, 0, 2, 0, 0]
    result = fit_t2(data, echo_times, mask=mask)
    assert result.status.tolist() == [1, 0, 1, 2, 3, 3]
    assert np.isnan(result.t2_ms[result.status != FitStatus.VALID]).all()


def test_invalid_voxels_do_not_abort_valid_neighbors(echo_times):
    data = np.tile(signal_model(echo_times, 100, 80)[:, None], (1, 5))
    data[2, :4] = [0, -1, np.inf, np.nan]
    result = fit_t2(data, echo_times)
    assert result.status.tolist() == [FitStatus.INVALID_SIGNAL] * 4 + [FitStatus.VALID]
    assert result.t2_ms[-1] == pytest.approx(80)


@pytest.mark.parametrize(
    "times", [[10, 20], [10, 10, 30], [0, 20, 30], [-1, 20, 30], [10, np.nan, 30], [10, np.inf, 30]]
)
def test_rejects_invalid_protocol(times):
    with pytest.raises(ValueError):
        fit_t2(np.ones((len(times), 2)), times)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_t2_ms": 0},
        {"max_t2_ms": 0.01},
        {"signal_threshold": -1},
        {"max_t2_ms": np.inf},
        {"loss": "unknown"},
        {"max_nfev": 0},
        {"max_nfev": True},
        {"initial_t2_ms": 6000},
        {"initial_s0": -1},
        {"robust_scale": 0},
    ],
)
def test_rejects_invalid_options(kwargs):
    with pytest.raises(ValueError):
        FitOptions(**kwargs)


def test_bound_is_flagged_instead_of_plausible_clipped_value(echo_times):
    data = signal_model(echo_times, 100, 1200)[:, None]
    result = fit_t2(data, echo_times, options=FitOptions(max_t2_ms=100))
    assert result.status[0] == FitStatus.AT_BOUND
    assert np.isnan(result.t2_ms[0])


def test_cancellation_and_progress(series):
    progress = []
    with pytest.raises(ProcessingCancelled):
        fit_t2(
            np.moveaxis(series.data, -1, 0),
            series.echo_times_ms,
            progress=lambda n, total: progress.append((n, total)),
            cancelled=lambda: True,
        )
    assert progress == [(0, 24)]


def test_empty_mask_is_a_valid_empty_result(series):
    result = fit_t2(
        np.moveaxis(series.data, -1, 0),
        series.echo_times_ms,
        mask=np.zeros(series.shape, dtype=bool),
    )
    assert result.summary()["median_t2_ms"] is None
    assert result.summary()["status_counts"]["excluded"] == 24


def test_rejects_mask_shape_and_non_boolean_mask(series):
    for mask in [np.ones((2, 2), dtype=bool), np.ones(series.shape)]:
        with pytest.raises(ValueError, match="Mask"):
            fit_t2(np.moveaxis(series.data, -1, 0), series.echo_times_ms, mask=mask)
