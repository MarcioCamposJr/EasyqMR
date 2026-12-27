import json

import nibabel as nib
import numpy as np
import pytest

from easyqmr.application.fitting import fit_acquisition
from easyqmr.application.preparation import resample_acquisition
from easyqmr.application.project import Project
from easyqmr.application.regional import analyze_regions
from easyqmr.core.acquisition import Acquisition
from easyqmr.core.t2 import FitStatus
from easyqmr.io.acquisition import load_acquisition
from easyqmr.io.export import export_analysis
from easyqmr.io.project import load_project, save_project


@pytest.mark.parametrize("model,filename", [("mono_t2", "t2_ms"), ("mono_t2star", "t2star_ms")])
def test_known_decay_from_unsorted_echoes_to_saved_statistics(tmp_path, model, filename):
    times = np.array([80, 10, 40, 120, 20])
    expected = np.arange(1, 25).reshape(4, 3, 2) * 5.0
    data = 1000 * np.exp(-times / expected[..., None])
    affine = np.diag([2.0, 3.0, 4.0, 1.0])
    image = nib.Nifti1Image(data, affine)
    image.header.set_xyzt_units("mm")
    path = tmp_path / "input.nii"
    nib.save(image, path)
    path.with_suffix(".json").write_text(json.dumps({"EchoTime": (times / 1000).tolist()}))

    # Move the reference by one voxel. The last plane has no source coverage.
    affine[0, 3] = 2
    reference = Acquisition(np.zeros(expected.shape), affine)
    prepared = resample_acquisition(load_acquisition(path), reference)
    analysis = fit_acquisition(prepared, model)
    np.testing.assert_array_equal(analysis.result.status[-1], FitStatus.INVALID_SIGNAL)
    output = export_analysis(analysis, tmp_path / "output")
    exported = nib.load(output / f"{filename}.nii.gz")
    np.testing.assert_allclose(exported.affine, affine)
    values = exported.get_fdata()
    np.testing.assert_allclose(values[:-1], expected[1:], rtol=1e-6)
    assert np.isnan(values[-1]).all()

    project = Project()
    dataset = project.add_dataset(prepared, "Aligned")
    run = project.add_fit(dataset.id, None, analysis, model)
    mask = np.zeros(expected.shape, dtype=bool)
    mask[1:] = True
    region = project.add_segmentation(dataset.id, mask, "Partial coverage")
    primary = project.maps_for_run(run.id)[0]
    result = analyze_regions(project, [primary.id], [region.id])
    restored = load_project(save_project(project, tmp_path / "test.easyqmr"))
    saved = restored.get(result.id).payload
    row = saved.rows[0]
    assert row["unit"] == "ms"
    assert row["valid_voxels"] == 12
    assert row["excluded_voxels"] == 6
    assert row["region_volume_mm3"] == pytest.approx(432)
    assert row["valid_volume_mm3"] == pytest.approx(288)
    assert row["mean"] == pytest.approx(92.5)
    assert row["median"] == pytest.approx(92.5)
    assert row["std"] == pytest.approx(np.std(expected[2:]))
    np.testing.assert_allclose(saved.samples[0], expected[2:].ravel(), rtol=1e-6)
