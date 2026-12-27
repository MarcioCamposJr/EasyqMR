from dataclasses import replace

import numpy as np
import pytest
from scipy.ndimage import shift

from easyqmr.application.preparation import (
    prepare_alignment,
    publish_alignment,
    resample_acquisition,
    rigid_transform,
    spatial_image,
)
from easyqmr.application.project import ObjectKind, Project
from easyqmr.core.acquisition import Acquisition
from easyqmr.core.t2 import ProcessingCancelled
from easyqmr.io.project import load_project, save_project


def phantom():
    grid = np.indices((32, 36, 28))
    data = sum(
        amplitude
        * np.exp(-sum(((grid[axis] - center[axis]) / radius[axis]) ** 2 for axis in range(3)))
        for center, radius, amplitude in [
            ((12, 17, 14), (7, 9, 6), 100),
            ((22, 13, 9), (3, 4, 3), 75),
            ((10, 24, 19), (3, 3, 4), 50),
        ]
    )
    return Acquisition(data, np.diag([1.2, 1.4, 2.2, 1]))


def test_ras_to_lps_preserves_oblique_voxel_locations():
    pytest.importorskip("SimpleITK")
    angle = 0.3
    affine = np.array(
        [
            [-np.cos(angle) * 0.8, -np.sin(angle) * 0.8, 0, 118],
            [-np.sin(angle) * 0.8, np.cos(angle) * 0.8, 0, -64],
            [0, 0, 2.2, -20],
            [0, 0, 0, 1],
        ]
    )
    acquisition = Acquisition(np.arange(120).reshape(4, 5, 6), affine)
    image = spatial_image(acquisition, 0)
    voxel = (2, 3, 4)
    expected = (affine @ [*voxel, 1])[:3] * [-1, -1, 1]
    np.testing.assert_allclose(image.TransformIndexToPhysicalPoint(voxel), expected)
    assert image[voxel] == acquisition.data[voxel]
    resampled = resample_acquisition(acquisition, acquisition)
    np.testing.assert_array_equal(resampled.data, acquisition.data)


def test_resampling_uses_world_coordinates_and_marks_missing_coverage():
    source = Acquisition(np.arange(6 * 5 * 4).reshape(6, 5, 4), np.diag([2, 3, 4, 1]))
    affine = source.affine.copy()
    affine[0, 3] = 2
    reference = Acquisition(np.zeros(source.shape), affine)
    result = resample_acquisition(source, reference)
    np.testing.assert_array_equal(result.data[:-1], source.data[1:])
    assert np.isnan(result.data[-1]).all()
    np.testing.assert_array_equal(result.affine, affine)
    assert not result.data.flags.writeable
    assert result.metadata["ProcessingHistory"][-1]["outside_coverage"] == "NaN"
    repeated = resample_acquisition(result, reference)
    np.testing.assert_array_equal(repeated.data, result.data)
    step = repeated.metadata["ProcessingHistory"][-1]
    assert step["finite_fraction_before"] == step["finite_fraction_after"] == pytest.approx(5 / 6)


def test_linear_interpolation_only_rejects_missing_neighbors_with_positive_weight():
    data = np.arange(24, dtype=float).reshape(4, 3, 2)
    data[2] = np.nan
    source = Acquisition(data, np.eye(4))
    affine = np.eye(4)
    affine[0, 0] = 0.5
    reference = Acquisition(np.zeros((7, 3, 2)), affine)
    result = resample_acquisition(source, reference)
    np.testing.assert_array_equal(result.data[::2], data)
    np.testing.assert_allclose(result.data[1], (data[0] + data[1]) / 2)
    assert np.isnan(result.data[[3, 5]]).all()


def test_registration_aligns_content_not_only_headers_and_preserves_signal_scale():
    pytest.importorskip("SimpleITK")
    reference = phantom()
    affine = reference.affine.copy()
    affine[:3, 3] = [18, -23, 42]
    moving = Acquisition(shift(reference.data, (2, -1, 1), order=1), affine)
    transform, details = rigid_transform(reference, moving, iterations=100)
    result = resample_acquisition(moving, reference, transform)
    support = (reference.data > 10) & np.isfinite(result.data)
    original_error = np.mean((moving.data[support] - reference.data[support]) ** 2)
    corrected_error = np.mean((result.data[support] - reference.data[support]) ** 2)
    assert corrected_error < original_error * 0.15
    assert result.data.max(initial=0, where=np.isfinite(result.data)) > 80
    np.testing.assert_allclose(np.linalg.det(transform[:3, :3]), 1, atol=1e-6)
    assert details["sampling_seed"] == 1729


def test_alignment_preview_is_unpublished_until_saved_and_restores_transform_history(tmp_path):
    project = Project()
    acquisition = phantom()
    reference = project.add_dataset(acquisition, "Reference")
    second = project.add_dataset(replace(acquisition, data=acquisition.data * 2), "Second")
    preview = prepare_alignment(project, reference.id, [second.id], method="resample")
    assert len(project.objects) == 2
    nodes = publish_alignment(project, preview, "Aligned set", create_set=True)
    assert len(project.items(ObjectKind.DATASET)) == 3
    assert (nodes[0].id, nodes[0].revision) == (second.id, 2)
    combined = nodes[-1]
    assert combined.payload.observation_count == 2
    np.testing.assert_allclose(combined.payload.data[..., 0], acquisition.data, atol=1e-10)
    np.testing.assert_allclose(combined.payload.data[..., 1], acquisition.data * 2, atol=1e-10)
    restored = load_project(save_project(project, tmp_path / "alignment.easyqmr"))
    history = restored.get(nodes[0].id).payload.metadata["ProcessingHistory"][-1]
    np.testing.assert_array_equal(history["reference_to_source_ras"], np.eye(4))
    assert (history["reference_id"], history["reference_revision"]) == (reference.id, 1)
    assert (history["source_id"], history["source_revision"]) == (second.id, 1)
    assert combined.parents[1].id == second.id and combined.parents[1].revision == 2
    np.testing.assert_array_equal(restored.versions[second.id, 1].payload.data, second.payload.data)
    project.revise(second.id, second.payload, "change input")
    assert project.is_stale(combined.id)
    count = len(project.objects)
    with pytest.raises(ValueError, match="inputs changed"):
        publish_alignment(project, preview, "Outdated")
    assert len(project.objects) == count


def test_one_transform_applies_to_every_observation_and_keeps_parameters(series):
    acquisition = Acquisition.from_echo_series(series)
    result = resample_acquisition(acquisition, acquisition)
    np.testing.assert_allclose(result.data, acquisition.data)
    np.testing.assert_array_equal(result.parameters["EchoTime"], series.echo_times_ms)


def test_cancelled_or_nonoverlapping_preparation_publishes_nothing():
    project = Project()
    reference = project.add_dataset(phantom(), "Reference")
    moving = project.add_dataset(phantom(), "Moving")
    with pytest.raises(ProcessingCancelled):
        prepare_alignment(project, reference.id, [moving.id], cancelled=lambda: True)
    affine = moving.payload.affine.copy()
    affine[0, 3] = 10000
    with pytest.raises(ValueError, match="no overlapping coverage"):
        resample_acquisition(replace(moving.payload, affine=affine), reference.payload)
    assert len(project.items(ObjectKind.DATASET)) == 2


def test_invalid_registration_inputs_do_not_silently_invent_geometry():
    pytest.importorskip("SimpleITK")
    acquisition = phantom()
    affine = acquisition.affine.copy()
    affine[0, 1] = 0.2
    with pytest.raises(ValueError, match="sheared"):
        spatial_image(replace(acquisition, affine=affine), 0)
    with pytest.raises(ValueError, match="varying intensities"):
        rigid_transform(replace(acquisition, data=np.zeros(acquisition.shape)), acquisition)
