"""Spatial images with observation-level acquisition parameters, independent of a model."""

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from easyqmr.io.series import EchoSeries

PARAMETERS = {
    "EchoTime": ("Echo time", "ms"),
    "InversionTime": ("Inversion time", "ms"),
    "RepetitionTime": ("Repetition time", "ms"),
    "FlipAngle": ("Flip angle", "deg"),
    "SpinLockTime": ("Spin-lock time", "ms"),
    "BValue": ("b-value", "s/mm²"),
    "Time": ("Time point", "s"),
    "TriggerTime": ("Trigger time", "ms"),
    "TemporalPosition": ("Temporal position", ""),
}


def readonly(array, dtype=None):
    array = np.array(array, dtype=dtype, copy=True)
    array.setflags(write=False)
    return array


def validate_affine(affine):
    affine = np.asarray(affine, dtype=float)
    if (
        affine.shape != (4, 4)
        or not np.all(np.isfinite(affine))
        or not np.allclose(affine[3], [0, 0, 0, 1], rtol=0, atol=1e-8)
        or abs(np.linalg.det(affine[:3, :3])) < 1e-12
    ):
        raise ValueError("A finite, invertible RAS affine in millimeters is required.")
    return affine


def same_geometry(shape, affine, other_shape, other_affine):
    return tuple(shape) == tuple(other_shape) and np.allclose(
        affine, other_affine, rtol=0, atol=1e-4
    )


@dataclass(frozen=True)
class Acquisition:
    data: np.ndarray
    affine: np.ndarray
    parameters: dict[str, np.ndarray] = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    sources: tuple[Path, ...] = ()
    source_format: str = "Array"

    def __post_init__(self):
        if self.data.ndim < 3 or any(size == 0 for size in self.data.shape):
            raise ValueError("Images require three spatial axes and nonempty observation axes.")
        if not np.issubdtype(self.data.dtype, np.number) or np.iscomplexobj(self.data):
            raise ValueError("Image intensities must be real numbers.")
        validate_affine(self.affine)
        for name, values in self.parameters.items():
            values = np.asarray(values)
            if values.shape != (self.observation_count,) or not np.all(np.isfinite(values)):
                raise ValueError(f"{name} requires one finite value per observation.")
        object.__setattr__(
            self, "data", readonly(self.data) if self.data.flags.writeable else self.data
        )
        object.__setattr__(self, "affine", readonly(self.affine))
        object.__setattr__(
            self,
            "parameters",
            MappingProxyType(
                {name: readonly(values, float) for name, values in self.parameters.items()}
            ),
        )
        object.__setattr__(self, "metadata", deepcopy(self.metadata))

    @classmethod
    def from_echo_series(cls, series: "EchoSeries"):
        return cls(
            series.data,
            series.affine,
            {"EchoTime": series.echo_times_ms},
            sources=series.sources,
            source_format=series.source_format,
        )

    @property
    def shape(self):
        return self.data.shape[:3]

    @property
    def observation_count(self):
        return int(np.prod(self.data.shape[3:])) if self.data.ndim > 3 else 1

    @property
    def observations(self):
        return self.data.reshape(*self.shape, self.observation_count)

    @property
    def voxel_volume_mm3(self):
        return float(abs(np.linalg.det(self.affine[:3, :3])))

    def echo_series(self):
        from easyqmr.io.series import EchoSeries

        if self.metadata.get("ComplexImageComponent", "MAGNITUDE") != "MAGNITUDE":
            raise ValueError("T2/T2* fitting requires magnitude images.")
        times = self.parameters.get("EchoTime")
        if times is None:
            raise ValueError("T2 fitting requires explicit echo times in milliseconds.")
        rows = self.metadata.get("ObservationParameters", [])
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Invalid observation parameter rows.")
        if rows and len(rows) != self.observation_count:
            raise ValueError("Observation parameter metadata does not match the image count.")
        for key in (
            "InversionTime",
            "TriggerTime",
            "RepetitionTime",
            "FlipAngle",
            "SpinLockTime",
            "BValue",
        ):
            values = self.parameters.get(key)
            if values is None:
                # Combined acquisitions keep incomplete columns only in the observation rows.
                values = [row[key] for row in rows if row.get(key) is not None]
                if any(not isinstance(v, (int, float)) or not np.isfinite(v) for v in values):
                    raise ValueError(f"{key} must contain finite numeric values.")
            if len(values) and not np.allclose(values, values[0]):
                raise ValueError(f"T2/T2* fitting requires constant {PARAMETERS[key][0].lower()}.")
        return EchoSeries(self.observations, self.affine, times, self.sources, self.source_format)

    def observation_label(self, index):
        labels = []
        for key, values in self.parameters.items():
            name, unit = PARAMETERS.get(key, (key, ""))
            labels.append(f"{name}: {values[index]:g} {unit}".strip())
        return " · ".join(labels) or f"Observation {index + 1}"
