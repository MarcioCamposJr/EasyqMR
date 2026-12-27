import nibabel as nib
import numpy as np
import pytest

from easyqmr.core.t2 import signal_model
from easyqmr.io.series import EchoSeries


@pytest.fixture
def echo_times():
    return np.array([10.0, 30.0, 60.0, 90.0, 120.0])


@pytest.fixture
def series(echo_times):
    t2 = np.linspace(35, 180, 24).reshape(4, 3, 2)
    data = signal_model(echo_times, 1200, t2[..., None])
    affine = np.array([[2, 0, 0, -15], [0, 3, 0, 20], [0, 0, 4, 8], [0, 0, 0, 1.0]])
    return EchoSeries(data, affine, echo_times, (), "synthetic")


@pytest.fixture
def nifti_path(tmp_path, series):
    path = tmp_path / "input.nii.gz"
    image = nib.Nifti1Image(series.data, series.affine)
    image.header.set_xyzt_units("mm")
    nib.save(image, path)
    return path


@pytest.fixture(scope="session")
def qt_app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    pytest.importorskip("vtkmodules")
    from easyqmr.ui.theme import configure_theme

    app = qt.QApplication.instance() or qt.QApplication([])
    configure_theme(app)
    with pytest.MonkeyPatch.context() as patch:
        if os.environ.get("EASYQMR_NO_OPENGL") == "1":
            from easyqmr.ui.vtk_canvas import VTKCanvas

            # Qt offscreen alone cannot provide a reliable VTK context on hosted runners.
            patch.setattr(VTKCanvas, "Initialize", lambda self: None, raising=False)
            patch.setattr(VTKCanvas, "paintEvent", lambda self, event: None)
            patch.setattr(VTKCanvas, "render_scene", lambda self: None)
        yield app


@pytest.fixture
def desktop_window(qt_app):
    from easyqmr.ui.window import MainWindow

    window = MainWindow()
    yield window
    if window.task is not None:
        window.task.requestInterruption()
        window.task.wait(10000)
        qt_app.processEvents()
    window.project_actions.dirty = False
    window.close()
    qt_app.processEvents()
