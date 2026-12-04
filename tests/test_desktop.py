import os
import threading

import numpy as np
import pytest

qt = pytest.importorskip("PySide6.QtWidgets")
pytest.importorskip("vtkmodules")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from easyqmr.ui.theme import configure_theme

    application = qt.QApplication.instance() or qt.QApplication([])
    configure_theme(application)
    yield application


@pytest.fixture
def window(app):
    from easyqmr.ui.window import MainWindow

    widget = MainWindow()
    yield widget
    if widget.task is not None:
        widget.task.requestInterruption()
        widget.task.wait(10000)
        app.processEvents()
    widget.close()
    app.processEvents()


def wait_for_task(window):
    from PySide6.QtCore import QEventLoop, QTimer

    if window.task is None:
        return
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    window.task.finished.connect(loop.quit)
    timer.start(10000)
    loop.exec()
    timer.stop()
    assert window.task is None, "Background operation did not finish in time"


def test_workflow_confirmation_async_analysis_inspection_and_invalidation(window, series, app):
    assert not window.view.run_button.isEnabled()
    assert not window.view.export_button.isEnabled()
    window.set_series(series, "Synthetic test")
    assert not window.view.run_button.isEnabled()
    window.view.confirm_sequence.setChecked(True)
    assert window.view.run_button.isEnabled()
    window.run_analysis()
    assert not window.view.nifti_button.isEnabled()
    assert not window.view.run_button.isEnabled()
    wait_for_task(window)
    assert window.workspace.analysis is not None
    assert window.view.export_button.isEnabled()
    window.select_voxel(1, 1)
    for index in range(4):
        window.view.map_combo.setCurrentIndex(index)
        app.processEvents()
    assert "QUALITY CONTROL" in window.view.report_view.toPlainText()
    window.view.threshold.setValue(10)
    assert window.workspace.analysis is None
    assert not window.view.export_button.isEnabled()


def test_cancel_does_not_publish_partial_result(window, series):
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
    wait_for_task(window)
    assert received == []
    assert window.workspace.analysis is None
    assert window.view.nifti_button.isEnabled()


def test_replacing_inputs_and_masks_clears_results(window, series):
    from easyqmr.application.analysis import analyze

    window.set_series(series, "First acquisition")
    window._analysis_ready(analyze(series))
    window.set_series(series, "Second acquisition")
    assert window.workspace.analysis is None
    assert not window.view.confirm_sequence.isChecked()


def test_failure_recovers_controls(window, monkeypatch):
    errors = []
    monkeypatch.setattr(window, "_show_error", errors.append)

    def operation(progress, cancelled):
        raise ValueError("Invalid input")

    window._start_task(operation, lambda result: None, "Testing failure")
    wait_for_task(window)
    assert errors == ["Invalid input"]
    assert window.view.nifti_button.isEnabled()


def test_english_ui_and_numeric_locale(window):
    assert window.view.run_button.text() == "Fit T2"
    assert window.view.nifti_button.text() == "Open multi-echo NIfTI"
    assert window.view.min_t2.locale().decimalPoint() == "."


def test_linked_navigation_and_display_changes_preserve_data(window, series):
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
    window.step_slice(-1)
    assert source.lut.GetRange() == levels
    np.testing.assert_array_equal(series.data, original)
    window.reset_levels()
    assert source.lut.GetRange() != levels


def test_world_pick_uses_actual_slice_affine(window, series):
    window.set_series(series, "Synthetic test")
    z = window.view.slice_slider.value()
    world = (series.affine @ [1, 2, z, 1])[:3]
    window.view.source_view.pick_world(world)
    assert window.selected == (1, 2)


@pytest.mark.skipif(
    os.environ.get("EASYQMR_RENDER_TESTS") != "1",
    reason="Requires a working OpenGL context; enable with EASYQMR_RENDER_TESTS=1",
)
def test_rendered_screen_pick_matches_physical_voxel(window, series, app):
    from dataclasses import replace

    affine = np.array([[0, -3, 0.2, 10], [2, 0.3, 0, -20], [0, 0.4, 4, 8], [0, 0, 0, 1.0]])
    series = replace(series, affine=affine)
    window.show()
    window.set_series(series, "Oblique synthetic acquisition")
    app.processEvents()
    viewer = window.view.source_view
    viewer.canvas.render_scene()
    z = window.view.slice_slider.value()
    world = series.affine @ [1, 1, z, 1]
    viewer.renderer.SetWorldPoint(*world)
    viewer.renderer.WorldToDisplay()
    screen_x, screen_y, _ = viewer.renderer.GetDisplayPoint()
    width, height = viewer.canvas.GetRenderWindow().GetSize()
    qt_x = screen_x * viewer.canvas.width() / width
    qt_y = viewer.canvas.height() - 1 - screen_y * viewer.canvas.height() / height
    viewer.pick(qt_x, qt_y)
    assert window.selected == (1, 1)
