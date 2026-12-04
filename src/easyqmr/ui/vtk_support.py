"""VTK data adapters shared by images and charts; no Qt dependency."""

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkCommonCore import vtkLookupTable
from vtkmodules.vtkCommonDataModel import vtkImageData, vtkTable
from vtkmodules.vtkCommonMath import vtkMatrix4x4
from vtkmodules.vtkRenderingCore import vtkColorTransferFunction

BACKGROUND = (0.063, 0.067, 0.075)
TEXT = (0.84, 0.86, 0.89)
MUTED = (0.62, 0.66, 0.71)
ACCENT = (0.37, 0.78, 0.72)


def image_data(array):
    """NumPy x/y/z corresponds to VTK i/j/k; VTK stores x fastest."""
    array = np.asarray(array, dtype=np.float64)
    if array.ndim == 2:
        array = array[:, :, None]
    if array.ndim != 3 or any(size == 0 for size in array.shape):
        raise ValueError("VTK image input must have two or three nonempty axes.")
    image = vtkImageData()
    image.SetDimensions(*array.shape)
    image.GetPointData().SetScalars(numpy_to_vtk(array.ravel(order="F"), deep=True))
    return image


def matrix4x4(affine):
    matrix = vtkMatrix4x4()
    for row in range(4):
        for column in range(4):
            matrix.SetElement(row, column, float(affine[row, column]))
    return matrix


def table_data(**columns):
    table = vtkTable()
    for name, values in columns.items():
        column = numpy_to_vtk(np.asarray(values, dtype=np.float64), deep=True)
        column.SetName(name)
        table.AddColumn(column)
    return table


def lookup_table(name, limits, *, statuses=False):
    table = vtkLookupTable()
    table.SetNumberOfTableValues(6 if statuses else 256)
    table.SetRange(*limits)
    table.SetNanColor(0, 0, 0, 0)
    if statuses:
        colors = [
            (0.20, 0.22, 0.25),
            ACCENT,
            (0.88, 0.62, 0.29),
            (0.87, 0.42, 0.46),
            (0.66, 0.55, 0.87),
            (0.92, 0.84, 0.46),
        ]
        for index, color in enumerate(colors):
            table.SetTableValue(index, *color, 1)
    else:
        anchors = {
            "gray": [(0, 0, 0), (1, 1, 1)],
            "thermal": [
                (0.025, 0.02, 0.06),
                (0.24, 0.07, 0.36),
                (0.70, 0.19, 0.30),
                (0.98, 0.52, 0.13),
                (0.99, 0.97, 0.68),
            ],
            "quality": [(0.19, 0.13, 0.25), (0.20, 0.40, 0.45), (0.47, 0.85, 0.69)],
            "error": [(0.08, 0.06, 0.12), (0.45, 0.22, 0.48), (0.95, 0.72, 0.54)],
        }
        transfer = vtkColorTransferFunction()
        colors = anchors[name]
        for position, color in zip(np.linspace(0, 1, len(colors)), colors, strict=True):
            transfer.AddRGBPoint(position, *color)
        for index in range(256):
            table.SetTableValue(index, *transfer.GetColor(index / 255), 1)
    table.Build()
    return table
