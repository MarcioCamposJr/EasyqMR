"""Portable project container: JSON metadata and NumPy arrays, never Python pickle."""

import io
import json
import os
import re
import tempfile
import zipfile
from dataclasses import asdict
from pathlib import Path

import numpy as np

from easyqmr.application.analysis import Analysis, array_digest
from easyqmr.application.project import (
    Dependency,
    ObjectKind,
    ParametricMap,
    Project,
    ProjectObject,
    RegionalResult,
    Segmentation,
)
from easyqmr.core.acquisition import Acquisition, readonly, validate_affine
from easyqmr.core.t2 import FitOptions, T2Result


def save_project(project: Project, path: str | Path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".easyqmr-", suffix=".tmp", dir=path.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            written, cached = set(), {}

            def array_ref(array):
                key = cached.get(id(array))
                if key is None:
                    key = array_digest(array)
                    cached[id(array)] = key
                if key not in written:
                    stream = io.BytesIO()
                    np.save(stream, array, allow_pickle=False)
                    archive.writestr(f"arrays/{key}.npy", stream.getvalue())
                    written.add(key)
                return key

            def encode(node):
                payload = node.payload
                if node.kind == ObjectKind.DATASET:
                    content = {
                        "data": array_ref(payload.data),
                        "affine": array_ref(payload.affine),
                        "parameters": {
                            key: array_ref(value) for key, value in payload.parameters.items()
                        },
                        "metadata": payload.metadata,
                        "sources": [str(p) for p in payload.sources],
                        "source_format": payload.source_format,
                    }
                elif node.kind == ObjectKind.SEGMENTATION:
                    content = {
                        "mask": array_ref(payload.mask),
                        "affine": array_ref(payload.affine),
                        "color": payload.color,
                        "opacity": payload.opacity,
                        "visible": payload.visible,
                        "method": payload.method,
                        "plane_axis": payload.plane_axis,
                        "slice_index": payload.slice_index,
                        "observation_index": payload.observation_index,
                        "focus_ijk": payload.focus_ijk,
                    }
                elif node.kind == ObjectKind.FIT:
                    result = payload.result
                    content = {
                        "arrays": {
                            key: array_ref(getattr(result, key))
                            for key in (
                                "t2_ms",
                                "s0",
                                "r_squared",
                                "rmse",
                                "status",
                                "echo_times_ms",
                            )
                        },
                        "options": asdict(result.options),
                        "affine": array_ref(payload.affine),
                        "report": payload.report,
                    }
                elif node.kind == ObjectKind.MAP:
                    content = {
                        "values": array_ref(payload.values),
                        "affine": array_ref(payload.affine),
                        "valid": array_ref(payload.valid),
                        "parameter": payload.parameter,
                        "unit": payload.unit,
                        "dataset_id": payload.dataset_id,
                    }
                else:
                    content = {
                        "rows": payload.rows,
                        "samples": [array_ref(x) for x in payload.samples],
                        "configuration": payload.configuration,
                    }
                return {
                    "id": node.id,
                    "name": node.name,
                    "kind": node.kind.value,
                    "revision": node.revision,
                    "parents": [asdict(p) for p in node.parents],
                    "operation": node.operation,
                    "created_at": node.created_at,
                    "payload": content,
                }

            manifest = {
                "schema_version": 1,
                "name": project.name,
                "current": {key: node.revision for key, node in project.objects.items()},
                "objects": [encode(node) for node in project.versions.values()],
            }
            archive.writestr(
                "project.json", json.dumps(manifest, allow_nan=False, ensure_ascii=False)
            )
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return path


def load_project(path: str | Path) -> Project:
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("project.json")
            if info.file_size > 16 * 1024 * 1024:
                raise ValueError("Project metadata is too large.")
            manifest = json.loads(archive.read(info))
            if manifest.get("schema_version") != 1:
                raise ValueError("Unsupported project schema version.")
            records = manifest["objects"]
            if not isinstance(records, list) or len(records) > 50000:
                raise ValueError("Invalid project object list.")
            cache = {}

            def read_array(key):
                if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
                    raise ValueError("Invalid project array reference.")
                if key not in cache:
                    values = np.load(
                        io.BytesIO(archive.read(f"arrays/{key}.npy")), allow_pickle=False
                    )
                    if values.dtype.kind not in "buif" or array_digest(values) != key:
                        raise ValueError("Project array integrity check failed.")
                    cache[key] = readonly(values)
                return cache[key]

            project = Project(manifest["name"])
            for record in records:
                kind = ObjectKind(record["kind"])
                data = record["payload"]
                if kind == ObjectKind.DATASET:
                    payload = Acquisition(
                        read_array(data["data"]),
                        read_array(data["affine"]),
                        {key: read_array(value) for key, value in data["parameters"].items()},
                        data["metadata"],
                        tuple(Path(p) for p in data["sources"]),
                        data["source_format"],
                    )
                elif kind == ObjectKind.SEGMENTATION:
                    mask, affine = read_array(data["mask"]), read_array(data["affine"])
                    validate_affine(affine)
                    if mask.ndim != 3 or mask.dtype != np.bool_ or not 0 <= data["opacity"] <= 1:
                        raise ValueError("Invalid project segmentation.")
                    payload = Segmentation(
                        mask,
                        affine,
                        data["color"],
                        data["opacity"],
                        data["visible"],
                        data["method"],
                        data.get("plane_axis"),
                        data.get("slice_index"),
                        data.get("observation_index"),
                        tuple(data["focus_ijk"]) if data.get("focus_ijk") is not None else None,
                    )
                elif kind == ObjectKind.FIT:
                    arrays = {key: read_array(value) for key, value in data["arrays"].items()}
                    result = T2Result(**arrays, options=FitOptions(**data["options"]))
                    payload = Analysis(result, read_array(data["affine"]), data["report"])
                    validate_affine(payload.affine)
                    if (
                        result.t2_ms.ndim != 3
                        or any(
                            getattr(result, key).shape != result.t2_ms.shape
                            for key in ("s0", "r_squared", "rmse", "status")
                        )
                        or not np.all(np.isin(result.status, np.arange(6)))
                    ):
                        raise ValueError("Invalid fitting output shapes or status codes.")
                elif kind == ObjectKind.MAP:
                    values, affine, valid = (
                        read_array(data[key]) for key in ("values", "affine", "valid")
                    )
                    validate_affine(affine)
                    if values.ndim != 3 or valid.dtype != np.bool_ or valid.shape != values.shape:
                        raise ValueError("Invalid project map geometry or validity mask.")
                    payload = ParametricMap(
                        values, affine, valid, data["parameter"], data["unit"], data["dataset_id"]
                    )
                else:
                    payload = RegionalResult(
                        tuple(data["rows"]),
                        tuple(read_array(key) for key in data["samples"]),
                        data["configuration"],
                    )
                    if len(payload.rows) != len(payload.samples) or any(
                        sample.ndim != 1 or not np.all(np.isfinite(sample))
                        for sample in payload.samples
                    ):
                        raise ValueError("Invalid regional analysis samples.")
                node = ProjectObject(
                    record["id"],
                    record["name"],
                    kind,
                    payload,
                    tuple(Dependency(**parent) for parent in record["parents"]),
                    record["revision"],
                    record["operation"],
                    record["created_at"],
                )
                if (
                    not re.fullmatch(r"[0-9a-f]{32}", node.id)
                    or not node.name.strip()
                    or not isinstance(node.revision, int)
                    or node.revision < 1
                    or (node.id, node.revision) in project.versions
                ):
                    raise ValueError("Invalid or duplicate project object identity.")
                project.versions[node.id, node.revision] = node
            for key, revision in manifest["current"].items():
                project.objects[key] = project.versions[key, revision]
            for node in project.versions.values():
                if any(
                    (parent.id, parent.revision) not in project.versions for parent in node.parents
                ):
                    raise ValueError("Project contains a missing dependency version.")
            for key in project.objects:
                node = project.get(key)
                if any(parent.id not in project.objects for parent in node.parents):
                    raise ValueError("Project contains an orphaned current object.")
                if node.kind == ObjectKind.MAP and node.payload.dataset_id not in project.objects:
                    raise ValueError("A map references a missing dataset.")
                project.is_stale(key)
            return project
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        zipfile.BadZipFile,
        RecursionError,
    ) as error:
        raise ValueError(f"Cannot open project: {error}") from error
