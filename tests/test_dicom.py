import numpy as np
import pydicom
import pytest
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid

from easyqmr.application.analysis import analyze
from easyqmr.io.dicom import load_dicom, load_dicom_acquisition, load_dicom_acquisitions


@pytest.fixture
def dicom_directory(tmp_path):
    study, series, frame = generate_uid(), generate_uid(), generate_uid()
    for z in [1, 0]:
        for te in [60, 10, 30, 90]:
            meta = FileMetaDataset()
            meta.TransferSyntaxUID = ExplicitVRLittleEndian
            meta.MediaStorageSOPClassUID = MRImageStorage
            meta.MediaStorageSOPInstanceUID = generate_uid()
            path = tmp_path / f"slice{z}-te{te}.dcm"
            ds = FileDataset(str(path), {}, file_meta=meta, preamble=b"\0" * 128)
            ds.SOPClassUID = MRImageStorage
            ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
            ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.FrameOfReferenceUID = study, series, frame
            ds.PatientName = "PRIVATE^SUBJECT"
            ds.Modality = "MR"
            ds.ImageType = ["ORIGINAL", "PRIMARY", "M"]
            ds.ImagePositionPatient = [10, 20, 30 + z * 4]
            ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
            ds.PixelSpacing = [2, 3]
            ds.SliceThickness = 4
            ds.EchoTime = te
            ds.RepetitionTime = 3000
            ds.FlipAngle = 90
            ds.Rows, ds.Columns = 4, 5
            ds.SamplesPerPixel = 1
            ds.PhotometricInterpretation = "MONOCHROME2"
            ds.BitsAllocated, ds.BitsStored, ds.HighBit = 16, 16, 15
            ds.PixelRepresentation = 0
            # Include a spatial gradient so transposition errors are detectable.
            s0 = 10000 + np.arange(20).reshape(4, 5) * 100
            pixels = np.rint(s0 * np.exp(-te / 80)).astype(np.uint16)
            ds.PixelData = pixels.tobytes()
            ds.save_as(path, enforce_file_format=True)
    return tmp_path


def test_dicom_geometry_scaling_and_t2(dicom_directory):
    series = load_dicom(dicom_directory)
    assert series.data.shape == (5, 4, 2, 4)
    np.testing.assert_array_equal(series.echo_times_ms, [10, 30, 60, 90])
    expected_affine = [[-3, 0, 0, -10], [0, -2, 0, -20], [0, 0, 4, 30], [0, 0, 0, 1]]
    np.testing.assert_allclose(series.affine, expected_affine)
    ds = pydicom.dcmread(dicom_directory / "slice0-te10.dcm")
    np.testing.assert_array_equal(series.data[:, :, 0, 0], ds.pixel_array.T)
    result = analyze(series)
    np.testing.assert_allclose(result.result.t2_ms, 80, rtol=0.001)
    assert "PRIVATE" not in str(result.report)


def test_dicom_import_uses_folder_selection_and_reviews_echo_times(
    desktop_window, dicom_directory, monkeypatch
):
    from PySide6.QtWidgets import QDialog, QFileDialog
    from test_workflows import wait_task

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory", lambda parent, title: str(dicom_directory)
    )

    def review(dialog):
        assert dialog.mode == "import" and not dialog.combine
        assert dialog.combine_check.isHidden()
        assert dialog.fields["EchoTime"].text() == "10"
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AcquisitionEditor, "exec", review)
    desktop_window.import_dicom_action.trigger()
    wait_task(desktop_window)
    np.testing.assert_array_equal(
        desktop_window.workspace.acquisition.parameters["EchoTime"], [10, 30, 60, 90]
    )


@pytest.mark.parametrize(
    "change,match",
    [
        ({"SeriesInstanceUID": generate_uid()}, "mixed series"),
        ({"ImageOrientationPatient": [0, 1, 0, 1, 0, 0]}, "orientation"),
        ({"RepetitionTime": 4000}, "TR"),
        ({"NumberOfFrames": 2}, "single-frame"),
        ({"ImageType": ["ORIGINAL", "PRIMARY", "P"]}, "magnitude"),
    ],
)
def test_rejects_incompatible_dicom(dicom_directory, change, match):
    path = dicom_directory / "slice1-te90.dcm"
    ds = pydicom.dcmread(path)
    for key, value in change.items():
        setattr(ds, key, value)
    ds.save_as(path, enforce_file_format=True)
    with pytest.raises(ValueError, match=match):
        load_dicom(dicom_directory)


def test_missing_echo_is_rejected(dicom_directory):
    (dicom_directory / "slice1-te90.dcm").unlink()
    with pytest.raises(ValueError, match="complete set"):
        load_dicom(dicom_directory)


def test_batch_import_keeps_dicom_series_separate(dicom_directory):
    second_uid = generate_uid()
    for path in list(dicom_directory.glob("*.dcm")):
        ds = pydicom.dcmread(path)
        ds.SeriesInstanceUID = second_uid
        ds.SeriesDescription = "Second protocol"
        ds.SOPInstanceUID = generate_uid()
        ds.file_meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID
        ds.save_as(path.with_name("second-" + path.name), enforce_file_format=True)
    acquisitions = load_dicom_acquisitions(dicom_directory)
    assert len(acquisitions) == 2
    assert len({item.metadata["SeriesInstanceUID"] for item in acquisitions}) == 2
    for item in acquisitions:
        assert item.observation_count == 4
        np.testing.assert_array_equal(item.parameters["EchoTime"], [10, 30, 60, 90])
    with pytest.raises(ValueError, match="mixed series"):
        load_dicom(dicom_directory)


def test_single_echo_anatomical_import_retains_protocol_and_original_metadata(dicom_directory):
    from easyqmr.application.project import ObjectKind, Project
    from easyqmr.io.project import load_project, save_project

    for path in dicom_directory.glob("*.dcm"):
        if "-te10." not in path.name:
            path.unlink()
    acquisition = load_dicom_acquisition(dicom_directory)
    assert acquisition.data.shape == (5, 4, 2, 1)
    assert acquisition.observation_count == 1
    np.testing.assert_array_equal(acquisition.parameters["EchoTime"], [10])
    np.testing.assert_array_equal(acquisition.parameters["RepetitionTime"], [3000])
    assert len(acquisition.metadata["DICOMFrames"]) == 2
    header = acquisition.metadata["DICOMReferenceHeader"]
    assert "00100010" in header  # Original patient-name metadata, kept in the local project.
    assert "7FE00010" not in header
    with pytest.raises(ValueError, match="three"):
        acquisition.echo_series()
    with pytest.raises(ValueError, match="three"):
        load_dicom(dicom_directory)
    project = Project()
    project.add_dataset(acquisition, "Anatomy")
    restored = load_project(save_project(project, dicom_directory / "anatomy.easyqmr"))
    saved = restored.items(ObjectKind.DATASET)[0].payload
    assert saved.metadata == acquisition.metadata
    np.testing.assert_array_equal(saved.data, acquisition.data)
