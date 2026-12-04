"""Acquisition-axis slices keep their complete physical transform without resampling."""

import numpy as np

from easyqmr.core.acquisition import validate_affine


def acquisition_plane(volume, affine, axis, index):
    if volume.ndim != 3 or axis not in (0, 1, 2) or not 0 <= index < volume.shape[axis]:
        raise ValueError("Select a valid plane inside a three-dimensional image.")
    validate_affine(affine)
    remaining = [value for value in range(3) if value != axis]
    slices = [slice(None)] * 3
    slices[axis] = index
    plane_affine = np.eye(4)
    plane_affine[:3, 0] = affine[:3, remaining[0]]
    plane_affine[:3, 1] = affine[:3, remaining[1]]
    plane_affine[:3, 2] = affine[:3, axis]
    plane_affine[:3, 3] = affine[:3, 3] + index * affine[:3, axis]
    return volume[tuple(slices)], plane_affine
