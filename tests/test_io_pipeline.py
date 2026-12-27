import json

import nibabel as nib
import numpy as np
import pytest

from easyqmr.application.analysis import analyze, sha256_file
from easyqmr.cli import main
from easyqmr.io.acquisition import load_acquisition
from easyqmr.io.export import export_analysis
from easyqmr.io.nifti import load_nifti, sidecar_path
from easyqmr.io.series import load_mask


def test_nifti_preserves_values_geometry_and_ms(nifti_path, series):
    loaded = load_nifti(nifti_path, series.echo_times_ms)
    np.testing.assert_array_equal(loaded.data, series.data)
    np.testing.assert_array_equal(loaded.affine, series.affine)
    sidecar_path(nifti_path).write_text(json.dumps({"EchoTime": [0.01, 0.03, 0.06, 0.09, 0.12]}))
    np.testing.assert_allclose(load_nifti(nifti_path).echo_times_ms, series.echo_times_ms)


def test_nifti_never_guesses_echo_times(nifti_path):
    with pytest.raises(ValueError, match="echo times"):
        load_nifti(nifti_path)
    sidecar_path(nifti_path).write_text('{"EchoTime": 0.02}')
    with pytest.raises(ValueError, match="array"):
        load_nifti(nifti_path)


def test_nifti_acquisition_preserves_distinct_protocol_time_axes(nifti_path):
    sidecar_path(nifti_path).write_text(
        json.dumps({"SpinLockTime": [0, 0.01, 0.02, 0.03, 0.04], "TriggerTime": 0.2})
    )
    acquisition = load_acquisition(nifti_path)
    np.testing.assert_array_equal(acquisition.parameters["SpinLockTime"], [0, 10, 20, 30, 40])
    np.testing.assert_array_equal(acquisition.parameters["TriggerTime"], [200] * 5)
    assert "InversionTime" not in acquisition.parameters


def test_nifti_rejects_unknown_geometry_and_units(nifti_path, series):
    image = nib.load(nifti_path)
    image.header.set_xyzt_units("unknown")
    nib.save(image, nifti_path)
    with pytest.raises(ValueError, match="units"):
        load_nifti(nifti_path, series.echo_times_ms)
    image.header.set_xyzt_units("mm")
    image.set_qform(None, code=0)
    image.set_sform(None, code=0)
    nib.save(image, nifti_path)
    with pytest.raises(ValueError, match="qform"):
        load_nifti(nifti_path, series.echo_times_ms)


def test_export_affine_values_provenance_and_no_patient_identifiers(tmp_path, series):
    analysis = analyze(series)
    output = export_analysis(analysis, tmp_path / "result")
    image = nib.load(output / "t2_ms.nii.gz")
    np.testing.assert_allclose(image.affine, series.affine)
    np.testing.assert_allclose(image.get_fdata(), analysis.result.t2_ms, rtol=1e-6)
    assert image.header.get_xyzt_units()[0] == "mm"
    report = json.loads((output / "report.json").read_text())
    assert report["summary"]["status_counts"]["valid"] == 24
    assert report["output_sha256"]["t2_ms.nii.gz"] == sha256_file(output / "t2_ms.nii.gz")
    assert "patient" not in json.dumps(report).lower()
    assert len(list(output.iterdir())) == 6
    with pytest.raises(FileExistsError):
        export_analysis(analysis, output)


def test_export_rolls_back_on_failure(tmp_path, series, monkeypatch):
    def fail(*args):
        raise OSError("Simulated disk failure")

    monkeypatch.setattr(nib, "save", fail)
    with pytest.raises(OSError, match="disk"):
        export_analysis(analyze(series), tmp_path / "result")
    assert list(tmp_path.iterdir()) == []


def test_complex_inputs_are_rejected_before_real_conversion(tmp_path, series):
    path = tmp_path / "complex.nii"
    image = nib.Nifti1Image(series.data.astype(complex) + 1j, series.affine)
    image.header.set_xyzt_units("mm")
    nib.save(image, path)
    with pytest.raises(ValueError, match="Complex"):
        load_acquisition(path)
    with pytest.raises(ValueError, match="Complex"):
        load_nifti(path, series.echo_times_ms)
    with pytest.raises(ValueError, match="Complex"):
        load_mask(path, series)


def test_mask_requires_binary_values_and_matching_affine(tmp_path, series):
    path = tmp_path / "mask.nii.gz"
    image = nib.Nifti1Image(np.ones(series.shape), series.affine)
    image.header.set_xyzt_units("meter")
    nib.save(image, path)
    with pytest.raises(ValueError, match="units"):
        load_mask(path, series)
    image.header.set_xyzt_units("mm")
    image.set_sform(None, code=0)
    image.set_qform(None, code=0)
    nib.save(image, path)
    with pytest.raises(ValueError, match="qform"):
        load_mask(path, series)
    image.set_sform(series.affine, code=1)
    nib.save(image, path)
    assert load_mask(path, series).all()
    image.get_fdata()[:] = 0.5
    nib.save(image, path)
    with pytest.raises(ValueError, match="binary"):
        load_mask(path, series)
    image.set_sform(np.eye(4), code=1)
    nib.save(image, path)
    with pytest.raises(ValueError, match="affine"):
        load_mask(path, series)


def test_cli_complete_workflow_and_refuses_overwrite(tmp_path, nifti_path, series, capsys):
    args = [
        str(nifti_path),
        str(tmp_path / "result"),
        "--echo-times-ms",
        *[str(value) for value in series.echo_times_ms],
    ]
    assert main(args) == 0
    assert main(args) == 2
    assert "already exists" in capsys.readouterr().err
