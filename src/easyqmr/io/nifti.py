"""Explicit multi-echo NIfTI import; no inference from image appearance."""

import json
from pathlib import Path

import nibabel as nib
import numpy as np

from .series import EchoSeries


def sidecar_path(path: Path) -> Path:
    name = path.name[:-7] if path.name.endswith(".nii.gz") else path.stem
    return path.with_name(name + ".json")


def load_nifti(path: str | Path, echo_times_ms=None) -> EchoSeries:
    """Read 4D NIfTI; JSON EchoTime array uses seconds, explicit input uses ms."""
    path = Path(path)
    image = nib.load(str(path))
    if image.header.get_xyzt_units()[0] != "mm":
        raise ValueError("NIfTI spatial units must be explicitly set to millimeters (mm).")
    if int(image.header["qform_code"]) == 0 and int(image.header["sform_code"]) == 0:
        raise ValueError("NIfTI must define a qform or sform; unknown geometry is not accepted.")
    sources = [path]
    if echo_times_ms is None:
        sidecar = sidecar_path(path)
        if not sidecar.is_file():
            raise ValueError(
                "Provide echo times in ms or a JSON sidecar with an EchoTime array in s."
            )
        metadata = json.loads(sidecar.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict) or not isinstance(metadata.get("EchoTime"), list):
            raise ValueError("JSON EchoTime must be an array in seconds, in volume order.")
        echo_times_ms = np.asarray(metadata["EchoTime"], dtype=np.float64) * 1000
        sources.append(sidecar)
    # get_fdata applies the NIfTI scale slope/intercept without per-echo normalization.
    return EchoSeries(
        image.get_fdata(dtype=np.float64),
        image.affine.copy(),
        np.asarray(echo_times_ms, dtype=np.float64),
        tuple(sources),
        "NIfTI",
    )
