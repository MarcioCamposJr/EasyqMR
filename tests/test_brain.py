import json
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import nibabel as nib
import numpy as np
import pytest

from easyqmr.application import brain
from easyqmr.application.project import ObjectKind, Project
from easyqmr.core.acquisition import Acquisition
from easyqmr.core.t2 import ProcessingCancelled
from easyqmr.io.project import load_project, save_project


def fake_engine(monkeypatch, *, invalid=None):
    monkeypatch.setitem(
        sys.modules,
        "brainchop_cli.native",
        SimpleNamespace(find_executable=lambda model, adapt: f"brainchop-{model}.exe"),
    )
    monkeypatch.setattr(brain, "version", lambda package: "1.1.7")
    calls = []

    def run(command, log, cancelled):
        calls.append(command)
        image = nib.load(command[-1])
        labels = np.zeros(image.shape, dtype=np.float32)
        labels[1:3, 1:3, 1:3] = 1
        if "mindmap" in command[0]:
            labels[3:4, 1:3, 1:3] = 2
        affine = image.affine.copy()
        if invalid == "geometry":
            affine[0, 3] += 2
        elif invalid == "empty":
            labels[:] = 0
        elif invalid == "fractional":
            labels[0, 0, 0] = 1.5
        output = Path(
            command[command.index("--mask") + 1]
            if "--mask" in command
            else command[command.index("-o") + 1]
        )
        result = nib.Nifti1Image(labels, affine)
        result.header["descrip"] = b"brainchop 1.1.7 mindgrab/c9a01490 cpu exact"
        nib.save(result, output)
        return 0

    monkeypatch.setattr(brain, "_run_native", run)
    return calls


def test_brainchop_preview_preserves_native_grid_and_saves_editable_mask(monkeypatch, tmp_path):
    calls = fake_engine(monkeypatch)
    project = Project()
    acquisition = Acquisition(np.arange(125).reshape(5, 5, 5), np.diag([-0.8, 0.8, 2.2, 1]))
    node = project.add_dataset(acquisition, "T2")
    preview = brain.prepare_brain(project, node.id)
    assert len(project.objects) == 1
    assert "--no-turbo" in calls[0] and "--mask" in calls[0]
    assert not Path(calls[0][-1]).exists()
    masks = brain.publish_brain(project, preview, "Brain mask")
    assert len(masks) == 1 and masks[0].payload.mask.sum() == 8
    np.testing.assert_array_equal(masks[0].payload.affine, acquisition.affine)
    assert masks[0].payload.observation_index == 0
    provenance = json.loads(masks[0].payload.method)
    assert provenance["version"] == "1.1.7" and "c9a01490" in provenance["output_provenance"]
    restored = load_project(save_project(project, tmp_path / "brain.easyqmr"))
    assert restored.get(masks[0].id).payload.method == masks[0].payload.method
    project.revise(node.id, replace(acquisition, data=acquisition.data * 2), "edit input")
    assert project.is_stale(masks[0].id)
    with pytest.raises(ValueError, match="input changed"):
        brain.publish_brain(project, preview, "Outdated")


def test_anatomical_segmentation_requires_t1_confirmation_and_saves_labels_separately(monkeypatch):
    fake_engine(monkeypatch)
    project = Project()
    node = project.add_dataset(Acquisition(np.arange(125).reshape(5, 5, 5), np.eye(4)), "T1")
    with pytest.raises(ValueError, match="T1-weighted"):
        brain.prepare_brain(project, node.id, model="mindmap-fast")
    preview = brain.prepare_brain(project, node.id, model="mindmap-fast", confirmed_t1=True)
    masks = brain.publish_brain(project, preview, "Anatomy")
    assert len(masks) == 2
    assert masks[0].name.endswith("Cerebral white matter")
    assert masks[1].payload.color == "#cd3e4e"
    assert not np.any(masks[0].payload.mask & masks[1].payload.mask)
    assert all(node.kind == ObjectKind.SEGMENTATION for node in masks)


@pytest.mark.parametrize("invalid", ["geometry", "empty", "fractional"])
def test_invalid_brainchop_output_never_publishes_segments(monkeypatch, invalid):
    fake_engine(monkeypatch, invalid=invalid)
    project = Project()
    node = project.add_dataset(Acquisition(np.arange(125).reshape(5, 5, 5), np.eye(4)), "Input")
    with pytest.raises(ValueError):
        brain.prepare_brain(project, node.id)
    assert len(project.objects) == 1


def test_cancelled_inference_never_calls_native_engine(monkeypatch):
    calls = fake_engine(monkeypatch)
    project = Project()
    node = project.add_dataset(Acquisition(np.arange(125).reshape(5, 5, 5), np.eye(4)), "Input")
    with pytest.raises(ProcessingCancelled):
        brain.prepare_brain(project, node.id, cancelled=lambda: True)
    assert not calls


def test_native_cancellation_terminates_and_reaps_the_process(monkeypatch):
    class NativeProcess:
        stopped = False

        def wait(self, timeout=None):
            if self.stopped:
                return -15
            raise brain.subprocess.TimeoutExpired("brainchop", timeout)

        def poll(self):
            return -15 if self.stopped else None

        def terminate(self):
            self.stopped = True

    process = NativeProcess()
    monkeypatch.setattr(brain.subprocess, "Popen", lambda *args, **kwargs: process)
    checks = iter([False, True])
    with pytest.raises(ProcessingCancelled):
        brain._run_native(["brainchop"], None, lambda: next(checks))
    assert process.stopped
