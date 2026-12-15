"""Review acquisition parameters and combine observations without resampling."""

import re
from dataclasses import replace
from itertools import product
from os.path import commonprefix
from uuid import uuid4

import numpy as np

from easyqmr.application.project import ObjectKind
from easyqmr.core.acquisition import PARAMETERS, Acquisition, same_geometry


def suggest_group_name(labels):
    names = [
        label[:-7] if label.lower().endswith(".nii.gz") else label.removesuffix(".nii")
        for label in labels
    ]
    if len(names) == 1:
        return names[0] or "Image group"
    prefix = commonprefix(names)
    prefix = re.sub(r"[_. -]\d*$", "", prefix).rstrip("_. -")
    return prefix or "Image group"


def organize_datasets(project, dataset_ids, name):
    """Change presentation grouping without invalidating scientific revisions."""
    if not dataset_ids or not name.strip():
        raise ValueError("Select images and enter a group name.")
    nodes = [project.get(key, ObjectKind.DATASET) for key in dict.fromkeys(dataset_ids)]
    if any(
        node.payload.observation_count != 1 or "SourceDatasets" in node.payload.metadata
        for node in nodes
    ):
        raise ValueError(
            "Select individual images to organize. Image sets already have their own group."
        )
    group = {"id": uuid4().hex, "name": name.strip()}
    updated = [
        replace(
            node,
            payload=replace(node.payload, metadata={**node.payload.metadata, "ImportGroup": group}),
        )
        for node in nodes
    ]
    for node in updated:
        project.objects[node.id] = node
        project.versions[node.id, node.revision] = node
    return group["id"]


def parameter_rows(acquisition):
    stored = acquisition.metadata.get(
        "ObservationParameters", [{} for _ in range(acquisition.observation_count)]
    )
    if not isinstance(stored, list) or len(stored) != acquisition.observation_count:
        raise ValueError("Observation parameter metadata does not match the image count.")
    rows = [dict(row) for row in stored]
    for key, values in acquisition.parameters.items():
        for row, value in zip(rows, values, strict=True):
            row[key] = float(value)
    return rows


def edit_parameters(acquisition, rows):
    if len(rows) != acquisition.observation_count:
        raise ValueError("Each image needs its own acquisition parameter row.")
    clean = []
    for index, row in enumerate(rows):
        values = {}
        for key, value in row.items():
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            try:
                value = float(value)
            except (ValueError, TypeError):
                raise ValueError(f"Image {index + 1}: {key} must be a number or blank.") from None
            if not np.isfinite(value):
                raise ValueError(f"Image {index + 1}: {key} must be finite.")
            if key in PARAMETERS and key != "FlipAngle" and value < 0:
                raise ValueError(f"Image {index + 1}: {key} cannot be negative.")
            if key == "TemporalPosition" and not value.is_integer():
                raise ValueError(f"Image {index + 1}: temporal position must be an integer.")
            if key == "FlipAngle" and not 0 <= value <= 360:
                raise ValueError(
                    f"Image {index + 1}: flip angle must be between 0 and 360 degrees."
                )
            values[key] = value
        clean.append(values)
    keys = set().union(*(row.keys() for row in clean))
    complete = {
        key: np.array([row[key] for row in clean])
        for key in sorted(keys)
        if all(key in row for row in clean)
    }
    return replace(
        acquisition,
        parameters=complete,
        metadata={**acquisition.metadata, "ObservationParameters": clean},
    )


def geometry_summary(acquisition):
    shape = " × ".join(str(size) for size in acquisition.shape)
    spacing = " × ".join(
        f"{value:.6g}" for value in np.linalg.norm(acquisition.affine[:3, :3], axis=0)
    )
    origin = ", ".join(f"{value:.6g}" for value in acquisition.affine[:3, 3])
    return f"{shape} voxels; spacing {spacing} mm; RAS origin ({origin}) mm"


def validate_combination(acquisitions, labels=None):
    if not acquisitions:
        raise ValueError("Select images to combine.")
    if labels is None:
        labels = [
            item.sources[0].name if item.sources else f"Dataset {i + 1}"
            for i, item in enumerate(acquisitions)
        ]
    if len(labels) != len(acquisitions):
        raise ValueError("Every dataset needs a label.")
    first = acquisitions[0]
    components = {item.metadata.get("ComplexImageComponent", "MAGNITUDE") for item in acquisitions}
    if len(components) > 1:
        raise ValueError(
            "Image components such as magnitude and phase must be imported separately."
        )
    for key in ("StudyInstanceUID", "FrameOfReferenceUID", "DICOMIntensityUnit"):
        values = {item.metadata[key] for item in acquisitions if item.metadata.get(key)}
        if len(values) > 1:
            raise ValueError(f"DICOM images with different {key} values cannot be combined.")
    for index, acquisition in enumerate(acquisitions[1:], start=1):
        if not same_geometry(first.shape, first.affine, acquisition.shape, acquisition.affine):
            displacement = ""
            if first.shape == acquisition.shape:
                corners = np.array(list(product(*[(0, size - 1) for size in first.shape])))
                delta = first.affine - acquisition.affine
                distances = np.linalg.norm(corners @ delta[:3, :3].T + delta[:3, 3], axis=1)
                displacement = f"\nGrid corner displacement: up to {distances.max():.6g} mm."
            raise ValueError(
                "Images use different spatial geometry and cannot share a voxel-wise ROI.\n"
                f"Reference '{labels[0]}': {geometry_summary(first)}.\n"
                f"Image '{labels[index]}': {geometry_summary(acquisition)}."
                f"{displacement}\n"
                "Import them separately to keep them in one organizational group. "
                "To create one image set, use images on the same spatial grid; "
                "otherwise review registration and resampling first. "
                "No alignment or resampling is performed automatically."
            )


def combine_acquisitions(acquisitions, labels=None, order=None):
    validate_combination(acquisitions, labels)
    labels = labels or [f"Dataset {i + 1}" for i in range(len(acquisitions))]
    natural = [(i, j) for i, item in enumerate(acquisitions) for j in range(item.observation_count)]
    order = list(natural if order is None else order)
    if len(order) != len(natural) or set(order) != set(natural):
        raise ValueError("The combination must include each observation exactly once.")
    rows = [parameter_rows(item) for item in acquisitions]
    data = np.stack([acquisitions[i].observations[..., j] for i, j in order], axis=-1)
    data.setflags(write=False)
    metadata = {
        "ObservationSources": [
            {
                "label": labels[i],
                "observation": j,
                "format": acquisitions[i].source_format,
                "sources": [str(path) for path in acquisitions[i].sources],
            }
            for i, j in order
        ],
    }
    for key in (
        "StudyInstanceUID",
        "FrameOfReferenceUID",
        "ComplexImageComponent",
        "DICOMIntensityUnit",
    ):
        values = {item.metadata[key] for item in acquisitions if item.metadata.get(key)}
        if len(values) == 1:
            metadata[key] = values.pop()
    result = Acquisition(
        data,
        acquisitions[0].affine,
        metadata=metadata,
        sources=tuple(dict.fromkeys(path for item in acquisitions for path in item.sources)),
        source_format="Combined acquisition",
    )
    return edit_parameters(result, [rows[i][j] for i, j in order])


def import_acquisitions(
    project, acquisitions, labels, *, combine=False, name="Combined acquisition", order=None
):
    if (
        len(acquisitions) != len(labels)
        or not acquisitions
        or any(not label.strip() for label in labels)
    ):
        raise ValueError("Every imported dataset needs a name.")
    if combine and not name.strip():
        raise ValueError("The combined dataset needs a name.")
    combined = combine_acquisitions(acquisitions, labels, order) if combine else None
    group = {
        "id": uuid4().hex,
        "name": name.strip()
        if name.strip() and name != "Combined acquisition"
        else suggest_group_name(labels),
    }
    originals = [
        project.add_dataset(replace(item, metadata={**item.metadata, "ImportGroup": group}), label)
        for item, label in zip(acquisitions, labels, strict=True)
    ]
    if combined is None:
        return originals
    combined = replace(
        combined,
        metadata={
            **combined.metadata,
            "ImportGroup": group,
            "SourceDatasets": [{"id": node.id, "revision": node.revision} for node in originals],
        },
    )
    return originals + [
        project.add_dataset(
            combined,
            name,
            parent_ids=[node.id for node in originals],
            operation="combine observations",
        )
    ]


def combine_datasets(project, dataset_ids, name, *, acquisitions=None, order=None):
    if len(dataset_ids) < 2 or len(set(dataset_ids)) != len(dataset_ids):
        raise ValueError("Select at least two different datasets to combine.")
    if not name.strip():
        raise ValueError("The combined dataset needs a name.")
    nodes = [project.get(key, ObjectKind.DATASET) for key in dataset_ids]
    combined = combine_acquisitions(
        acquisitions or [node.payload for node in nodes], [node.name for node in nodes], order
    )
    combined = replace(
        combined,
        metadata={
            **combined.metadata,
            "SourceDatasets": [{"id": node.id, "revision": node.revision} for node in nodes],
        },
    )
    return project.add_dataset(
        combined,
        name,
        parent_ids=dataset_ids,
        operation="combine observations with reviewed parameters",
    )
