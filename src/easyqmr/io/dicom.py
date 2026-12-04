"""Conservative adapter for one classic, single-frame MR series."""

from pathlib import Path

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError
from pydicom.uid import MRImageStorage

from easyqmr.core.acquisition import Acquisition

from .series import EchoSeries


def load_dicom(directory: str | Path) -> EchoSeries:
    return load_dicom_acquisition(directory).echo_series()


def load_dicom_acquisition(directory: str | Path) -> Acquisition:
    return _assemble_acquisition(_read_records(directory))


def load_dicom_acquisitions(directory: str | Path) -> list[Acquisition]:
    groups = {}
    for path, ds in _read_records(directory):
        key = (str(ds.StudyInstanceUID), str(ds.SeriesInstanceUID), str(ds.FrameOfReferenceUID))
        groups.setdefault(key, []).append((path, ds))
    return [_assemble_acquisition(records) for records in groups.values()]


def _read_records(directory):
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError("Select a directory containing one DICOM MR series.")
    records = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        try:
            ds = pydicom.dcmread(path)
        except InvalidDicomError:
            if path.suffix.lower() == ".dcm":
                raise ValueError("A .dcm file is not a valid DICOM dataset.") from None
            continue
        if getattr(ds, "Modality", None) != "MR":
            raise ValueError("The directory must contain only one MR series.")
        if (
            getattr(ds, "SOPClassUID", None) != MRImageStorage
            or int(getattr(ds, "NumberOfFrames", 1)) != 1
        ):
            raise ValueError(
                "Only classic single-frame MR is supported; enhanced MR is not yet supported."
            )
        image_type = {str(value).upper() for value in getattr(ds, "ImageType", [])}
        component = str(getattr(ds, "ComplexImageComponent", "MAGNITUDE")).upper()
        if component != "MAGNITUDE" or image_type & {"P", "PHASE", "REAL", "IMAGINARY"}:
            raise ValueError("T2 fitting requires magnitude images.")
        if "MOSAIC" in image_type:
            raise ValueError("DICOM mosaics require explicit conversion before import.")
        required = (
            "StudyInstanceUID",
            "SeriesInstanceUID",
            "FrameOfReferenceUID",
            "SOPInstanceUID",
            "EchoTime",
            "ImagePositionPatient",
            "ImageOrientationPatient",
            "PixelSpacing",
        )
        if any(not hasattr(ds, key) for key in required):
            raise ValueError("DICOM is missing required series, echo or geometry metadata.")
        records.append((path, ds))
    if not records:
        raise ValueError("No classic MR DICOM images found.")
    return records


def _assemble_acquisition(records):
    for key in ("StudyInstanceUID", "SeriesInstanceUID", "FrameOfReferenceUID"):
        if len({str(getattr(ds, key)) for _, ds in records}) != 1:
            raise ValueError(
                "Select one study, series and frame of reference; mixed series are rejected."
            )
    if len({str(ds.SOPInstanceUID) for _, ds in records}) != len(records):
        raise ValueError("Duplicate SOP instances found.")

    reference = records[0][1]
    orientation = np.asarray(reference.ImageOrientationPatient, dtype=float)
    spacing = np.asarray(reference.PixelSpacing, dtype=float)
    if (
        orientation.shape != (6,)
        or spacing.shape != (2,)
        or not np.all(np.isfinite(orientation))
        or not np.all(np.isfinite(spacing))
        or np.any(spacing <= 0)
        or not np.isclose(np.linalg.norm(orientation[:3]), 1, atol=1e-5)
        or not np.isclose(np.linalg.norm(orientation[3:]), 1, atol=1e-5)
        or not np.isclose(orientation[:3] @ orientation[3:], 0, atol=1e-5)
    ):
        raise ValueError("DICOM orientation/spacing must define orthogonal unit directions.")
    normal = np.cross(orientation[:3], orientation[3:])
    echo_times = np.array(sorted({float(ds.EchoTime) for _, ds in records}))
    if not np.all(np.isfinite(echo_times)) or np.any(echo_times < 0):
        raise ValueError("DICOM echo times must be finite and nonnegative.")
    # Position is measured along the slice normal, not SliceLocation or filename.
    positions = []
    cells = {}
    for _, ds in records:
        if (int(ds.Rows), int(ds.Columns)) != (int(reference.Rows), int(reference.Columns)):
            raise ValueError("All echoes must have the same matrix dimensions.")
        if not np.allclose(ds.ImageOrientationPatient, orientation, atol=1e-5) or not np.allclose(
            ds.PixelSpacing, spacing, atol=1e-5
        ):
            raise ValueError("All echoes must share orientation and spacing.")
        for key in ("RepetitionTime", "FlipAngle"):
            if hasattr(ds, key) != hasattr(reference, key):
                raise ValueError("Acquisition metadata must be consistent across echoes.")
            if hasattr(ds, key) and not np.isclose(
                float(getattr(ds, key)), float(getattr(reference, key)), atol=1e-3
            ):
                raise ValueError("TR and flip angle must remain constant across echoes.")
        position = np.asarray(ds.ImagePositionPatient, dtype=float)
        if position.shape != (3,) or not np.all(np.isfinite(position)):
            raise ValueError("DICOM position must contain three finite coordinates.")
        location = float(position @ normal)
        matches = [i for i, pos in enumerate(positions) if abs(pos @ normal - location) < 1e-3]
        if matches:
            slice_index = matches[0]
            if not np.allclose(position, positions[slice_index], atol=1e-3):
                raise ValueError("Echoes at the same slice must share the same position.")
        else:
            slice_index = len(positions)
            positions.append(position)
        echo_index = int(np.searchsorted(echo_times, float(ds.EchoTime)))
        key = (slice_index, echo_index)
        if key in cells:
            raise ValueError("Duplicate slice/echo combination; averaging must be explicit.")
        cells[key] = ds
    if len(cells) != len(positions) * len(echo_times):
        raise ValueError("Every slice must contain the same complete set of echo times.")
    order = np.argsort([position @ normal for position in positions])
    ordered_positions = np.array(positions)[order]
    if len(positions) > 1:
        differences = np.diff(ordered_positions, axis=0)
        slice_vector = differences[0]
        if not np.allclose(differences, slice_vector, atol=1e-3):
            raise ValueError(
                "Irregular slice spacing or missing slices; import cannot invent geometry."
            )
    else:
        thickness = float(
            getattr(reference, "SpacingBetweenSlices", getattr(reference, "SliceThickness", 0))
        )
        if not np.isfinite(thickness) or thickness <= 0:
            raise ValueError("A single slice requires positive slice spacing/thickness.")
        slice_vector = normal * thickness

    data = np.empty((int(reference.Columns), int(reference.Rows), len(positions), len(echo_times)))
    for z, original_index in enumerate(order):
        for echo in range(len(echo_times)):
            ds = cells[(int(original_index), echo)]
            if "ModalityLUTSequence" in ds or "RealWorldValueMappingSequence" in ds:
                raise ValueError(
                    "Nonlinear or real-world DICOM scaling requires a dedicated adapter."
                )
            slope = float(getattr(ds, "RescaleSlope", 1))
            intercept = float(getattr(ds, "RescaleIntercept", 0))
            if not np.isfinite(slope) or slope <= 0 or not np.isfinite(intercept):
                raise ValueError("DICOM rescale slope must be positive and scaling must be finite.")
            data[:, :, z, echo] = (ds.pixel_array.astype(float) * slope + intercept).T

    affine_lps = np.eye(4)
    affine_lps[:3, 0] = orientation[:3] * spacing[1]
    affine_lps[:3, 1] = orientation[3:] * spacing[0]
    affine_lps[:3, 2] = slice_vector
    affine_lps[:3, 3] = ordered_positions[0]
    affine_ras = np.diag([-1, -1, 1, 1]) @ affine_lps
    parameters = {"EchoTime": echo_times}
    for key in ("RepetitionTime", "FlipAngle"):
        if hasattr(reference, key):
            parameters[key] = np.repeat(float(getattr(reference, key)), len(echo_times))
    header = pydicom.dcmread(records[0][0], stop_before_pixels=True).to_json_dict()
    metadata = {
        "SeriesDescription": str(getattr(reference, "SeriesDescription", "DICOM series")),
        "StudyInstanceUID": str(reference.StudyInstanceUID),
        "SeriesInstanceUID": str(reference.SeriesInstanceUID),
        "FrameOfReferenceUID": str(reference.FrameOfReferenceUID),
        "DICOMReferenceHeader": header,
        "DICOMFrames": [
            {
                "SOPInstanceUID": str(ds.SOPInstanceUID),
                "EchoTime": float(ds.EchoTime),
                "ImagePositionPatient": [float(value) for value in ds.ImagePositionPatient],
                "RescaleSlope": float(getattr(ds, "RescaleSlope", 1)),
                "RescaleIntercept": float(getattr(ds, "RescaleIntercept", 0)),
            }
            for _, ds in records
        ],
    }
    return Acquisition(
        data, affine_ras, parameters, metadata, tuple(path for path, _ in records), "DICOM"
    )
