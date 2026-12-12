"""Local TotalSegmentator inference for MRI acquisitions."""

import json
import os
import sys
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import nibabel as nib
import numpy as np

from easyqmr.application.brain import ModelSegmentationPreview, _run_native, preview_source
from easyqmr.application.preparation import check_cancelled
from easyqmr.application.project import ObjectKind
from easyqmr.core.acquisition import readonly, same_geometry

TASK = "total_mr"


def _compute_device(backend):
    if backend == "cpu":
        return "cpu"
    import torch

    if torch.cuda.is_available():
        return "gpu"
    if backend == "cuda":
        raise ValueError(
            "CUDA is unavailable. Use Automatic or launch EasyqMR with "
            "uv run --no-group cpu --group cuda easyqmr."
        )
    return "cpu"


def prepare_total_segmentation(project, dataset_id, *, observation, backend, progress, cancelled):
    try:
        engine_version = version("TotalSegmentator")
        from totalsegmentator.map_to_binary import class_map
    except (ImportError, PackageNotFoundError):
        raise ValueError(
            "TotalSegmentator is missing. Run uv run easyqmr or install easyqmr[totalsegmentator]."
        ) from None

    node = project.get(dataset_id, ObjectKind.DATASET)
    acquisition = node.payload
    if str(acquisition.metadata.get("Modality", "")).upper() == "CT":
        raise ValueError("The TotalSegmentator tool in EasyqMR requires an MRI acquisition.")
    if not 0 <= observation < acquisition.observation_count:
        raise ValueError("Select an observation within the acquisition.")
    volume = acquisition.observations[..., observation].astype(np.float32)
    if not np.isfinite(volume).all() or volume.min() == volume.max():
        raise ValueError("TotalSegmentator requires a finite image with varying intensities.")
    check_cancelled(cancelled)
    device = _compute_device(backend)

    cache = Path.home() / ".easyqmr" / "totalsegmentator" / engine_version
    cache.mkdir(parents=True, exist_ok=True)
    weights = cache / f"{TASK}-fast"
    with tempfile.TemporaryDirectory(prefix="run-", dir=cache) as temporary:
        directory = Path(temporary)
        source, output = directory / "input.nii", directory / "labels.nii.gz"
        staged_weights = directory / "weights"
        env = {
            **os.environ,
            "TOTALSEG_HOME_DIR": str(directory),
            "TOTALSEG_WEIGHTS_PATH": str(weights if weights.is_dir() else staged_weights),
            "TEMP": temporary,
            "TMP": temporary,
            "TMPDIR": temporary,
        }
        # TotalSegmentator enables anonymous usage statistics by default.
        (directory / "config.json").write_text(
            '{"send_usage_stats": false, "prediction_counter": 0}', encoding="utf-8"
        )
        image = nib.Nifti1Image(volume, acquisition.affine)
        image.header.set_xyzt_units("mm")
        nib.save(image, source)
        command = [
            sys.executable,
            "-m",
            "totalsegmentator.bin.TotalSegmentator",
            "-i",
            str(source),
            "-o",
            str(output),
            "--task",
            TASK,
            "--ml",
            "--fast",
            "--device",
            device,
            "--nr_thr_saving",
            "1",
        ]
        with tempfile.TemporaryFile(dir=directory) as log:
            code = _run_native(command, log, cancelled, env=env, workers=True)
            check_cancelled(cancelled)
            if code or not output.is_file():
                log.seek(0)
                detail = log.read().decode("utf-8", errors="replace")[-4000:]
                raise ValueError(
                    f"TotalSegmentator did not produce labels (exit {code}).\n{detail}"
                )

        result = nib.load(output)
        if not same_geometry(acquisition.shape, acquisition.affine, result.shape, result.affine):
            raise ValueError("TotalSegmentator output does not match the original image grid.")
        labels = np.asanyarray(result.dataobj)
        names = class_map[TASK]
        values = set(np.unique(labels)) - {0}
        if not values or not values.issubset(names):
            raise ValueError("TotalSegmentator returned an empty or invalid segmentation.")
        preview = ModelSegmentationPreview(
            node,
            readonly(labels, np.uint8),
            TASK,
            observation,
            {
                "engine": "TotalSegmentator",
                "version": engine_version,
                "model": TASK,
                "resolution_mm": 3,
                "device": "cuda" if device == "gpu" else "cpu",
                "observation": observation,
            },
            {int(value): names[value].replace("_", " ").capitalize() for value in sorted(values)},
        )
        check_cancelled(cancelled)
        if staged_weights.is_dir():
            # Publish a new cache only after a complete run so cancellation cannot poison retries.
            try:
                staged_weights.rename(weights)
            except OSError:
                if not weights.is_dir():
                    raise
    progress(1, 1)
    return preview


def publish_total_segment(project, preview, label):
    if label not in preview.regions:
        raise ValueError("Select a structure to save.")
    node = preview_source(project, preview)
    return project.add_segmentation(
        node.id,
        preview.labels == label,
        preview.regions[label],
        method=json.dumps({**preview.provenance, "label_value": label}, sort_keys=True),
        observation_index=preview.observation,
    )
