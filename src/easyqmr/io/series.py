"""Common image contract: (x, y, z, echo), RAS affine, echo times in ms."""

from dataclasses import dataclass
from pathlib import Path

import nibabel as nib
import numpy as np

from easyqmr.core.t2 import validate_echo_times


@dataclass(frozen=True)
class EchoSeries:
    data: np.ndarray
    affine: np.ndarray
    echo_times_ms: np.ndarray
    sources: tuple[Path, ...]
    source_format: str

    def __post_init__(self):
        if self.data.ndim != 4 or any(size == 0 for size in self.data.shape):
            raise ValueError("Expected a nonempty 4D multi-echo volume (x, y, z, echo).")
        validate_echo_times(self.echo_times_ms, self.data.shape[-1])
        if (
            self.affine.shape != (4, 4)
            or not np.all(np.isfinite(self.affine))
            or abs(np.linalg.det(self.affine[:3, :3])) < 1e-12
            or not np.allclose(self.affine[3], [0, 0, 0, 1])
        ):
            raise ValueError("Image geometry must have a finite, invertible spatial affine.")

    @property
    def shape(self):
        return self.data.shape[:3]


def load_mask(path: str | Path, series: EchoSeries) -> np.ndarray:
    image = nib.load(str(path))
    if image.shape != series.shape or not np.allclose(image.affine, series.affine, atol=1e-4):
        raise ValueError("Mask shape and affine must match the source; resampling is not implicit.")
    values = image.get_fdata()
    if not np.all(np.isfinite(values)) or not np.all((values == 0) | (values == 1)):
        raise ValueError("Mask must contain only finite binary values (0 and 1).")
    return values.astype(bool)
