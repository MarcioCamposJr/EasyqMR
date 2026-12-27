"""Versioned project objects and dependency tracking, independent of the desktop."""

from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

import numpy as np

from easyqmr.application.analysis import Analysis, array_digest
from easyqmr.core.acquisition import Acquisition, readonly, same_geometry
from easyqmr.core.t2 import FitStatus


class ObjectKind(StrEnum):
    DATASET = "dataset"
    SEGMENTATION = "segmentation"
    FIT = "fit"
    MAP = "map"
    RESULT = "result"


@dataclass(frozen=True)
class Dependency:
    id: str
    revision: int


@dataclass(frozen=True)
class Segmentation:
    mask: np.ndarray
    affine: np.ndarray
    color: str = "#5ec7b8"
    opacity: float = 0.6
    visible: bool = True
    method: str = "imported"
    plane_axis: int | None = None
    slice_index: int | None = None
    observation_index: int | None = None
    focus_ijk: tuple[int, int, int] | None = None

    def __post_init__(self):
        for value in (self.plane_axis, self.slice_index, self.observation_index):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, np.integer))
            ):
                raise ValueError("Segmentation locations require integer indices.")
        if self.plane_axis is not None and self.plane_axis not in (0, 1, 2):
            raise ValueError("Invalid segmentation plane axis.")
        if self.slice_index is not None and (
            self.plane_axis is None or not 0 <= self.slice_index < self.mask.shape[self.plane_axis]
        ):
            raise ValueError("Invalid segmentation slice index.")
        if self.observation_index is not None and self.observation_index < 0:
            raise ValueError("Invalid segmentation observation index.")
        if self.focus_ijk is not None and (
            len(self.focus_ijk) != 3
            or any(
                not isinstance(value, (int, np.integer)) or not 0 <= value < size
                for value, size in zip(self.focus_ijk, self.mask.shape, strict=True)
            )
        ):
            raise ValueError("Invalid segmentation focus voxel.")

    @property
    def location_label(self):
        if self.plane_axis is None:
            return "Volume mask"
        plane = "IJK"[self.plane_axis]
        if self.slice_index is None:
            return f"Plane {plane} · all slices"
        return f"Plane {plane} · slice {self.slice_index + 1} / {self.mask.shape[self.plane_axis]}"


@dataclass(frozen=True)
class ParametricMap:
    values: np.ndarray
    affine: np.ndarray
    valid: np.ndarray
    parameter: str
    unit: str
    dataset_id: str | None


@dataclass(frozen=True)
class RegionalResult:
    rows: tuple[dict, ...]
    samples: tuple[np.ndarray, ...]
    configuration: dict


@dataclass(frozen=True)
class ProjectObject:
    id: str
    name: str
    kind: ObjectKind
    payload: Acquisition | Segmentation | Analysis | ParametricMap | RegionalResult
    parents: tuple[Dependency, ...] = ()
    revision: int = 1
    operation: str = "import"
    created_at: str = ""


class Project:
    def __init__(self, name="Untitled project"):
        self.name = name
        self.objects: dict[str, ProjectObject] = {}
        self.versions: dict[tuple[str, int], ProjectObject] = {}

    def get(self, object_id, kind=None):
        node = self.objects[object_id]
        if kind is not None and node.kind != kind:
            raise ValueError(f"Expected {kind}, got {node.kind}.")
        return node

    def items(self, kind=None):
        return [node for node in self.objects.values() if kind is None or node.kind == kind]

    def _add(self, name, kind, payload, parent_ids=(), operation="import"):
        if not name.strip():
            raise ValueError("Object name cannot be empty.")
        parents = tuple(Dependency(key, self.get(key).revision) for key in parent_ids)
        node = ProjectObject(
            uuid4().hex,
            name.strip(),
            kind,
            payload,
            parents,
            operation=operation,
            created_at=datetime.now(UTC).isoformat(),
        )
        self.objects[node.id] = node
        self.versions[node.id, node.revision] = node
        return node

    def add_dataset(self, acquisition, name, *, parent_ids=(), operation="import"):
        return self._add(name, ObjectKind.DATASET, acquisition, parent_ids, operation)

    def add_segmentation(
        self,
        dataset_id,
        mask,
        name,
        *,
        method="imported",
        color="#5ec7b8",
        plane_axis=None,
        slice_index=None,
        observation_index=None,
        focus_ijk=None,
    ):
        acquisition = self.get(dataset_id, ObjectKind.DATASET).payload
        mask = np.asarray(mask)
        if mask.shape != acquisition.shape or mask.dtype != np.bool_:
            raise ValueError("A boolean mask matching the reference image is required.")
        if (
            observation_index is not None
            and not 0 <= observation_index < acquisition.observation_count
        ):
            raise ValueError("Segmentation observation is outside the source acquisition.")
        payload = Segmentation(
            readonly(mask, bool),
            acquisition.affine,
            color=color,
            method=method,
            plane_axis=plane_axis,
            slice_index=slice_index,
            observation_index=observation_index,
            focus_ijk=focus_ijk,
        )
        return self._add(name, ObjectKind.SEGMENTATION, payload, (dataset_id,), method)

    def revise(self, object_id, payload, operation):
        old = self.get(object_id)
        if type(payload) is not type(old.payload):
            raise ValueError("A revision must keep the object type.")
        node = replace(
            old,
            payload=payload,
            revision=old.revision + 1,
            operation=operation,
            created_at=datetime.now(UTC).isoformat(),
        )
        self.objects[object_id] = node
        self.versions[object_id, node.revision] = node
        return node

    def update_mask(self, object_id, mask, *, operation="edit mask"):
        old = self.get(object_id, ObjectKind.SEGMENTATION)
        mask = np.asarray(mask)
        if mask.shape != old.payload.mask.shape or mask.dtype != np.bool_:
            raise ValueError("Edited mask must keep its shape and boolean type.")
        return self.revise(object_id, replace(old.payload, mask=readonly(mask)), operation)

    def rename(self, object_id, name):
        if not name.strip():
            raise ValueError("Object name cannot be empty.")
        node = replace(self.get(object_id), name=name.strip())
        self.objects[object_id] = node
        self.versions[object_id, node.revision] = node
        return node

    def duplicate(self, object_id):
        old = self.get(object_id)
        # Capture the exact versions used by the original, including outdated inputs.
        node = replace(
            old,
            id=uuid4().hex,
            name=old.name + " copy",
            revision=1,
            operation="duplicate",
            created_at=datetime.now(UTC).isoformat(),
        )
        self.objects[node.id] = node
        self.versions[node.id, 1] = node
        if old.kind == ObjectKind.FIT:
            for child in self.maps_for_run(old.id):
                copied = replace(
                    child,
                    id=uuid4().hex,
                    revision=1,
                    parents=(Dependency(node.id, 1),),
                    operation="duplicate fitting output",
                    created_at=node.created_at,
                )
                self.objects[copied.id] = copied
                self.versions[copied.id, 1] = copied
        return node

    def is_stale(self, object_id, _visiting=None):
        visiting = set() if _visiting is None else _visiting
        if object_id in visiting:
            raise ValueError("Cyclic project dependencies are not supported.")
        visiting = visiting | {object_id}
        for parent in self.get(object_id).parents:
            if parent.id not in self.objects:
                return True
            if self.get(parent.id).revision != parent.revision or self.is_stale(
                parent.id, visiting
            ):
                return True
        return False

    def remove(self, object_id):
        if any(
            any(parent.id == object_id for parent in node.parents)
            for node in self.objects.values()
            if node.id != object_id
        ):
            raise ValueError("Remove dependent objects first; inputs are not deleted implicitly.")
        self.objects.pop(object_id)
        self.versions = {key: value for key, value in self.versions.items() if key[0] != object_id}

    def add_fit(self, dataset_id, segmentation_id, analysis, name):
        parent_ids = [dataset_id]
        acquisition = self.get(dataset_id, ObjectKind.DATASET).payload
        if self.is_stale(dataset_id):
            raise ValueError("Rebuild the outdated image set before fitting.")
        provenance = analysis.report["input"]
        if provenance["data_sha256"] != array_digest(acquisition.observations):
            raise ValueError("Fit data provenance does not match the selected dataset revision.")
        if not np.array_equal(
            analysis.report["source_echo_times_ms"], acquisition.parameters.get("EchoTime")
        ):
            raise ValueError("Fit echo times do not match the selected acquisition parameters.")
        expected_mask_hash = None
        if segmentation_id:
            segmentation = self.get(segmentation_id, ObjectKind.SEGMENTATION).payload
            if self.is_stale(segmentation_id):
                raise ValueError("Replace the outdated segmentation before fitting.")
            if not same_geometry(
                acquisition.shape, acquisition.affine, segmentation.mask.shape, segmentation.affine
            ):
                raise ValueError("The fitting mask does not share the dataset geometry.")
            parent_ids.append(segmentation_id)
            expected_mask_hash = array_digest(segmentation.mask)
        if provenance["mask_sha256"] != expected_mask_hash:
            raise ValueError("Fit mask provenance does not match the selected mask revision.")
        if not same_geometry(
            analysis.result.t2_ms.shape, analysis.affine, acquisition.shape, acquisition.affine
        ):
            raise ValueError("Fit maps must match the input spatial shape.")
        result = replace(
            analysis.result,
            **{
                name: readonly(getattr(analysis.result, name))
                for name in ("t2_ms", "s0", "r_squared", "rmse", "status", "echo_times_ms")
            },
        )
        analysis = Analysis(result, readonly(analysis.affine), deepcopy(analysis.report))
        primary = analysis.report.get("estimated_parameter", "T2")
        run = self._add(name, ObjectKind.FIT, analysis, parent_ids, f"{primary} fitting")
        result = analysis.result
        valid = readonly(result.status == FitStatus.VALID)
        fields = [
            (primary, "ms", result.t2_ms),
            ("S0", "a.u.", result.s0),
            ("R²", "", result.r_squared),
            ("RMSE", "a.u.", result.rmse),
            ("Status", "code", result.status),
        ]
        for parameter, unit, values in fields:
            payload = ParametricMap(
                readonly(values), analysis.affine, valid, parameter, unit, dataset_id
            )
            self._add(parameter, ObjectKind.MAP, payload, (run.id,), f"{primary} fitting output")
        return run

    def maps_for_run(self, run_id):
        return [
            node
            for node in self.items(ObjectKind.MAP)
            if any(parent.id == run_id for parent in node.parents)
        ]

    def add_result(self, payload, name, parent_ids):
        return self._add(name, ObjectKind.RESULT, payload, parent_ids, "ROI statistics")

    def latest_fit(self, dataset_id):
        return next(
            (
                node
                for node in reversed(self.items(ObjectKind.FIT))
                if any(parent.id == dataset_id for parent in node.parents)
            ),
            None,
        )
