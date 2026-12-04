import io
import json
import zipfile

import nibabel as nib
import numpy as np
import pytest

from easyqmr.application.analysis import analyze
from easyqmr.application.project import Project
from easyqmr.application.regional import analyze_regions
from easyqmr.application.segmentation import MaskEditor, threshold_mask
from easyqmr.core.acquisition import Acquisition
from easyqmr.io.acquisition import load_acquisition
from easyqmr.io.project import load_project, save_project


def test_round_trip_preserves_versions_dependencies_maps_and_statistics(series, tmp_path):
    project = Project("Research project")
    dataset = project.add_dataset(Acquisition.from_echo_series(series), "Multi-echo")
    mask = project.add_segmentation(dataset.id, np.ones(series.shape, dtype=bool), "Brain")
    run = project.add_fit(dataset.id, mask.id, analyze(series, mask=mask.payload.mask), "Fit 01")
    map_id = project.maps_for_run(run.id)[0].id
    result = analyze_regions(project, [map_id], [mask.id])
    project.update_mask(mask.id, np.zeros(series.shape, dtype=bool))
    path = save_project(project, tmp_path / "session.easyqmr")
    restored = load_project(path)
    assert restored.name == project.name
    assert len(restored.versions) == len(project.versions)
    np.testing.assert_allclose(
        restored.get(map_id).payload.values, project.get(map_id).payload.values
    )
    assert restored.is_stale(result.id)
    assert restored.versions[mask.id, 1].payload.mask.all()
    assert restored.get(result.id).payload.rows == project.get(result.id).payload.rows


def test_rejects_pickle_and_damaged_array_payloads(tmp_path):
    path = tmp_path / "invalid.easyqmr"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("project.json", json.dumps({"schema_version": 999}))
    with pytest.raises(ValueError, match="schema"):
        load_project(path)
    project = Project()
    project.add_dataset(Acquisition(np.ones((2, 2, 2)), np.eye(4)), "Image")
    save_project(project, path)
    with zipfile.ZipFile(path) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    key = next(name for name in files if name.startswith("arrays/"))
    stream = io.BytesIO()
    np.save(stream, np.array([{"untrusted": "object"}], dtype=object), allow_pickle=True)
    files[key] = stream.getvalue()
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    with pytest.raises(ValueError):
        load_project(path)


def test_failed_save_keeps_previous_project(series, tmp_path, monkeypatch):
    path = tmp_path / "session.easyqmr"
    project = Project("Original")
    save_project(project, path)
    project.name = "Changed"
    import easyqmr.io.project as storage

    monkeypatch.setattr(storage.os, "replace", lambda *args: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError, match="disk"):
        save_project(project, path)
    assert load_project(path).name == "Original"
    assert len(list(tmp_path.iterdir())) == 1


def test_anatomical_and_non_echo_acquisitions_do_not_require_t2_metadata(tmp_path):
    path = tmp_path / "anatomical.nii.gz"
    image = nib.Nifti1Image(np.ones((2, 3, 4)), np.eye(4))
    image.header.set_xyzt_units("mm")
    nib.save(image, path)
    acquisition = load_acquisition(path)
    assert acquisition.observation_count == 1
    assert acquisition.parameters == {}


def test_threshold_undo_redo_are_non_destructive(series):
    project = Project()
    acquisition = Acquisition.from_echo_series(series)
    dataset = project.add_dataset(acquisition, "Data")
    original = series.data.copy()
    mask = project.add_segmentation(dataset.id, threshold_mask(acquisition, 0, 0, 10000), "ROI")
    editor = MaskEditor(project)
    editor.apply(mask.id, np.zeros(series.shape, dtype=bool), "clear")
    assert not project.get(mask.id).payload.mask.any()
    assert editor.undo(mask.id) and project.get(mask.id).payload.mask.all()
    assert editor.redo(mask.id) and not project.get(mask.id).payload.mask.any()
    np.testing.assert_array_equal(acquisition.data, original)


def test_empty_region_result_can_be_saved_and_reopened(series, tmp_path):
    project = Project()
    dataset = project.add_dataset(Acquisition.from_echo_series(series), "Data")
    region = project.add_segmentation(dataset.id, np.zeros(series.shape, dtype=bool), "Empty ROI")
    run = project.add_fit(dataset.id, None, analyze(series), "Fit")
    result = analyze_regions(project, [project.maps_for_run(run.id)[0].id], [region.id])
    restored = load_project(save_project(project, tmp_path / "empty-roi.easyqmr"))
    assert restored.get(result.id).payload.rows[0]["mean"] is None
    assert restored.get(result.id).payload.samples[0].size == 0
