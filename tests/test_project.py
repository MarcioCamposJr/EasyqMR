import numpy as np
import pytest

from easyqmr.application.analysis import analyze
from easyqmr.application.project import ObjectKind, Project
from easyqmr.application.regional import analyze_regions
from easyqmr.core.acquisition import Acquisition
from easyqmr.core.statistics import region_statistics


def project_with_fit(series):
    project = Project()
    dataset = project.add_dataset(Acquisition.from_echo_series(series), "T2 dataset")
    region = project.add_segmentation(dataset.id, np.ones(series.shape, dtype=bool), "Brain")
    run = project.add_fit(
        dataset.id, region.id, analyze(series, mask=region.payload.mask), "Fit 01"
    )
    return project, dataset, region, run


def test_multiple_datasets_and_runs_do_not_replace_originals(series):
    project, dataset, region, run = project_with_fit(series)
    second = project.add_dataset(Acquisition.from_echo_series(series), "Second dataset")
    project.add_fit(dataset.id, region.id, analyze(series, mask=region.payload.mask), "Fit 02")
    assert len(project.items(ObjectKind.FIT)) == 2
    assert len(project.items(ObjectKind.MAP)) == 10
    assert project.get(second.id).id != dataset.id
    assert project.get(run.id).payload.result.t2_ms.shape == series.shape
    assert not dataset.payload.data.flags.writeable


def test_mask_revisions_preserve_old_data_and_mark_transitive_outputs_stale(series):
    project, dataset, region, run = project_with_fit(series)
    map_node = project.maps_for_run(run.id)[0]
    result = analyze_regions(project, [map_node.id], [region.id])
    assert not project.is_stale(result.id)
    project.update_mask(region.id, np.zeros(series.shape, dtype=bool))
    assert project.versions[region.id, 1].payload.mask.all()
    assert project.get(region.id).revision == 2
    assert not project.get(region.id).payload.mask.any()
    assert project.is_stale(run.id)
    assert project.is_stale(map_node.id)
    assert project.is_stale(result.id)
    assert not project.is_stale(dataset.id)
    with pytest.raises(ValueError, match="outdated"):
        analyze_regions(project, [map_node.id])


def test_stale_inputs_cannot_create_new_fits_or_statistics(series):
    project, dataset, region, run = project_with_fit(series)
    derived = project.add_dataset(dataset.payload, "Set", parent_ids=[dataset.id])
    project.revise(dataset.id, dataset.payload, "new preparation")
    with pytest.raises(ValueError, match="outdated"):
        project.add_fit(derived.id, None, analyze(series), "Old set")
    with pytest.raises(ValueError, match="outdated"):
        project.add_fit(dataset.id, region.id, run.payload, "Old mask")
    current = project.add_fit(dataset.id, None, analyze(series), "Current")
    maps = [project.maps_for_run(current.id)[0].id]
    with pytest.raises(ValueError, match="outdated"):
        analyze_regions(project, maps, [region.id])
    assert not project.items(ObjectKind.RESULT)
    assert project.get(run.id) == run
    assert not project.is_stale(analyze_regions(project, maps).id)


def test_rename_does_not_invalidate_scientific_outputs_and_delete_protects_inputs(series):
    project, dataset, region, run = project_with_fit(series)
    project.rename(region.id, "Whole brain")
    assert not project.is_stale(run.id)
    assert project.get(region.id).revision == 1
    with pytest.raises(ValueError, match="dependent"):
        project.remove(dataset.id)
    duplicate = project.duplicate(region.id)
    project.update_mask(duplicate.id, np.zeros(series.shape, dtype=bool))
    assert project.get(region.id).payload.mask.all()
    project.remove(duplicate.id)


def test_duplicate_run_keeps_maps_and_exact_historical_dependencies(series):
    project, dataset, region, run = project_with_fit(series)
    project.update_mask(region.id, np.zeros(series.shape, dtype=bool))
    duplicate = project.duplicate(run.id)
    assert duplicate.parents == run.parents
    assert project.is_stale(duplicate.id)
    original_maps = project.maps_for_run(run.id)
    copied_maps = project.maps_for_run(duplicate.id)
    assert len(copied_maps) == len(original_maps) == 5
    for original, copied in zip(original_maps, copied_maps, strict=True):
        assert copied.id != original.id
        assert copied.parents[0].id == duplicate.id
        np.testing.assert_array_equal(copied.payload.values, original.payload.values)


def test_fit_cannot_be_attached_to_different_data_mask_or_protocol(series):
    from dataclasses import replace

    project, dataset, region, run = project_with_fit(series)
    with pytest.raises(ValueError, match="mask provenance"):
        project.add_fit(dataset.id, region.id, analyze(series), "Wrong mask")
    other = project.add_dataset(
        Acquisition.from_echo_series(replace(series, data=series.data * 2)), "Other"
    )
    with pytest.raises(ValueError, match="data provenance"):
        project.add_fit(other.id, None, analyze(series), "Wrong data")
    acquisition = dataset.payload
    updated = replace(acquisition, parameters={"EchoTime": series.echo_times_ms * 2})
    project.revise(dataset.id, updated, "edit echo times")
    with pytest.raises(ValueError, match="echo times"):
        project.add_fit(dataset.id, region.id, run.payload, "Wrong protocol")


def test_roi_statistics_exclude_nonfinite_and_failed_voxels():
    values = np.array([1, 2, 3, 100, np.nan, np.inf]).reshape(3, 2, 1)
    valid = np.ones(values.shape, dtype=bool)
    valid[1, 1, 0] = False
    affine = np.diag([2.0, 3.0, 4.0, 1.0])
    stats, samples = region_statistics(values, affine, valid=valid)
    np.testing.assert_array_equal(samples, [1, 2, 3])
    assert stats["mean"] == 2
    assert stats["variance"] == pytest.approx(2 / 3)
    assert stats["valid_volume_mm3"] == pytest.approx(72)
    assert stats["excluded_voxels"] == 3
    assert stats["region_volume_mm3"] == pytest.approx(144)


def test_empty_roi_and_incompatible_geometry_are_explicit(series):
    empty = np.zeros(series.shape, dtype=bool)
    stats, samples = region_statistics(
        series.data[..., 0], series.affine, mask=empty, mask_affine=series.affine
    )
    assert stats["mean"] is None and samples.size == 0
    with pytest.raises(ValueError, match="geometry"):
        region_statistics(series.data[..., 0], series.affine, mask=empty, mask_affine=np.eye(4))


def test_acquisition_supports_multiple_experimental_axes():
    data = np.arange(4 * 3 * 2 * 2 * 3).reshape(4, 3, 2, 2, 3)
    acquisition = Acquisition(data, np.eye(4), {"BValue": np.array([0, 100, 1000] * 2)})
    assert acquisition.observation_count == 6
    np.testing.assert_array_equal(acquisition.observations[..., 4], data[..., 1, 1])
    assert "100" in acquisition.observation_label(4)
    with pytest.raises(ValueError, match="echo times"):
        acquisition.echo_series()
    data[:] = 0
    assert acquisition.data.max() > 0
    assert not acquisition.data.flags.writeable
    assert not acquisition.parameters["BValue"].flags.writeable
