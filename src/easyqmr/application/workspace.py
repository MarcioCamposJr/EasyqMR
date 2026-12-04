"""Transient workstation state; input changes invalidate derived results."""

from dataclasses import dataclass, field

import numpy as np

from easyqmr.application.analysis import Analysis
from easyqmr.application.project import ObjectKind, Project
from easyqmr.core.acquisition import Acquisition, same_geometry
from easyqmr.io.series import EchoSeries


@dataclass
class Workspace:
    series: EchoSeries | None = None
    mask: np.ndarray | None = None
    analysis: Analysis | None = None
    label: str = "No volume loaded"
    project: Project = field(default_factory=Project)
    dataset_id: str | None = None
    mask_id: str | None = None
    run_id: str | None = None
    map_id: str | None = None
    dataset_revision: int = 1
    mask_revision: int | None = None
    stage: str = "preparation"
    _mask_choices: dict = field(default_factory=dict, repr=False)

    @property
    def acquisition(self):
        if self.dataset_id is None:
            return None
        return self.project.versions[self.dataset_id, self.dataset_revision].payload

    def replace(self, series: EchoSeries, label: str, mask=None):
        node = self.project.add_dataset(Acquisition.from_echo_series(series), label)
        self.activate_dataset(node.id)
        if mask is not None:
            self.set_mask(mask, "Synthetic region")

    def activate_dataset(self, dataset_id, revision=None, *, restore_mask=True):
        if self.dataset_id is not None:
            self._mask_choices[self.dataset_id, self.dataset_revision] = (
                (self.mask_id, self.mask_revision) if self.mask_id is not None else None
            )
        node = self.project.get(dataset_id, ObjectKind.DATASET)
        if revision is not None:
            node = self.project.versions[dataset_id, revision]
        self.dataset_id, self.dataset_revision, self.label = node.id, node.revision, node.name
        try:
            self.series = node.payload.echo_series()
        except ValueError:
            self.series = None
        self.mask, self.mask_id, self.mask_revision = None, None, None
        self.invalidate()
        if restore_mask:
            key = (node.id, node.revision)
            if key in self._mask_choices:
                choice = self._mask_choices[key]
            else:
                regions = [
                    region
                    for region in self.project.items(ObjectKind.SEGMENTATION)
                    if any(
                        parent.id == node.id and parent.revision == node.revision
                        for parent in region.parents
                    )
                ]
                choice = (regions[-1].id, regions[-1].revision) if regions else None
            if choice is not None and choice in self.project.versions:
                region = self.project.versions[choice].payload
                if same_geometry(
                    node.payload.shape, node.payload.affine, region.mask.shape, region.affine
                ):
                    self.activate_mask(*choice)

    def invalidate(self):
        self.analysis = None
        self.run_id = self.map_id = None

    def set_mask(self, mask, name="Imported mask", method="imported", **location):
        self.mask = mask
        if mask is not None:
            node = self.project.add_segmentation(
                self.dataset_id, mask, name, method=method, **location
            )
            self.mask_id, self.mask_revision, self.mask = node.id, node.revision, node.payload.mask
        else:
            self.mask_id, self.mask_revision = None, None
        self.invalidate()

    def activate_mask(self, mask_id, revision=None):
        node = self.project.get(mask_id, ObjectKind.SEGMENTATION)
        if revision is not None:
            node = self.project.versions[mask_id, revision]
        acquisition = self.acquisition
        if acquisition is None or not same_geometry(
            acquisition.shape, acquisition.affine, node.payload.mask.shape, node.payload.affine
        ):
            raise ValueError("Select a dataset with the same physical geometry as this mask.")
        self.mask_id, self.mask_revision, self.mask = node.id, node.revision, node.payload.mask
        self.invalidate()

    def publish(self, analysis):
        if self.dataset_revision != self.project.get(self.dataset_id).revision:
            raise ValueError("Select the current dataset revision before publishing a new fit.")
        if self.mask_id and self.mask_revision != self.project.get(self.mask_id).revision:
            raise ValueError("Select the current mask revision before publishing a new fit.")
        primary = analysis.report.get("estimated_parameter", "T2")
        run = self.project.add_fit(
            self.dataset_id,
            self.mask_id,
            analysis,
            f"{primary} fit {len(self.project.items(ObjectKind.FIT)) + 1:02}",
        )
        self.analysis, self.run_id = run.payload, run.id
        maps = self.project.maps_for_run(run.id)
        self.map_id = maps[0].id if maps else None
        return run

    def activate_run(self, run_id):
        run = self.project.get(run_id, ObjectKind.FIT)
        dataset = next(
            parent
            for parent in run.parents
            if self.project.versions[parent.id, parent.revision].kind == ObjectKind.DATASET
        )
        self.activate_dataset(dataset.id, dataset.revision, restore_mask=False)
        for parent in run.parents:
            if self.project.versions[parent.id, parent.revision].kind == ObjectKind.SEGMENTATION:
                self.activate_mask(parent.id, parent.revision)
        self.analysis, self.run_id = run.payload, run.id
        maps = self.project.maps_for_run(run.id)
        self.map_id = maps[0].id if maps else None
