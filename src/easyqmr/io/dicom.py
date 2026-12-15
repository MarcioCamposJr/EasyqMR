"""Import classic and enhanced DICOM MR series into spatial acquisitions."""

from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import Dataset
from pydicom.errors import InvalidDicomError
from pydicom.uid import (
    EnhancedMRImageStorage,
    LegacyConvertedEnhancedMRImageStorage,
    MRImageStorage,
)

from easyqmr.core.acquisition import Acquisition

from .series import EchoSeries

ENHANCED_MR = (EnhancedMRImageStorage, LegacyConvertedEnhancedMRImageStorage)
DICOM_PARAMETERS = {
    "EchoTime": "EchoTime",
    "InversionTime": "InversionTime",
    "TriggerTime": "TriggerTime",
    "RepetitionTime": "RepetitionTime",
    "FlipAngle": "FlipAngle",
    "BValue": "DiffusionBValue",
    "TemporalPosition": "TemporalPositionIndex",
}
COMPONENT_MARKERS = {
    "M": "MAGNITUDE",
    "MAGNITUDE": "MAGNITUDE",
    "P": "PHASE",
    "PHASE": "PHASE",
    "PHASE MAP": "PHASE",
    "R": "REAL",
    "REAL": "REAL",
    "I": "IMAGINARY",
    "IMAGINARY": "IMAGINARY",
}


def load_dicom(directory: str | Path) -> EchoSeries:
    return load_dicom_acquisition(directory).echo_series()


def load_dicom_acquisition(directory: str | Path) -> Acquisition:
    groups = _group_frames(directory)
    if len(groups) != 1:
        raise ValueError("Select one DICOM series and image component; mixed series are rejected.")
    key, frames = next(iter(groups.items()))
    return _assemble_acquisition(frames, key[-1])


def load_dicom_acquisitions(directory: str | Path) -> list[Acquisition]:
    groups = _group_frames(directory)
    return [_assemble_acquisition(frames, key[-1]) for key, frames in groups.items()]


def _group_frames(directory):
    groups = {}
    instances = set()
    for path, ds in _read_records(directory):
        key = (str(ds.StudyInstanceUID), str(ds.SeriesInstanceUID), str(ds.FrameOfReferenceUID))
        if ds.SOPInstanceUID in instances:
            raise ValueError("Duplicate DICOM SOP instances found.")
        instances.add(ds.SOPInstanceUID)
        frames = enumerate(_enhanced_frames(ds)) if ds.SOPClassUID in ENHANCED_MR else [(None, ds)]
        for index, frame in frames:
            component = _image_component(frame)
            groups.setdefault((*key, component), []).append((path, frame, ds, index))
    return groups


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
        sop_class = getattr(ds, "SOPClassUID", None)
        if sop_class != MRImageStorage and sop_class not in ENHANCED_MR:
            raise ValueError("Select classic or Enhanced MR DICOM image files.")
        required = (
            "StudyInstanceUID",
            "SeriesInstanceUID",
            "FrameOfReferenceUID",
            "SOPInstanceUID",
            "Rows",
            "Columns",
        )
        if sop_class == MRImageStorage:
            if int(getattr(ds, "NumberOfFrames", 1)) != 1:
                raise ValueError("Classic MR DICOM files must be single-frame.")
            required += (
                "ImagePositionPatient",
                "ImageOrientationPatient",
                "PixelSpacing",
            )
        if any(not hasattr(ds, key) for key in required):
            raise ValueError("DICOM is missing required series or geometry metadata.")
        records.append((path, ds))
    if not records:
        raise ValueError("No MR DICOM images found.")
    return records


def _image_component(frame):
    image_type = frame.get("ImageType") or ()
    if isinstance(image_type, str):
        image_type = (image_type,)
    image_type = {str(value).upper() for value in image_type}
    if "MOSAIC" in image_type:
        raise ValueError("DICOM mosaics require explicit conversion before import.")
    components = {COMPONENT_MARKERS[value] for value in image_type if value in COMPONENT_MARKERS}
    component = str(frame.get("ComplexImageComponent") or "").upper()
    if component:
        components.add(COMPONENT_MARKERS.get(component, component))
    if len(components) > 1 or components.difference(COMPONENT_MARKERS.values()):
        raise ValueError("DICOM image component metadata is ambiguous or unsupported.")
    return next(iter(components), "MAGNITUDE")


def _enhanced_frames(ds):
    per_frame = ds.get("PerFrameFunctionalGroupsSequence", [])
    shared = ds.get("SharedFunctionalGroupsSequence", [])
    if not per_frame or len(per_frame) != ds.get("NumberOfFrames") or len(shared) > 1:
        raise ValueError("Enhanced MR frame count does not match the functional groups.")
    shared = shared[0] if shared else Dataset()

    fields = {
        "PlanePositionSequence": ("ImagePositionPatient",),
        "PlaneOrientationSequence": ("ImageOrientationPatient",),
        "PixelMeasuresSequence": ("PixelSpacing", "SliceThickness", "SpacingBetweenSlices"),
        "MRTimingAndRelatedParametersSequence": ("RepetitionTime", "FlipAngle"),
        "MRModifierSequence": ("InversionTimes",),
        "PixelValueTransformationSequence": ("RescaleSlope", "RescaleIntercept"),
        "FrameContentSequence": ("StackID", "TemporalPositionIndex"),
        "MRDiffusionSequence": (
            "DiffusionBValue",
            "DiffusionDirectionality",
            "DiffusionGradientDirectionSequence",
        ),
    }

    def group(frame_groups, name):
        items = frame_groups.get(name, shared.get(name, []))
        if len(items) > 1:
            raise ValueError(f"Enhanced MR requires one item in {name}.")
        return items[0] if items else Dataset()

    for frame_groups in per_frame:
        frame = Dataset()
        frame.Rows, frame.Columns = ds.Rows, ds.Columns
        for name, keys in fields.items():
            item = group(frame_groups, name)
            for key in keys:
                value = item.get(key, ds.get(key))
                if value is not None:
                    setattr(frame, key, value)
        if any(
            key not in frame
            for key in ("ImagePositionPatient", "ImageOrientationPatient", "PixelSpacing")
        ):
            raise ValueError("Enhanced MR is missing frame position, orientation or spacing.")
        time = group(frame_groups, "MREchoSequence").get("EffectiveEchoTime", ds.get("EchoTime"))
        if time not in (None, ""):
            frame.EchoTime = time
        inversion = frame.get("InversionTimes", ds.get("InversionTime"))
        if inversion not in (None, ""):
            if not np.isscalar(inversion):
                raise ValueError("Enhanced MR requires one inversion time per frame.")
            frame.InversionTime = inversion
        trigger = ds.get("TriggerTime")
        if trigger not in (None, ""):
            frame.TriggerTime = trigger
        image_type = group(frame_groups, "MRImageFrameTypeSequence")
        frame.ImageType = image_type.get("FrameType", ds.get("ImageType", []))
        component = image_type.get("ComplexImageComponent", ds.get("ComplexImageComponent"))
        if component:
            frame.ComplexImageComponent = component
        name = "RealWorldValueMappingSequence"
        mappings = [item[name].value for item in (ds, shared, frame_groups) if name in item]
        if len(mappings) > 1:
            raise ValueError("Enhanced MR contains conflicting real-world mapping locations.")
        if mappings:
            frame.RealWorldValueMappingSequence = mappings[0]
        yield frame


def _diffusion_direction(frame):
    directions = frame.get("DiffusionGradientDirectionSequence", [])
    if len(directions) > 1:
        raise ValueError(
            "Multiple DICOM diffusion gradient directions in one frame are unsupported."
        )
    gradient = (directions[0] if directions else frame).get("DiffusionGradientOrientation", [])
    if len(gradient) and (len(gradient) != 3 or not np.all(np.isfinite(gradient))):
        raise ValueError("DICOM diffusion gradient orientation must contain three finite values.")
    return frame.get("DiffusionDirectionality"), tuple(gradient)


def _linear_real_world_scaling(frame, source, pixels):
    mapping = frame.RealWorldValueMappingSequence[0]
    slope = float(mapping.get("RealWorldValueSlope", np.nan))
    intercept = float(mapping.get("RealWorldValueIntercept", np.nan))
    if not np.isfinite(slope) or slope <= 0 or not np.isfinite(intercept):
        raise ValueError("DICOM real-world scaling requires a positive slope and finite intercept.")

    first = mapping.get(
        "RealWorldValueFirstValueMapped", mapping.get("DoubleFloatRealWorldValueFirstValueMapped")
    )
    last = mapping.get(
        "RealWorldValueLastValueMapped", mapping.get("DoubleFloatRealWorldValueLastValueMapped")
    )
    units = mapping.get("MeasurementUnitsCodeSequence", [])
    if (
        first is None
        and last is None
        and not units
        and source.SOPClassUID == MRImageStorage
        and source.get("Manufacturer") == "Philips Medical Systems"
        and "DiffusionBValue" in frame
        and "RescaleSlope" not in frame
        and "RescaleIntercept" not in frame
        and intercept == 0
    ):
        # shortcut: apply unbounded Philips diffusion scaling, honor explicit ranges when present.
        return slope, intercept
    if first is None or last is None or not np.all(np.isfinite((first, last))) or first > last:
        raise ValueError("DICOM real-world scaling requires a valid stored pixel range.")
    if len(units) != 1 or not units[0].get("CodeMeaning"):
        raise ValueError("DICOM real-world scaling requires one measurement unit code.")
    if pixels.min() < first or pixels.max() > last:
        raise ValueError("DICOM pixel values fall outside the real-world mapping range.")
    return slope, intercept


def _assemble_acquisition(items, component):
    records = {path: ds for path, _, ds, _ in items}
    frames = [(frame, ds, index) for _, frame, ds, index in items]
    if len({frame.get("StackID") for frame, _, index in frames if index is not None}) > 1:
        raise ValueError("Enhanced MR requires one spatial stack per image set.")

    reference = frames[0][0]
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
    columns = {}
    for parameter, tag in DICOM_PARAMETERS.items():
        if parameter == "TemporalPosition":
            values = [
                frame.get(tag, frame.get("TemporalPositionIdentifier")) for frame, _, _ in frames
            ]
        else:
            values = [frame.get(tag) for frame, _, _ in frames]
        if all(value in (None, "") for value in values):
            continue
        if any(value in (None, "") for value in values):
            raise ValueError(f"DICOM {tag} must be available for every frame or absent throughout.")
        values = [float(value) for value in values]
        if not all(np.isfinite(value) and value >= 0 for value in values):
            raise ValueError(f"DICOM {tag} must be finite and nonnegative.")
        if parameter in ("RepetitionTime", "FlipAngle") and np.allclose(
            values, values[0], atol=1e-3
        ):
            values = [values[0]] * len(values)
        columns[parameter] = values
    frame_parameters = list(zip(*columns.values(), strict=True)) if columns else [()] * len(frames)
    observations = sorted(set(frame_parameters))
    observation_indices = {values: index for index, values in enumerate(observations)}
    gradients = {}
    # Position is measured along the slice normal, not SliceLocation or filename.
    positions = []
    cells = {}
    for (ds, source, frame_index), values in zip(frames, frame_parameters, strict=True):
        if (int(ds.Rows), int(ds.Columns)) != (int(reference.Rows), int(reference.Columns)):
            raise ValueError("All DICOM observations must have the same matrix dimensions.")
        if not np.allclose(ds.ImageOrientationPatient, orientation, atol=1e-5) or not np.allclose(
            ds.PixelSpacing, spacing, atol=1e-5
        ):
            raise ValueError("All DICOM observations must share orientation and spacing.")
        position = np.asarray(ds.ImagePositionPatient, dtype=float)
        if position.shape != (3,) or not np.all(np.isfinite(position)):
            raise ValueError("DICOM position must contain three finite coordinates.")
        location = float(position @ normal)
        matches = [i for i, pos in enumerate(positions) if abs(pos @ normal - location) < 1e-3]
        if matches:
            slice_index = matches[0]
            if not np.allclose(position, positions[slice_index], atol=1e-3):
                raise ValueError("Observations at the same slice must share the same position.")
        else:
            slice_index = len(positions)
            positions.append(position)
        observation = observation_indices[values]
        if "BValue" in columns:
            direction = _diffusion_direction(ds)
            if gradients.setdefault(observation, direction) != direction:
                raise ValueError(
                    "DICOM diffusion direction must match across slices of each volume."
                )
        key = (slice_index, observation)
        if key in cells:
            raise ValueError(
                "Duplicate DICOM slice/observation for the recorded acquisition parameters. "
                "Repeated images require explicit timing or ordering."
            )
        cells[key] = ds, source, frame_index
    if len(cells) != len(positions) * len(observations):
        raise ValueError("Every slice must contain the same complete set of DICOM observations.")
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

    uses_real_world = "RealWorldValueMappingSequence" in reference
    if any(("RealWorldValueMappingSequence" in ds) != uses_real_world for ds, _, _ in frames):
        raise ValueError("DICOM real-world scaling must be present on every image in the series.")
    if uses_real_world and any(
        len(ds.RealWorldValueMappingSequence) != 1
        or "RealWorldValueLUTData" in ds.RealWorldValueMappingSequence[0]
        for ds, _, _ in frames
    ):
        raise ValueError("DICOM import requires one linear real-world value mapping per image.")
    data = np.empty(
        (int(reference.Columns), int(reference.Rows), len(positions), len(observations))
    )
    for z, original_index in enumerate(order):
        for observation in range(len(observations)):
            ds, source, frame_index = cells[(int(original_index), observation)]
            if "ModalityLUTSequence" in source:
                raise ValueError("DICOM modality lookup tables require a dedicated adapter.")
            pixels = source.pixel_array
            if frame_index is not None and source.NumberOfFrames > 1:
                if pixels.shape != (source.NumberOfFrames, source.Rows, source.Columns):
                    raise ValueError("Enhanced MR pixel data does not match the declared frames.")
                pixels = pixels[frame_index]
            if pixels.shape != (source.Rows, source.Columns):
                raise ValueError("DICOM pixel data must contain one grayscale image per frame.")
            if uses_real_world:
                slope, intercept = _linear_real_world_scaling(ds, source, pixels)
                mapping = ds.RealWorldValueMappingSequence[0]
                first_mapping = reference.RealWorldValueMappingSequence[0]
                if any(
                    mapping.get(key) != first_mapping.get(key)
                    for key in ("MeasurementUnitsCodeSequence", "QuantityDefinitionSequence")
                ):
                    raise ValueError("DICOM real-world units and quantity must match.")
            else:
                slope = float(getattr(ds, "RescaleSlope", 1))
                intercept = float(getattr(ds, "RescaleIntercept", 0))
                if not np.isfinite(slope) or slope <= 0 or not np.isfinite(intercept):
                    raise ValueError(
                        "DICOM rescale slope must be positive and scaling must be finite."
                    )
            scaled = pixels.astype(float) * slope + intercept
            if not np.all(np.isfinite(scaled)):
                raise ValueError("DICOM scaling produced nonfinite pixel values.")
            data[:, :, z, observation] = scaled.T

    affine_lps = np.eye(4)
    affine_lps[:3, 0] = orientation[:3] * spacing[1]
    affine_lps[:3, 1] = orientation[3:] * spacing[0]
    affine_lps[:3, 2] = slice_vector
    affine_lps[:3, 3] = ordered_positions[0]
    affine_ras = np.diag([-1, -1, 1, 1]) @ affine_lps
    parameters = {
        parameter: [values[index] for values in observations]
        for index, parameter in enumerate(columns)
    }
    path, source = next(iter(records.items()))
    header = pydicom.dcmread(path, stop_before_pixels=True).to_json_dict()
    metadata = {
        "SeriesDescription": str(getattr(source, "SeriesDescription", "DICOM series")),
        "StudyInstanceUID": str(source.StudyInstanceUID),
        "SeriesInstanceUID": str(source.SeriesInstanceUID),
        "FrameOfReferenceUID": str(source.FrameOfReferenceUID),
        "ComplexImageComponent": component,
        "DICOMReferenceHeader": header,
        **({"DICOMIntensityScaling": "RealWorldValueMapping"} if uses_real_world else {}),
        "DICOMFrames": [
            {
                "SOPInstanceUID": str(parent.SOPInstanceUID),
                **({"FrameNumber": index + 1} if index is not None else {}),
                **dict(zip(columns, values, strict=True)),
                **(
                    {"RealWorldValueMapping": ds.RealWorldValueMappingSequence[0].to_json_dict()}
                    if uses_real_world
                    else {}
                ),
                "ImagePositionPatient": [float(value) for value in ds.ImagePositionPatient],
                "RescaleSlope": float(getattr(ds, "RescaleSlope", 1)),
                "RescaleIntercept": float(getattr(ds, "RescaleIntercept", 0)),
            }
            for (ds, parent, index), values in zip(frames, frame_parameters, strict=True)
        ],
    }
    if uses_real_world:
        units = reference.RealWorldValueMappingSequence[0].get("MeasurementUnitsCodeSequence", [])
        if units and units[0].get("CodeValue"):
            metadata["DICOMIntensityUnit"] = str(units[0].CodeValue)
    data.setflags(write=False)
    return Acquisition(data, affine_ras, parameters, metadata, tuple(records), "DICOM")
