"""NIfTI acquisition import without assuming all images are T2 data."""

import json
from pathlib import Path

import numpy as np

from easyqmr.core.acquisition import PARAMETERS, Acquisition
from easyqmr.io.nifti import sidecar_path
from easyqmr.io.series import load_spatial_nifti


def load_acquisition(path, parameters=None):
    path = Path(path)
    image = load_spatial_nifti(path)
    metadata, sources = {}, [path]
    sidecar = sidecar_path(path)
    if sidecar.is_file():
        metadata = json.loads(sidecar.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict):
            raise ValueError("The acquisition sidecar must contain a JSON object.")
        sources.append(sidecar)
    count = int(np.prod(image.shape[3:])) if len(image.shape) > 3 else 1
    protocol = {}
    for key, (_, unit) in PARAMETERS.items():
        value = metadata.get(key)
        if value is None:
            continue
        values = np.asarray(value, dtype=float)
        if values.ndim == 0:
            values = np.repeat(values, count)
        if unit == "ms":
            values = values * 1000  # Sidecar times are seconds; internal protocol times are ms.
        protocol[key] = values
    protocol.update(parameters or {})
    return Acquisition(image.get_fdata(), image.affine, protocol, metadata, tuple(sources), "NIfTI")
