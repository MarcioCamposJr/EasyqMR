"""Local Brainchop inference, with cancellable native execution and geometry checks."""

import json
import os
import signal
import subprocess
import tempfile
from dataclasses import dataclass, replace
from importlib.metadata import version
from pathlib import Path

import nibabel as nib
import numpy as np

from easyqmr.application.preparation import check_cancelled
from easyqmr.application.project import ObjectKind, ProjectObject
from easyqmr.core.acquisition import readonly, same_geometry

# Brainchop 1.1.7: src/models/mindmap/colormap.json, shared by mindmap-fast.
BRAIN_LABELS = (
    ("Unknown", "#000000"),
    ("Cerebral white matter", "#f5f5f5"),
    ("Cerebral cortex", "#cd3e4e"),
    ("Lateral ventricle", "#781286"),
    ("Inferior lateral ventricle", "#c43afa"),
    ("Cerebellum white matter", "#dcf8a4"),
    ("Cerebellum cortex", "#e69422"),
    ("Thalamus", "#00760e"),
    ("Caudate", "#7abadc"),
    ("Putamen", "#ec0db0"),
    ("Pallidum", "#0c30ff"),
    ("3rd ventricle", "#ccb68e"),
    ("4th ventricle", "#2acca4"),
    ("Brain stem", "#779fb0"),
    ("Hippocampus", "#dcd814"),
    ("Amygdala", "#67ffff"),
    ("Accumbens area", "#ffa500"),
    ("Ventral DC", "#a52a2a"),
)


@dataclass(frozen=True)
class ModelSegmentationPreview:
    source: ProjectObject
    labels: np.ndarray
    model: str
    observation: int
    provenance: dict
    regions: dict[int, str]


def _run_native(command, log, cancelled, *, env=None, workers=False):
    process = subprocess.Popen(
        command,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        env=env,
        start_new_session=workers and os.name != "nt",
    )
    try:
        while True:
            check_cancelled(cancelled)
            try:
                return process.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                pass
    finally:
        if process.poll() is None:
            if workers and os.name == "nt":
                subprocess.run(
                    [
                        str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"),
                        "/F",
                        "/T",
                        "/PID",
                        str(process.pid),
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    check=False,
                )
            elif workers:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def prepare_brain(
    project,
    dataset_id,
    *,
    observation=0,
    model="mindgrab",
    backend="cpu",
    confirmed_t1=False,
    progress=None,
    cancelled=None,
):
    if model not in ("mindgrab", "mindmap-fast", "mindmap"):
        raise ValueError("Select a supported Brainchop model.")
    if model != "mindgrab" and not confirmed_t1:
        raise ValueError("Anatomical segmentation requires confirmation of a 3D T1-weighted MRI.")
    if backend not in ("cpu", "auto"):
        raise ValueError("Select CPU or automatic backend selection.")
    try:
        from brainchop_cli.native import find_executable
    except ImportError:
        raise ValueError(
            "Brainchop is missing. Run uv run easyqmr or install easyqmr[brain]."
        ) from None
    node = project.get(dataset_id, ObjectKind.DATASET)
    acquisition = node.payload
    if not 0 <= observation < acquisition.observation_count:
        raise ValueError("Select an observation within the acquisition.")
    volume = acquisition.observations[..., observation]
    if not np.isfinite(volume).all() or np.ptp(volume) <= 0:
        raise ValueError("Brainchop requires a finite image with varying intensities.")
    check_cancelled(cancelled)
    # Use the pinned wheel's native runtime, avoiding an implicit local compiler rebuild.
    executable = find_executable(model, adapt=False)
    check_cancelled(cancelled)
    with tempfile.TemporaryDirectory(prefix="easyqmr-brain-") as temporary:
        directory = Path(temporary)
        source, output, mask = (
            directory / name for name in ("input.nii", "output.nii", "mask.nii")
        )
        image = nib.Nifti1Image(volume.astype(np.float32), acquisition.affine)
        image.header.set_xyzt_units("mm")
        nib.save(image, source)
        command = [executable, "-o", str(output)]
        if model == "mindgrab":
            command += ["--mask", str(mask)]
        if backend == "cpu":
            command += ["-cpu", "4", "--no-turbo"]
        else:
            command += ["-backend", "auto"]
        command.append(str(source))
        if progress:
            progress(0, 1)
        with tempfile.TemporaryFile() as log:
            code = _run_native(command, log, cancelled)
            check_cancelled(cancelled)
            if code:
                log.seek(0)
                detail = log.read().decode("utf-8", errors="replace")[-4000:]
                raise ValueError(f"Brainchop failed (exit {code}).\n{detail}")
        result = nib.load(mask if model == "mindgrab" else output)
        if not same_geometry(acquisition.shape, acquisition.affine, result.shape, result.affine):
            raise ValueError("Brainchop output does not match the original image grid.")
        labels = result.get_fdata()
        if not np.isfinite(labels).all() or not np.equal(labels, np.rint(labels)).all():
            raise ValueError("Brainchop returned invalid categorical labels.")
        if labels.min() < 0 or labels.max() > 65535 or not np.any(labels > 0):
            raise ValueError("Brainchop returned an empty or invalid segmentation.")
        if model == "mindgrab" and not np.isin(labels, [0, 1]).all():
            raise ValueError("MindGrab did not return a binary brain mask.")
        if model != "mindgrab" and labels.max() > 17:
            raise ValueError("The selected Brainchop model must return label values from 0 to 17.")
        descriptor = (
            result.header["descrip"].tobytes().rstrip(b"\0").decode("utf-8", errors="replace")
        )
        provenance = {
            "engine": "Brainchop",
            "version": version("brainchop"),
            "model": model,
            "backend_requested": backend,
            "exact_cpu": backend == "cpu",
            "output_provenance": descriptor,
            "observation": observation,
        }
        regions = (
            {1: "Brain"}
            if model == "mindgrab"
            else {int(value): BRAIN_LABELS[int(value)][0] for value in np.unique(labels) if value}
        )
        preview = ModelSegmentationPreview(
            node, readonly(labels, np.uint16), model, observation, provenance, regions
        )
    if progress:
        progress(1, 1)
    return preview


def preview_source(project, preview):
    node = project.objects.get(preview.source.id)
    if node is None or node.revision != preview.source.revision:
        raise ValueError("The input changed. Run a new estimate before saving.")
    return node


def publish_brain_image(project, preview):
    if preview.model != "mindgrab":
        raise ValueError("Only brain extraction can be applied to an image.")
    node = preview_source(project, preview)
    source = node.payload
    mask = preview.labels != 0
    mask = mask.reshape(source.shape + (1,) * (source.data.ndim - 3))
    data = np.where(mask, source.data, 0)
    data.setflags(write=False)
    operation = "Brain extraction"
    acquisition = replace(
        source,
        data=data,
        metadata={
            **source.metadata,
            "ProcessingHistory": [
                *source.metadata.get("ProcessingHistory", []),
                {
                    **preview.provenance,
                    "operation": operation,
                    "source_id": node.id,
                    "source_revision": node.revision,
                },
            ],
        },
        source_format="Prepared image",
    )
    return project.revise(node.id, acquisition, operation)


def publish_brain(project, preview, name):
    if not name.strip():
        raise ValueError("Enter a segmentation name.")
    node = preview_source(project, preview)
    labels = [int(value) for value in np.unique(preview.labels) if value]
    return [
        project.add_segmentation(
            node.id,
            preview.labels == value,
            name.strip()
            if preview.model == "mindgrab"
            else f"{name.strip()} · {BRAIN_LABELS[value][0]}",
            method=json.dumps({**preview.provenance, "label_value": value}, sort_keys=True),
            color="#5ec7b8" if preview.model == "mindgrab" else BRAIN_LABELS[value][1],
            observation_index=preview.observation,
        )
        for value in labels
    ]
