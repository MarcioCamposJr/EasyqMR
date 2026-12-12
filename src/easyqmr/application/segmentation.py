"""Non-destructive mask operations with versioned undo/redo."""

import numpy as np
from scipy import ndimage

from easyqmr.application.project import ObjectKind


def _largest_region(mask):
    labels, count = ndimage.label(mask)
    if count < 2:
        return mask
    largest = np.bincount(labels.ravel())[1:].argmax() + 1
    return labels == largest


class MaskEditor:
    def __init__(self, project):
        self.project = project
        self.undo_states = {}
        self.redo_states = {}

    def apply(self, mask_id, mask, operation):
        old = self.project.get(mask_id, ObjectKind.SEGMENTATION).payload
        node = self.project.update_mask(mask_id, mask, operation=operation)
        self.undo_states.setdefault(mask_id, []).append(old)
        self.redo_states[mask_id] = []
        return node

    def undo(self, mask_id):
        if not self.undo_states.get(mask_id):
            return False
        previous = self.undo_states[mask_id].pop()
        self.redo_states.setdefault(mask_id, []).append(self.project.get(mask_id).payload)
        self.project.revise(mask_id, previous, "undo mask edit")
        return True

    def redo(self, mask_id):
        if not self.redo_states.get(mask_id):
            return False
        following = self.redo_states[mask_id].pop()
        self.undo_states.setdefault(mask_id, []).append(self.project.get(mask_id).payload)
        self.project.revise(mask_id, following, "redo mask edit")
        return True

    def morphology(self, mask_id, operation):
        segmentation = self.project.get(mask_id, ObjectKind.SEGMENTATION).payload
        mask = segmentation.mask
        functions = {
            "dilate": ndimage.binary_dilation,
            "erode": ndimage.binary_erosion,
            "fill holes": ndimage.binary_fill_holes,
            "largest region": _largest_region,
        }
        if operation not in functions:
            raise ValueError("Unknown mask operation.")
        if segmentation.slice_index is not None:
            slices = [slice(None)] * 3
            slices[segmentation.plane_axis] = segmentation.slice_index
            updated = mask.copy()
            updated[tuple(slices)] = functions[operation](mask[tuple(slices)])
        else:
            updated = functions[operation](mask)
        return self.apply(mask_id, updated, operation)


def threshold_mask(acquisition, observation, lower, upper):
    if not np.isfinite(lower) or not np.isfinite(upper) or lower > upper:
        raise ValueError("Threshold limits must be finite and ordered.")
    volume = acquisition.observations[..., observation]
    return np.isfinite(volume) & (volume >= lower) & (volume <= upper)


def rectangle_plane(shape, axis, index, bounds, all_slices, view_axis, view_index):
    """Project a voxel-aligned box onto a plane without allocating a 3D draft."""
    remaining = [value for value in range(3) if value != axis]
    x0, y0, x1, y1 = bounds
    ranges = [(0, size) for size in shape]
    for dimension, low, high in [(remaining[0], x0, x1), (remaining[1], y0, y1)]:
        ranges[dimension] = (max(0, min(low, high)), min(shape[dimension], max(low, high) + 1))
    if not all_slices:
        ranges[axis] = (index, index + 1)
    plane_axes = [value for value in range(3) if value != view_axis]
    mask = np.zeros(tuple(shape[value] for value in plane_axes), dtype=bool)
    if ranges[view_axis][0] <= view_index < ranges[view_axis][1]:
        mask[tuple(slice(*ranges[value]) for value in plane_axes)] = True
    return mask
