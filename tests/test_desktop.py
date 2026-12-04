import os
import threading

import pytest

qt = pytest.importorskip("PySide6.QtWidgets")
pytest.importorskip("matplotlib")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MPLCONFIGDIR", str(tmp_path_factory.mktemp("matplotlib")))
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
    assert "CONTROLE DE QUALIDADE" in window.view.report_view.toPlainText()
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
