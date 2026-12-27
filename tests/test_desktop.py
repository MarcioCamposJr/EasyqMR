import os
import threading

import numpy as np
import pytest
from qt_helpers import wait_task


def test_workflow_confirmation_async_analysis_inspection_and_invalidation(
    desktop_window, series, qt_app
):
    window = desktop_window
    assert not window.view.run_button.isEnabled()
    assert not window.export_action.isEnabled()
    window.set_series(series, "Synthetic test")
    assert not window.view.run_button.isEnabled()
    window.view.confirm_sequence.setChecked(True)
    assert window.view.run_button.isEnabled()
    window.run_analysis()
    assert not window.import_nifti_action.isEnabled()
    assert not window.view.run_button.isEnabled()
    wait_task(window)
    assert window.workspace.analysis is not None
    assert window.export_action.isEnabled()
    window.select_voxel(1, 1)
    for index in range(4):
        window.view.map_combo.setCurrentIndex(index)
        qt_app.processEvents()
    assert "QUALITY CONTROL" in window.view.report_view.toPlainText()
    window.view.threshold.setValue(10)
    assert window.workspace.analysis is None
    assert not window.export_action.isEnabled()


def test_stale_roi_disables_fitting_until_cleared(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Synthetic", mask=np.ones(series.shape, dtype=bool))
    state = window.workspace
    old_mask = state.mask_id
    state.project.revise(state.dataset_id, state.acquisition, "new preparation")
    state.activate_dataset(state.dataset_id)
    state.activate_mask(old_mask)
    window.view.confirm_sequence.setChecked(True)
    window._update_controls()
    assert not window.view.run_button.isEnabled()
    state.set_mask(None)
    window._update_controls()
    assert window.view.run_button.isEnabled()


def test_cancel_does_not_publish_partial_result(desktop_window, series):
    window = desktop_window
    from easyqmr.core.t2 import ProcessingCancelled

    window.set_series(series, "Synthetic test")
    started = threading.Event()

    def operation(progress, cancelled):
        started.set()
        while not cancelled():
            threading.Event().wait(0.005)
        raise ProcessingCancelled()

    received = []
    window._start_task(operation, received.append, "Testing cancellation", cancellable=True)
    assert started.wait(2)
    window.cancel_task()
    wait_task(window)
    assert received == []
    assert window.workspace.analysis is None
    assert window.import_nifti_action.isEnabled()


def test_replacing_inputs_and_masks_clears_results(desktop_window, series):
    window = desktop_window
    from easyqmr.application.analysis import analyze

    window.set_series(series, "First acquisition")
    window._analysis_ready(analyze(series))
    window.set_series(series, "Second acquisition")
    assert window.workspace.analysis is None
    assert not window.view.confirm_sequence.isChecked()


def test_failure_recovers_controls(desktop_window, monkeypatch):
    window = desktop_window
    errors = []
    monkeypatch.setattr(window, "_show_error", errors.append)

    def operation(progress, cancelled):
        raise ValueError("Invalid input")

    window._start_task(operation, lambda result: None, "Testing failure")
    wait_task(window)
    assert errors == ["Invalid input"]
    assert window.import_nifti_action.isEnabled()


def test_english_ui_and_numeric_locale(desktop_window):
    window = desktop_window
    assert window.view.run_button.text() == "Fit T2"
    assert window.import_nifti_action.text() == "Import NIfTI…"
    assert window.view.min_t2.locale().decimalPoint() == "."


def test_linked_navigation_and_display_changes_preserve_data(desktop_window, series):
    window = desktop_window
    from easyqmr.application.analysis import analyze

    original = series.data.copy()
    window.set_series(series, "Synthetic test")
    window._analysis_ready(analyze(series))
    source, result = window.view.source_view, window.view.map_view
    source.zoom(0.8)
    assert source.camera_state()["scale"] == result.camera_state()["scale"]
    window.set_interaction_mode("pan")
    source.drag(10, 5)
    np.testing.assert_allclose(source.camera_state()["focal"], result.camera_state()["focal"])
    window.set_interaction_mode("window")
    source.drag(15, 10)
    levels = source.lut.GetRange()
    window.select_voxel(1, 1)
    assert source.lut.GetRange() == levels
    window.step_plane(2, -1)
    assert source.lut.GetRange() == levels
    np.testing.assert_array_equal(series.data, original)
    window.reset_levels()
    assert source.lut.GetRange() != levels


def test_world_pick_uses_actual_slice_affine(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Synthetic test")
    z = window.cursor_ijk[2]
    world = (series.affine @ [1, 2, z, 1])[:3]
    window.view.source_view.pick_world(world)
    assert window.selected == (1, 2)


@pytest.mark.skipif(
    os.environ.get("EASYQMR_RENDER_TESTS") != "1",
    reason="Requires a working OpenGL context; enable with EASYQMR_RENDER_TESTS=1",
)
def test_rendered_screen_pick_matches_physical_voxel(desktop_window, series, qt_app):
    window = desktop_window
    from dataclasses import replace

    affine = np.array([[0, -3, 0.2, 10], [2, 0.3, 0, -20], [0, 0.4, 4, 8], [0, 0, 0, 1.0]])
    series = replace(series, affine=affine)
    window.show()
    window.set_series(series, "Oblique synthetic acquisition")
    qt_app.processEvents()
    viewer = window.view.source_view
    viewer.canvas.render_scene()
    z = window.cursor_ijk[2]
    world = series.affine @ [1, 1, z, 1]
    viewer.renderer.SetWorldPoint(*world)
    viewer.renderer.WorldToDisplay()
    screen_x, screen_y, _ = viewer.renderer.GetDisplayPoint()
    width, height = viewer.canvas.GetRenderWindow().GetSize()
    qt_x = screen_x * viewer.canvas.width() / width
    qt_y = viewer.canvas.height() - 1 - screen_y * viewer.canvas.height() / height
    viewer.pick(qt_x, qt_y)
    assert window.selected == (1, 1)
