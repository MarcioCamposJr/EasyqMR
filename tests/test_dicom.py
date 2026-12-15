import numpy as np
import pydicom
import pytest
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.uid import (
    EnhancedMRImageStorage,
    ExplicitVRLittleEndian,
    MRImageStorage,
    RLELossless,
    generate_uid,
)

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


def test_dicom_import_separates_magnitude_and_phase_in_the_same_series(dicom_directory):
    from easyqmr.application.acquisitions import validate_combination

    for path in list(dicom_directory.glob("*.dcm")):
        ds = pydicom.dcmread(path)
        ds.ImageType = ["ORIGINAL", "PRIMARY", "PHASE MAP", "P"]
        ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
        ds.RescaleIntercept = -12000
        ds.RescaleSlope = 1
        ds.save_as(path.with_name(f"phase-{path.name}"), enforce_file_format=True)

    acquisitions = load_dicom_acquisitions(dicom_directory)
    components = {item.metadata["ComplexImageComponent"]: item for item in acquisitions}
    assert set(components) == {"MAGNITUDE", "PHASE"}
    assert all(item.data.shape == (5, 4, 2, 4) for item in acquisitions)
    np.testing.assert_array_equal(components["PHASE"].data, components["MAGNITUDE"].data - 12000)
    components["MAGNITUDE"].echo_series()
    with pytest.raises(ValueError, match="requires magnitude"):
        components["PHASE"].echo_series()
    with pytest.raises(ValueError, match="imported separately"):
        validate_combination(acquisitions)


@pytest.mark.parametrize(
    ("tag", "parameter"),
    [
        ("InversionTime", "InversionTime"),
        ("TriggerTime", "TriggerTime"),
        ("RepetitionTime", "RepetitionTime"),
        ("FlipAngle", "FlipAngle"),
        ("TemporalPositionIdentifier", "TemporalPosition"),
    ],
)
def test_dicom_import_groups_by_recorded_protocol_axis(dicom_directory, tag, parameter):
    for path in dicom_directory.glob("*.dcm"):
        ds = pydicom.dcmread(path)
        value = int(ds.EchoTime)
        if tag == "InversionTime":
            del ds.EchoTime
        else:
            ds.EchoTime = 10
        setattr(ds, tag, value)
        ds.save_as(path, enforce_file_format=True)

    acquisition = load_dicom_acquisition(dicom_directory)
    np.testing.assert_array_equal(acquisition.parameters[parameter], [10, 30, 60, 90])
    for position in range(2):
        for observation, value in enumerate((10, 30, 60, 90)):
            ds = pydicom.dcmread(dicom_directory / f"slice{position}-te{value}.dcm")
            np.testing.assert_array_equal(
                acquisition.data[:, :, position, observation], ds.pixel_array.T
            )
    if tag == "TriggerTime":
        assert "InversionTime" not in acquisition.parameters


def test_multiple_varying_parameters_can_be_imported_without_enabling_echo_fitting(dicom_directory):
    for path in dicom_directory.glob("*.dcm"):
        ds = pydicom.dcmread(path)
        ds.DiffusionBValue = 10 * float(ds.EchoTime)
        ds.save_as(path, enforce_file_format=True)
    acquisition = load_dicom_acquisition(dicom_directory)
    np.testing.assert_array_equal(acquisition.parameters["EchoTime"], [10, 30, 60, 90])
    np.testing.assert_array_equal(acquisition.parameters["BValue"], [100, 300, 600, 900])
    with pytest.raises(ValueError, match="constant b-value"):
        acquisition.echo_series()


@pytest.fixture
def philips_diffusion(dicom_directory):
    for path in dicom_directory.glob("*.dcm"):
        ds = pydicom.dcmread(path)
        ds.Manufacturer = "Philips Medical Systems"
        ds.DiffusionBValue = {10: 0, 30: 50, 60: 500, 90: 1500}[float(ds.EchoTime)]
        ds.DiffusionGradientOrientation = [0, 0, 0]
        ds.EchoTime = 104.578
        mapping = Dataset()
        mapping.RealWorldValueSlope = 9.85
        mapping.RealWorldValueIntercept = 0
        ds.RealWorldValueMappingSequence = [mapping]
        ds.save_as(path, enforce_file_format=True)
    return dicom_directory


def test_philips_diffusion_maps_stored_pixels_and_sorts_by_b_value(philips_diffusion):
    acquisition = load_dicom_acquisition(philips_diffusion)
    assert acquisition.data.shape == (5, 4, 2, 4)
    np.testing.assert_array_equal(acquisition.parameters["BValue"], [0, 50, 500, 1500])
    np.testing.assert_array_equal(acquisition.parameters["EchoTime"], [104.578] * 4)
    for path in philips_diffusion.glob("*.dcm"):
        ds = pydicom.dcmread(path)
        position = int(ds.ImagePositionPatient[2] > 30)
        observation = [0, 50, 500, 1500].index(ds.DiffusionBValue)
        np.testing.assert_array_equal(
            acquisition.data[:, :, position, observation], ds.pixel_array.T * 9.85
        )
    assert acquisition.metadata["DICOMIntensityScaling"] == "RealWorldValueMapping"
    with pytest.raises(ValueError, match="constant b-value"):
        acquisition.echo_series()


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ("duplicate", "Duplicate DICOM slice"),
        ("direction", "direction must match"),
        ("multiple mappings", "one linear real-world"),
        ("outside range", "outside the real-world mapping range"),
    ],
)
def test_rejects_ambiguous_diffusion_or_out_of_range_scaling(philips_diffusion, change, match):
    path = philips_diffusion / "slice1-te90.dcm"
    ds = pydicom.dcmread(path)
    mapping = ds.RealWorldValueMappingSequence[0]
    if change == "duplicate":
        ds.DiffusionBValue = 500
    elif change == "direction":
        ds.DiffusionGradientOrientation = [1, 0, 0]
    elif change == "multiple mappings":
        ds.RealWorldValueMappingSequence.append(mapping)
    else:
        mapping.add_new(0x00409216, "US", 0)  # RealWorldValueFirstValueMapped
        mapping.add_new(0x00409211, "US", 1)  # RealWorldValueLastValueMapped
        code = Dataset()
        code.CodeValue = "1"
        code.CodingSchemeDesignator = "UCUM"
        code.CodeMeaning = "no units"
        mapping.MeasurementUnitsCodeSequence = [code]
    ds.save_as(path, enforce_file_format=True)
    with pytest.raises(ValueError, match=match):
        load_dicom_acquisition(philips_diffusion)


@pytest.fixture
def enhanced_mr(dicom_directory):
    def item(**values):
        dataset = Dataset()
        dataset.update(values)
        return [dataset]

    files = sorted(dicom_directory.glob("*.dcm"), reverse=True)
    images = [pydicom.dcmread(path) for path in files]
    reference = images[0]
    reference.SOPClassUID = reference.file_meta.MediaStorageSOPClassUID = EnhancedMRImageStorage
    reference.SeriesDescription = "Enhanced MR"
    reference.NumberOfFrames = len(images)
    reference.SharedFunctionalGroupsSequence = item(
        PixelMeasuresSequence=item(PixelSpacing=reference.PixelSpacing, SliceThickness=4),
        PlaneOrientationSequence=item(ImageOrientationPatient=reference.ImageOrientationPatient),
        MRTimingAndRelatedParametersSequence=item(RepetitionTime=3000, FlipAngle=90),
        MRImageFrameTypeSequence=item(
            FrameType=["ORIGINAL", "PRIMARY", "OTHER", "NONE"], ComplexImageComponent="MAGNITUDE"
        ),
    )
    pixels = b"".join(ds.PixelData for ds in images)
    reference.PerFrameFunctionalGroupsSequence = [
        item(
            PlanePositionSequence=item(ImagePositionPatient=ds.ImagePositionPatient),
            MREchoSequence=item(EffectiveEchoTime=float(ds.EchoTime)),
            PixelValueTransformationSequence=item(
                RescaleSlope=i + 1, RescaleIntercept=10 - i, RescaleType="US"
            ),
            FrameContentSequence=item(
                StackID="1", InStackPositionNumber=int(ds.ImagePositionPatient[2] > 30) + 1
            ),
        )[0]
        for i, ds in enumerate(images)
    ]
    for attribute in (
        "EchoTime",
        "RepetitionTime",
        "FlipAngle",
        "ImagePositionPatient",
        "ImageOrientationPatient",
        "PixelSpacing",
        "SliceThickness",
    ):
        delattr(reference, attribute)
    for path in files:
        path.unlink()
    reference.PixelData = pixels
    path = dicom_directory / "enhanced.dcm"
    reference.save_as(path, enforce_file_format=True)
    return path


@pytest.mark.parametrize("compressed", [False, True])
def test_enhanced_mr_preserves_geometry_and_per_frame_scaling(enhanced_mr, compressed):
    ds = pydicom.dcmread(enhanced_mr)
    if compressed:
        ds.compress(RLELossless)
        ds.save_as(enhanced_mr, enforce_file_format=True)
    acquisitions = load_dicom_acquisitions(enhanced_mr.parent)
    assert len(acquisitions) == 1
    acquisition = acquisitions[0]
    assert acquisition.sources == (enhanced_mr,)
    assert acquisition.data.shape == (5, 4, 2, 4)
    np.testing.assert_array_equal(acquisition.parameters["EchoTime"], [10, 30, 60, 90])
    np.testing.assert_array_equal(acquisition.parameters["RepetitionTime"], [3000] * 4)
    np.testing.assert_array_equal(acquisition.parameters["FlipAngle"], [90] * 4)
    np.testing.assert_allclose(
        acquisition.affine, [[-3, 0, 0, -10], [0, -2, 0, -20], [0, 0, 4, 30], [0, 0, 0, 1]]
    )
    for i, frame in enumerate(ds.PerFrameFunctionalGroupsSequence):
        position = frame.PlanePositionSequence[0].ImagePositionPatient
        z = int(position[2] > 30)
        te = frame.MREchoSequence[0].EffectiveEchoTime
        e = [10, 30, 60, 90].index(te)
        expected = ds.pixel_array[i].astype(float) * (i + 1) + (10 - i)
        np.testing.assert_array_equal(acquisition.data[:, :, z, e], expected.T)
        assert acquisition.metadata["DICOMFrames"][i]["FrameNumber"] == i + 1
    assert "52009230" in acquisition.metadata["DICOMReferenceHeader"]


def test_enhanced_mr_real_world_scaling_is_applied_to_stored_pixels(enhanced_mr):
    ds = pydicom.dcmread(enhanced_mr)
    mapping = Dataset()
    mapping.RealWorldValueSlope = 2
    mapping.RealWorldValueIntercept = 7
    mapping.add_new(0x00409216, "US", 0)  # RealWorldValueFirstValueMapped
    mapping.add_new(0x00409211, "US", 65535)  # RealWorldValueLastValueMapped
    units = Dataset()
    units.CodeValue = "1"
    units.CodingSchemeDesignator = "UCUM"
    units.CodeMeaning = "no units"
    mapping.MeasurementUnitsCodeSequence = [units]
    ds.SharedFunctionalGroupsSequence[0].RealWorldValueMappingSequence = [mapping]
    ds.save_as(enhanced_mr, enforce_file_format=True)

    acquisition = load_dicom_acquisition(enhanced_mr.parent)
    for i, frame in enumerate(ds.PerFrameFunctionalGroupsSequence):
        z = int(frame.PlanePositionSequence[0].ImagePositionPatient[2] > 30)
        e = [10, 30, 60, 90].index(frame.MREchoSequence[0].EffectiveEchoTime)
        np.testing.assert_array_equal(acquisition.data[:, :, z, e], ds.pixel_array[i].T * 2 + 7)


def test_enhanced_mr_keeps_inversion_times_and_temporal_positions(enhanced_mr):
    ds = pydicom.dcmread(enhanced_mr)
    inversion_times = {10: 100, 30: 200, 60: 300, 90: 400}
    for frame in ds.PerFrameFunctionalGroupsSequence:
        inversion = inversion_times[frame.MREchoSequence[0].EffectiveEchoTime]
        del frame.MREchoSequence
        modifier = Dataset()
        modifier.InversionTimes = inversion
        frame.MRModifierSequence = [modifier]
        frame.FrameContentSequence[0].TemporalPositionIndex = inversion // 100
    ds.save_as(enhanced_mr, enforce_file_format=True)

    acquisition = load_dicom_acquisition(enhanced_mr.parent)
    assert acquisition.observation_count == 4
    np.testing.assert_array_equal(acquisition.parameters["InversionTime"], [100, 200, 300, 400])
    np.testing.assert_array_equal(acquisition.parameters["TemporalPosition"], [1, 2, 3, 4])
    assert "EchoTime" not in acquisition.parameters


@pytest.mark.parametrize("slice_count", [1, 2])
def test_enhanced_mr_without_echo_metadata_imports_one_anatomical_volume(enhanced_mr, slice_count):
    ds = pydicom.dcmread(enhanced_mr)
    indices = [
        i
        for i, frame in enumerate(ds.PerFrameFunctionalGroupsSequence)
        if frame.MREchoSequence[0].EffectiveEchoTime == 10
    ][:slice_count]
    ds.PixelData = ds.pixel_array[indices].tobytes()
    ds.PerFrameFunctionalGroupsSequence = [ds.PerFrameFunctionalGroupsSequence[i] for i in indices]
    ds.NumberOfFrames = len(indices)
    for frame in ds.PerFrameFunctionalGroupsSequence:
        del frame.MREchoSequence
    ds.save_as(enhanced_mr, enforce_file_format=True)
    acquisition = load_dicom_acquisition(enhanced_mr.parent)
    assert acquisition.data.shape == (5, 4, slice_count, 1)
    np.testing.assert_array_equal(acquisition.affine[:3, 2], [0, 0, 4])
    assert "EchoTime" not in acquisition.parameters
    with pytest.raises(ValueError, match="explicit echo times"):
        acquisition.echo_series()


@pytest.mark.parametrize(
    "change,match", [("position", "position"), ("stack", "spatial stack"), ("echo", "every frame")]
)
def test_rejects_ambiguous_enhanced_frames(enhanced_mr, change, match):
    ds = pydicom.dcmread(enhanced_mr)
    frame = ds.PerFrameFunctionalGroupsSequence[0]
    if change == "position":
        del frame.PlanePositionSequence
    elif change == "stack":
        frame.FrameContentSequence[0].StackID = "2"
    else:
        del frame.MREchoSequence
    ds.save_as(enhanced_mr, enforce_file_format=True)
    with pytest.raises(ValueError, match=match):
        load_dicom_acquisition(enhanced_mr.parent)


@pytest.mark.parametrize("directory_fixture", ["dicom_directory", "enhanced_mr"])
def test_dicom_import_uses_folder_selection_and_reviews_echo_times(
    desktop_window, directory_fixture, request, monkeypatch
):
    from PySide6.QtWidgets import QDialog, QFileDialog
    from test_workflows import wait_task

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    path = request.getfixturevalue(directory_fixture)
    dicom_directory = path if path.is_dir() else path.parent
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
        ({"RepetitionTime": 4000}, "complete set"),
        ({"NumberOfFrames": 2}, "single-frame"),
        ({"ImageType": ["ORIGINAL", "PRIMARY", "P"]}, "image component"),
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
