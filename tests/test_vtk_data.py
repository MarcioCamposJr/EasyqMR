import numpy as np
import pytest

pytest.importorskip("vtkmodules")


def test_vtk_adapter_preserves_asymmetric_numpy_indices():
    from easyqmr.ui.vtk_support import image_data

    data = np.arange(4 * 3 * 2).reshape(4, 3, 2)
    image = image_data(data)
    assert image.GetDimensions() == data.shape
    for x, y, z in np.ndindex(data.shape):
        assert image.GetScalarComponentAsDouble(x, y, z, 0) == data[x, y, z]


def test_affine_adapter_preserves_obliquity_and_shear():
    from easyqmr.ui.vtk_support import matrix4x4

    affine = np.array([[0, -3, 0.2, 10], [2, 0, 0, -20], [0, 0, 4, 8], [0, 0, 0, 1.0]])
    matrix = matrix4x4(affine)
    point = [1.5, 2, 3, 1]
    np.testing.assert_allclose(matrix.MultiplyPoint(point), affine @ point)


def test_chart_table_uses_original_signal_and_echo_values():
    from easyqmr.ui.vtk_support import table_data

    table = table_data(TE=[10, 30, 60], Signal=[0.008, 0.005, 0.003])
    assert table.GetNumberOfRows() == 3
    assert table.GetColumn(0).GetValue(1) == 30
    assert table.GetColumn(1).GetValue(0) == 0.008


def test_lookup_tables_distinguish_invalid_and_valid_values():
    from easyqmr.ui.vtk_support import lookup_table

    lut = lookup_table("thermal", (0, 1200))
    assert lut.GetRange() == (0, 1200)
    assert lut.GetNanColor()[3] == 0
    assert lut.GetTableValue(0) != lut.GetTableValue(255)
    statuses = lookup_table("gray", (-0.5, 5.5), statuses=True)
    assert statuses.GetNumberOfTableValues() == 6
    assert statuses.GetTableValue(0) != statuses.GetTableValue(1)


def test_vtk_canvas_shutdown_stops_rendering_and_finalizes_once(qt_app, monkeypatch):
    from PySide6.QtGui import QShowEvent
    from PySide6.QtWidgets import QWidget

    from easyqmr.ui.vtk_canvas import VTKCanvas

    parent = QWidget()
    canvas = VTKCanvas(parent)
    interactor = canvas.GetRenderWindow().GetInteractor()
    finalizations = []
    initializations = []

    def finalize():
        finalizations.append((interactor.GetEnableRender(), canvas._Timer.isActive()))

    monkeypatch.setattr(canvas, "Initialize", lambda: initializations.append(True))
    monkeypatch.setattr(canvas, "Finalize", finalize)
    canvas.CreateTimer(None, None)

    canvas.shutdown()
    canvas.showEvent(QShowEvent())
    assert canvas.close()
    assert initializations == []
    assert finalizations == [(False, False)]
