"""Local Brainchop inference, with cancellable native execution and geometry checks."""

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import nibabel as nib
import numpy as np

from easyqmr.application.preparation import check_cancelled
from easyqmr.application.project import ObjectKind, ProjectObject
from easyqmr.core.acquisition import readonly, same_geometry


@dataclass(frozen=True)
class BrainPreview:
    source: ProjectObject
    labels: np.ndarray
    model: str
    observation: int
    provenance: dict


def _run_native(command, log, cancelled):
    process = subprocess.Popen(
        command,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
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
        raise ValueError("Install the optional EasyqMR brain extra to enable Brainchop.") from None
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
        preview = BrainPreview(node, readonly(labels, np.uint16), model, observation, provenance)
    if progress:
        progress(1, 1)
    return preview


def publish_brain(project, preview, name):
    if not name.strip():
        raise ValueError("Enter a segmentation name.")
    node = project.objects.get(preview.source.id)
    if node is None or node.revision != preview.source.revision:
        raise ValueError("The input changed. Run a new Brainchop preview before saving.")
    method = json.dumps(preview.provenance, sort_keys=True)
    labels = [int(value) for value in np.unique(preview.labels) if value]
    return [
        project.add_segmentation(
            node.id,
            preview.labels == value,
            name.strip() if preview.model == "mindgrab" else f"{name.strip()} · label {value}",
            method=method,
            observation_index=preview.observation,
        )
        for value in labels
    ]
