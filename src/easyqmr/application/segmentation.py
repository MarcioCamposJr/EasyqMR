"""Non-destructive mask operations with versioned undo/redo."""

import numpy as np
from scipy import ndimage

from easyqmr.application.project import ObjectKind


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
        mask = self.project.get(mask_id, ObjectKind.SEGMENTATION).payload.mask
        functions = {
            "dilate": ndimage.binary_dilation,
            "erode": ndimage.binary_erosion,
            "fill holes": ndimage.binary_fill_holes,
        }
        if operation not in functions:
            raise ValueError("Unknown mask operation.")
        return self.apply(mask_id, functions[operation](mask), operation)


def threshold_mask(acquisition, observation, lower, upper):
    if not np.isfinite(lower) or not np.isfinite(upper) or lower > upper:
        raise ValueError("Threshold limits must be finite and ordered.")
    volume = acquisition.observations[..., observation]
    return np.isfinite(volume) & (volume >= lower) & (volume <= upper)
