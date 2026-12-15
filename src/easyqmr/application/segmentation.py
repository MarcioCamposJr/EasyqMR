"""Non-destructive mask operations with versioned undo/redo."""

import numpy as np
from scipy import ndimage

from easyqmr.application.project import ObjectKind

DRAW_TOOLS = ("rectangle", "circle", "freehand")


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


def _freehand_footprint(shape, points, preview):
    outline = np.zeros(shape, dtype=bool)
    if not points:
        return outline
    vertices = np.clip(points, 0, np.array(shape) - 1)
    closed = len(vertices) >= 3 and np.linalg.matrix_rank(vertices - vertices[0]) == 2
    if not closed and not preview:
        return outline
    outline[tuple(vertices.T)] = True
    starts = vertices if closed else vertices[:-1]
    ends = np.roll(vertices, -1, axis=0) if closed else vertices[1:]
    for start, end in zip(starts, ends, strict=True):
        steps = int(np.max(np.abs(end - start))) + 1
        line = np.rint(np.linspace(start, end, steps)).astype(int)
        outline[tuple(line.T)] = True
    # shortcut: fills every enclosed area, use contour rings if holes must be preserved.
    return ndimage.binary_fill_holes(outline) if closed else outline


def roi_footprint(acquisition, axis, tool, points, *, preview=False):
    axes = [value for value in range(3) if value != axis]
    width, height = (acquisition.shape[value] for value in axes)
    if tool == "freehand":
        return _freehand_footprint((width, height), points, preview)
    (x0, y0), (x1, y1) = points
    if tool == "rectangle":
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        mask = np.zeros((width, height), dtype=bool)
        mask[max(0, x0) : max(0, x1 + 1), max(0, y0) : max(0, y1 + 1)] = True
        return mask
    if tool == "circle":
        basis = acquisition.affine[:3, axes]
        metric = basis.T @ basis
        radius = basis @ [x1 - x0, y1 - y0]
        dx, dy = np.ogrid[-x0 : width - x0, -y0 : height - y0]
        distance = metric[0, 0] * dx**2 + 2 * metric[0, 1] * dx * dy + metric[1, 1] * dy**2
        return distance <= np.nextafter(radius @ radius, np.inf)
    raise ValueError(f"Unknown drawing tool: {tool}")


def roi_plane(footprint, shape, axis, index, all_slices, view_axis, view_index):
    """Project the drawn region onto another plane using only 2D arrays."""
    if view_axis == axis:
        return footprint if all_slices or index == view_index else np.zeros_like(footprint)
    line = np.take(footprint, view_index, axis=view_axis - (view_axis > axis))
    depth_axis = axis - (axis > view_axis)
    plane = np.zeros(tuple(size for i, size in enumerate(shape) if i != view_axis), dtype=bool)
    if all_slices:
        plane[:] = np.expand_dims(line, depth_axis)
    else:
        selection = [slice(None)] * 2
        selection[depth_axis] = index
        plane[tuple(selection)] = line
    return plane
