import numpy as np
import pytest

from easyqmr.application.project import Project
from easyqmr.application.segmentation import MaskEditor, roi_footprint, roi_plane
from easyqmr.core.acquisition import Acquisition
from easyqmr.io.project import load_project, save_project


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_slice_location_survives_save_refinement_and_undo(series, tmp_path, axis):
    project = Project()
    dataset = project.add_dataset(Acquisition.from_echo_series(series), "Input")
    mask = np.zeros(series.shape, dtype=bool)
    focus = (1, 1, 1)
    mask[focus] = True
    node = project.add_segmentation(
        dataset.id,
        mask,
        "Slice ROI",
        plane_axis=axis,
        slice_index=1,
        observation_index=3,
        focus_ijk=focus,
    )
    editor = MaskEditor(project)
    editor.morphology(node.id, "dilate")
    modified = project.get(node.id).payload
    assert np.count_nonzero(modified.mask) > 1
    other_slices = np.delete(modified.mask, 1, axis=axis)
    assert not other_slices.any()
    restored = load_project(save_project(project, tmp_path / "roi.easyqmr"))
    payload = restored.get(node.id).payload
    assert payload.plane_axis == axis
    assert payload.slice_index == 1
    assert payload.observation_index == 3
    assert payload.focus_ijk == focus
    assert "slice 2 /" in payload.location_label
    np.testing.assert_array_equal(payload.mask, modified.mask)
    editor.undo(node.id)
    np.testing.assert_array_equal(project.get(node.id).payload.mask, mask)
    editor.redo(node.id)
    np.testing.assert_array_equal(project.get(node.id).payload.mask, modified.mask)


def test_largest_region_on_a_single_slice_ignores_diagonal_connections(series):
    project = Project()
    dataset = project.add_dataset(Acquisition.from_echo_series(series), "Input")
    expected = np.zeros(series.shape, dtype=bool)
    expected[0, :2, 1] = True
    mask = expected.copy()
    mask[1, 2, 1] = True
    node = project.add_segmentation(dataset.id, mask, "Slice ROI", plane_axis=2, slice_index=1)
    editor = MaskEditor(project)
    updated = editor.morphology(node.id, "largest region")
    np.testing.assert_array_equal(updated.payload.mask, expected)
    assert updated.payload.slice_index == 1
    editor.undo(node.id)
    np.testing.assert_array_equal(project.get(node.id).payload.mask, mask)


@pytest.mark.parametrize(
    "location",
    [
        {"plane_axis": 3},
        {"plane_axis": 2, "slice_index": 99},
        {"slice_index": 1},
        {"focus_ijk": (0, 1, 99)},
        {"observation_index": 99},
    ],
)
def test_invalid_segment_location_is_rejected(series, location):
    project = Project()
    dataset = project.add_dataset(Acquisition.from_echo_series(series), "Input")
    with pytest.raises(ValueError):
        project.add_segmentation(
            dataset.id, np.zeros(series.shape, dtype=bool), "Bad ROI", **location
        )


@pytest.mark.parametrize("axis", [0, 1, 2])
@pytest.mark.parametrize("all_slices", [False, True])
def test_rectangle_preview_projection_matches_saved_volume(axis, all_slices):
    shape = (5, 6, 7)
    mask = np.zeros(shape, dtype=bool)
    acquisition = Acquisition(mask.astype(float), np.eye(4))
    footprint = roi_footprint(acquisition, axis, "rectangle", ((3, 0), (1, 2)))
    axes = [value for value in range(3) if value != axis]
    slices = [slice(None)] * 3
    slices[axis] = slice(None) if all_slices else 2
    slices[axes[0]], slices[axes[1]] = slice(1, 4), slice(0, 3)
    mask[tuple(slices)] = True
    for view_axis in range(3):
        for index in range(shape[view_axis]):
            preview = roi_plane(footprint, shape, axis, 2, all_slices, view_axis, index)
            np.testing.assert_array_equal(preview, np.take(mask, index, axis=view_axis))


def test_circle_uses_physical_distance_even_with_anisotropic_voxels_and_shear():
    affine = np.diag([2.0, 3.0, 5.0, 1.0])
    affine[0, 1] = 1.5
    acquisition = Acquisition(np.ones((9, 9, 2)), affine)
    center = (4, 4)
    edge = (6, 4)
    mask = roi_footprint(acquisition, 2, "circle", (center, edge))
    expected = np.empty((9, 9), dtype=bool)
    for x, y in np.ndindex(expected.shape):
        expected[x, y] = np.linalg.norm(affine[:3, :2] @ [x - 4, y - 4]) <= 4
    np.testing.assert_array_equal(mask, expected)
