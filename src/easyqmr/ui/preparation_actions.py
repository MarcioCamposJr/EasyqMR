"""Coordinate cancellable preparation, visual review and explicit publication."""

import numpy as np
from PySide6.QtCore import QSignalBlocker

from easyqmr.application.brain import (
    ModelSegmentationPreview,
    prepare_brain,
    publish_brain,
    publish_brain_image,
)
from easyqmr.application.preparation import (
    prepare_alignment,
    publish_alignment,
)
from easyqmr.application.total_segmentation import prepare_total_segmentation, publish_total_segment
from easyqmr.ui.model_segmentation_options import ModelSegmentationOptions


class PreparationActions:
    def __init__(self, window):
        self.window = window
        self.preview = None
        self.owner = None
        self._ranges = {}

    def clear_preview(self, *, owner=None, redraw=True):
        if owner is not None and owner is not self.owner:
            return
        previous = self.owner
        self.preview = self.owner = None
        self._ranges.clear()
        if previous is not None:
            with QSignalBlocker(previous.review_check):
                previous.review_check.setChecked(False)
            if isinstance(previous, ModelSegmentationOptions) and previous.inline:
                previous.feedback.clear()
                previous.feedback.setToolTip("")
            if redraw and hasattr(self.window, "project_actions"):
                self.window._update_controls()
                self.window.render()

    def update_state(self, *, enabled):
        window = self.window
        project = window.workspace.project
        panel = window.view.processing_panel
        panel.sync(project, window.workspace.dataset_id)
        if self.preview:
            nodes = (
                [self.preview.source]
                if isinstance(self.preview, ModelSegmentationPreview)
                else [
                    self.preview.reference,
                    *(node for node, _ in self.preview.images),
                ]
            )
            if any(
                node.id not in project.objects or project.get(node.id).revision != node.revision
                for node in nodes
            ):
                self.clear_preview(redraw=False)
        panel.setEnabled(enabled or window._task_panel is panel.brain_options)
        has_alignment = self.owner is panel and self.preview is not None
        panel.alignment_setup.setVisible(not has_alignment)
        panel.comparison_controls.setVisible(has_alignment)
        panel.preview_button.setEnabled(enabled and bool(panel.moving_ids()))
        panel.save_button.setEnabled(enabled and has_alignment and panel.review_check.isChecked())
        panel.discard_button.setEnabled(enabled and has_alignment)
        for control in (
            panel.preview_combo,
            panel.mode_combo,
            panel.opacity_slider,
            panel.review_check,
        ):
            control.setEnabled(enabled and has_alignment)
        panel.iterations_spin.setEnabled(panel.method_combo.currentData() == "rigid")
        source = project.objects.get(window.workspace.dataset_id)
        observation = max(0, window.view.echo_combo.currentIndex())
        segmentation = window.view.segmentation_panel
        for options in (
            panel.brain_options,
            segmentation.brain_options,
            segmentation.total_options,
        ):
            options.update_state(
                enabled=enabled,
                source=source,
                observation=observation,
                has_preview=self.owner is options and self.preview is not None,
            )

    def open_alignment(self, ids):
        view = self.window.view
        view.workspace_tabs.setCurrentIndex(0)
        view.preparation_tabs.setCurrentIndex(0)
        panel = view.processing_panel
        panel.tool_search.clear()
        panel.select_tool("alignment")
        panel.sync(self.window.workspace.project, self.window.workspace.dataset_id)
        panel.select_inputs(ids)
        view.inspection_dock.show()

    def preview_alignment(self):
        window = self.window
        if window.task is not None:
            return
        panel = window.view.processing_panel
        reference_id, moving_ids = panel.reference_combo.currentData(), panel.moving_ids()
        if not reference_id or not moving_ids:
            return
        options = {
            "method": panel.method_combo.currentData(),
            "interpolation": panel.interpolation_combo.currentData(),
            "reference_observation": panel.reference_observation.value() - 1,
            "moving_observation": panel.moving_observation.value() - 1,
            "iterations": panel.iterations_spin.value(),
        }
        window.cancel_segmentation_preview()
        project = window.workspace.project
        window._start_task(
            lambda progress, cancelled: prepare_alignment(
                project,
                reference_id,
                moving_ids,
                **options,
                progress=progress,
                cancelled=cancelled,
            ),
            self._alignment_ready,
            "Preparing alignment preview…",
            cancellable=True,
        )

    def _alignment_ready(self, preview):
        window = self.window
        panel = window.view.processing_panel
        window.workspace.activate_dataset(preview.reference.id, preview.reference.revision)
        window.display_dataset()
        window.view.echo_combo.setCurrentIndex(panel.reference_observation.value() - 1)
        self.preview, self.owner = preview, panel
        with QSignalBlocker(panel.preview_combo):
            panel.preview_combo.clear()
            for node, _ in preview.images:
                panel.preview_combo.addItem(node.name)
        panel.review_check.setChecked(False)
        coverage = [
            np.isfinite(image.observations[..., 0]).mean() * 100 for _, image in preview.images
        ]
        panel.feedback.setText(
            f"Coverage {min(coverage):.1f}–{max(coverage):.1f}% · review every image."
        )
        panel.feedback.setToolTip("Missing coverage remains NaN in the output")
        window.statusBar().showMessage("Review every image in all three planes before saving.")
        window.render()

    def save_alignment(self):
        panel = self.window.view.processing_panel
        if (
            self.window.task is not None
            or self.owner is not panel
            or not panel.review_check.isChecked()
        ):
            return
        try:
            nodes = publish_alignment(
                self.window.workspace.project,
                self.preview,
                panel.name_edit.text(),
                create_set=panel.create_set.isChecked(),
            )
        except ValueError as error:
            self.window._show_error(str(error))
            return
        self.clear_preview()
        self.window.project_actions._datasets_ready(nodes)
        self.window.view.output_browser.select_object(nodes[-1].id)
        self.window.statusBar().showMessage("Prepared outputs saved. Original images preserved.")

    def preview_model(self, options):
        window = self.window
        if window.task is not None or window.workspace.acquisition is None:
            return
        observation = max(0, window.view.echo_combo.currentIndex())
        project, dataset_id = window.workspace.project, window.workspace.dataset_id
        backend = options.backend_combo.currentData()
        if options.total_segmentation:
            prepare = prepare_total_segmentation
            settings = {"backend": backend}
            message = "Estimating MRI segmentation… Model weights download on first use."
        else:
            prepare = prepare_brain
            settings = {
                "model": options.model_combo.currentData(),
                "backend": backend,
                "confirmed_t1": options.confirm_t1.isChecked(),
            }
            message = (
                "Estimating brain extraction…"
                if options.extraction
                else "Running Brainchop locally…"
            )
        window.cancel_segmentation_preview()
        window.hide_mask()
        window._start_task(
            lambda progress, cancelled: prepare(
                project,
                dataset_id,
                observation=observation,
                progress=progress,
                cancelled=cancelled,
                **settings,
            ),
            lambda result: self._model_ready(result, options),
            message,
            cancellable=True,
            panel=options if options.inline else None,
        )

    def _model_ready(self, preview, options):
        self.preview, self.owner = preview, options
        with QSignalBlocker(options.label_combo):
            options.label_combo.clear()
            options.label_combo.addItem("All labels", 0)
            for value, name in preview.regions.items():
                options.label_combo.addItem(name, value)
        options.review_check.setChecked(False)
        if options.total_segmentation:
            device = preview.provenance["device"].upper()
            options.feedback.setText(f"{device} · Select a structure to review and save.")
            self.window.render()
            return
        status = "Estimate ready · review before applying" if options.extraction else "Preview"
        count = np.count_nonzero(preview.labels)
        options.feedback.setText(status if options.extraction else f"{status} · {count:,} voxels")
        options.feedback.setToolTip(preview.provenance["output_provenance"])
        if not options.extraction:
            self.window.statusBar().showMessage("Review the Brainchop preview before saving.")
        self.window.render()

    def save_model(self, options, *, as_image=False):
        if (
            self.window.task is not None
            or self.owner is not options
            or not (options.apply_button if as_image else options.save_button).isEnabled()
        ):
            return
        window = self.window
        preview = self.preview
        publish = publish_brain_image if as_image else publish_brain
        try:
            if options.total_segmentation:
                node = publish_total_segment(
                    window.workspace.project, preview, options.label_combo.currentData()
                )
                with QSignalBlocker(options.label_combo):
                    options.label_combo.setCurrentIndex(-1)
                window.workspace.activate_mask(node.id)
                window.display_mask(created=True)
                options.feedback.setText(f"Saved {node.name}.")
                return
            result = publish(window.workspace.project, preview, options.name_edit.text())
        except ValueError as error:
            window._show_error(str(error))
            return
        self.clear_preview()
        if as_image:
            window.project_actions._datasets_ready(result)
            window.view.echo_combo.setCurrentIndex(preview.observation)
            window.view.output_browser.select_object(result.id)
            options.feedback.setText("Brain extraction applied to the prepared image.")
        else:
            window.workspace.activate_mask(result[0].id)
            window.display_mask(created=True)
            window.statusBar().showMessage(
                f"Saved {len(result)} editable segment(s). Original intensities preserved."
            )

    def display_plane(self, plane, axis, position):
        """Return display-only comparison pixels or a draft mask on the active image grid."""
        window = self.window
        if self.preview is None or window.workspace.stage != "preparation":
            return None
        view = window.view
        if isinstance(self.preview, ModelSegmentationPreview):
            owner_visible = (
                view.preparation_tabs.currentWidget() is view.processing_panel
                and view.processing_panel.pages.currentWidget() is self.owner
            ) or (
                view.preparation_tabs.currentWidget() is view.segmentation_panel
                and self.owner.isVisibleTo(view.segmentation_panel)
            )
            if not owner_visible or window.workspace.dataset_id != self.preview.source.id:
                return None
            selected = self.owner.label_combo.currentData()
            if self.owner.total_segmentation and selected is None:
                return None
            labels = np.take(self.preview.labels, position, axis=axis)
            mask = labels == selected if selected else labels != 0
            title = "Brain extraction estimate" if self.owner.extraction else "Brainchop preview"
            if self.owner.total_segmentation:
                title = "TotalSegmentator preview"
            return plane, None, title, mask
        panel = view.processing_panel
        if (
            view.preparation_tabs.currentWidget() is not panel
            or panel.pages.currentWidget() is not panel.alignment_page
            or window.workspace.dataset_id != self.preview.reference.id
        ):
            return None
        index = max(0, panel.preview_combo.currentIndex())
        node, acquisition = self.preview.images[index]
        observation = min(panel.moving_observation.value() - 1, acquisition.observation_count - 1)
        moving = np.take(acquisition.observations[..., observation], position, axis=axis)
        reference_observation = max(0, view.echo_combo.currentIndex())
        reference = self.preview.reference.payload.observations[..., reference_observation]
        source = acquisition.observations[..., observation]

        def normalize(values, volume, key):
            if key not in self._ranges:
                finite = volume[np.isfinite(volume)]
                self._ranges[key] = np.percentile(finite, [2, 99]) if finite.size else (0, 1)
            low, high = self._ranges[key]
            return np.nan_to_num(np.clip((values - low) / max(high - low, 1e-12), 0, 1), nan=0)

        fixed = normalize(plane, reference, ("reference", reference_observation))
        moving = normalize(moving, source, (index, observation))
        mode = panel.mode_combo.currentText()
        if mode == "Checkerboard":
            indices = np.indices(plane.shape)
            pattern = (indices[0] // 16 + indices[1] // 16) % 2
            pixels = np.where(pattern, moving, fixed)
        elif mode == "Reference":
            pixels = fixed
        elif mode == "Prepared image":
            pixels = moving
        else:
            opacity = panel.opacity_slider.value() / 100
            pixels = fixed * (1 - opacity) + moving * opacity
        return pixels, (0, 1), f"Alignment preview · {node.name} · {mode}", None
