import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import nibabel as nib
import numpy as np
import pytest
from test_brain import fake_engine
from test_workflows import wait_task

from easyqmr.application.project import ObjectKind, Project
from easyqmr.core.acquisition import Acquisition


def alignment_inputs(window, series):
    window.set_acquisition(Acquisition(series.data[..., 0], series.affine), "Reference")
    reference = window.workspace.dataset_id
    window.set_acquisition(Acquisition(series.data[..., 1], series.affine), "Moving")
    moving = window.workspace.dataset_id
    window.preparation_actions.open_alignment([reference, moving])
    panel = window.view.processing_panel
    panel.method_combo.setCurrentIndex(panel.method_combo.findData("resample"))
    return reference, moving


def assert_panel_fits(panel, qt_app):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QAbstractScrollArea, QWidget

    qt_app.processEvents()
    for widget in panel.findChildren(QWidget):
        if widget.isVisible() and widget.window() is panel.window():
            assert not isinstance(widget, QAbstractScrollArea)
            assert panel.rect().contains(widget.rect().translated(widget.mapTo(panel, QPoint())))


def test_preparation_tabs_have_matching_search_and_scroll_free_options(
    desktop_window, series, qt_app
):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFrame

    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    window.set_series(series, "Reference")
    tabs = window.view.preparation_tabs
    processing, segmentation = window.view.processing_panel, window.view.segmentation_panel
    refinement = window.view.refinement_panel
    default_pages = processing.pages.currentWidget(), segmentation.current_effect
    divider_positions = []
    for panel, buttons, query, expected in (
        (processing, processing.tool_buttons, "bRaIn", "brain"),
        (segmentation, segmentation.effect_buttons, "bRaIn", "brain"),
        (segmentation, segmentation.effect_buttons, "ToTaL", "total_segmentation"),
        (refinement, refinement.effect_buttons, "LaRgEsT", "largest region"),
    ):
        tabs.setCurrentWidget(panel)
        qt_app.processEvents()
        divider_positions.append(panel.findChild(QFrame, "preparationDivider").x())
        panel.tool_search.setFocus()
        QTest.keyClicks(panel.tool_search, query)
        assert [name for name, button in buttons.items() if button.isVisible()] == [expected]
        panel.tool_search.setText("unmatched")
        assert all(button.isHidden() for button in buttons.values())
        panel.tool_search.clear()
        assert all(button.isVisible() for button in buttons.values())
        assert_panel_fits(panel, qt_app)
    assert len(set(divider_positions)) == 1
    assert (processing.pages.currentWidget(), segmentation.current_effect) == default_pages
    tabs.setCurrentWidget(segmentation)
    segmentation.effect_buttons["rectangle"].click()
    assert_panel_fits(segmentation, qt_app)
    segmentation.effect_buttons["brain"].click()
    assert_panel_fits(segmentation, qt_app)
    tabs.setCurrentWidget(processing)
    processing.tool_buttons["brain"].click()
    assert_panel_fits(processing, qt_app)
    assert window.size() == window.minimumSize()


def test_totalsegmentator_reviews_and_saves_individual_structures(
    desktop_window, series, qt_app, monkeypatch, tmp_path
):
    from easyqmr.application import total_segmentation

    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    window.set_series(series, "MRI")
    window.view.echo_combo.setCurrentIndex(1)
    panel = window.view.segmentation_panel
    window.view.preparation_tabs.setCurrentWidget(panel)
    panel.effect_buttons["total_segmentation"].click()
    options = panel.total_options
    assert options.backend_combo.currentData() == "auto"
    assert options.save_button.isVisible() and not options.save_button.isEnabled()
    assert_panel_fits(panel, qt_app)

    calls = []

    def run(command, log, cancelled, *, env, workers):
        calls.append(command)
        assert workers and command[command.index("--task") + 1] == "total_mr"
        assert command[command.index("--device") + 1] == "gpu"
        assert "--fast" in command and "--ml" in command
        config = Path(env["TOTALSEG_HOME_DIR"]) / "config.json"
        assert not json.loads(config.read_text(encoding="utf-8"))["send_usage_stats"]
        Path(env["TOTALSEG_WEIGHTS_PATH"]).mkdir()
        source = nib.load(command[command.index("-i") + 1])
        np.testing.assert_allclose(source.get_fdata(), series.data[..., 1])
        labels = np.zeros(source.shape, dtype=np.uint8)
        labels[1, 1, 1] = 1
        labels[2, 1, 1] = 5
        nib.save(nib.Nifti1Image(labels, source.affine), command[command.index("-o") + 1])
        return 0

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(total_segmentation, "version", lambda _: "2.18.0")
    monkeypatch.setattr(total_segmentation, "_run_native", run)
    monkeypatch.setitem(
        sys.modules, "torch", SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True))
    )
    monkeypatch.setitem(
        sys.modules,
        "totalsegmentator.map_to_binary",
        SimpleNamespace(class_map={"total_mr": {1: "spleen", 5: "liver"}}),
    )
    options.preview_button.click()
    assert options.progress.isVisible() and options.cancel_button.isEnabled()
    wait_task(window)
    assert len(calls) == 1 and not options.progress.isVisible()
    assert options.feedback.text().startswith("CUDA")
    project = window.workspace.project
    assert not list(project.items(ObjectKind.SEGMENTATION))
    assert not options.save_button.isEnabled()
    assert_panel_fits(panel, qt_app)
    assert not Path(calls[0][calls[0].index("-i") + 1]).exists()
    assert (tmp_path / ".easyqmr/totalsegmentator/2.18.0/total_mr-fast").is_dir()

    for label, name, voxel in ((5, "Liver", (2, 1, 1)), (1, "Spleen", (1, 1, 1))):
        options.label_combo.setCurrentIndex(options.label_combo.findData(label))
        assert options.save_button.isEnabled()
        options.save_button.click()
        node = project.get(window.workspace.mask_id)
        assert node.name == name and node.payload.observation_index == 1
        assert node.payload.mask.sum() == 1 and node.payload.mask[voxel]
        method = json.loads(node.payload.method)
        assert method["label_value"] == label and method["device"] == "cuda"
        assert not options.save_button.isEnabled() and window._mask_selected()
        window.hide_mask()
        assert not window._mask_selected()
        assert window.preparation_actions.display_plane(series.data[:, :, 1, 1], 2, 1) is None
    assert len(list(project.items(ObjectKind.SEGMENTATION))) == 2
    assert len(calls) == 1


@pytest.mark.parametrize("create_set", [False, True])
def test_alignment_is_reviewed_in_three_planes_and_applied_to_the_inputs(
    desktop_window, series, qt_app, create_set
):
    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    reference, moving = alignment_inputs(window, series)
    panel = window.view.processing_panel
    panel.moving_button.click()
    assert panel.moving_list.window().isVisible()
    assert panel.moving_list.window() is not window
    panel.moving_list.window().close()
    project = window.workspace.project
    original = project.get(moving).payload.data.copy()
    window.workspace.set_mask(np.ones(series.shape, dtype=bool), "Moving mask")
    mask_id = window.workspace.mask_id
    window.display_mask(created=True)
    panel.preview_button.click()
    wait_task(window)
    assert window.workspace.dataset_id == reference
    assert project.get(moving).revision == 1
    assert len(project.items(ObjectKind.DATASET)) == 2
    assert not panel.save_button.isEnabled()
    assert window.preparation_actions.preview is not None
    assert panel.comparison_controls.isVisible()
    assert panel.alignment_setup.isHidden()
    assert_panel_fits(panel, qt_app)
    for mode in ("Blend", "Checkerboard", "Reference", "Prepared image"):
        panel.mode_combo.setCurrentText(mode)
        for axis in range(3):
            index = window.cursor_ijk[axis]
            plane = np.take(project.get(reference).payload.data, index, axis=axis)
            result = window.preparation_actions.display_plane(plane, axis, index)
            assert result[0].shape == plane.shape
            assert np.isfinite(result[0]).all()
    np.testing.assert_array_equal(project.get(moving).payload.data, original)
    panel.create_set.setChecked(create_set)
    assert panel.name_edit.isVisible() == create_set
    panel.review_check.setChecked(True)
    assert panel.save_button.isEnabled()
    panel.save_button.click()
    assert window.preparation_actions.preview is None
    assert len(project.items(ObjectKind.DATASET)) == (3 if create_set else 2)
    assert project.get(moving).revision == 2
    np.testing.assert_array_equal(project.versions[moving, 1].payload.data, original)
    if create_set:
        np.testing.assert_array_equal(window.workspace.acquisition.data, series.data[..., :2])
    else:
        assert window.workspace.dataset_id == moving and window.workspace.dataset_revision == 2
        np.testing.assert_array_equal(window.workspace.acquisition.data, series.data[..., 1])
    assert window.view.input_browser.object_ids() == [window.workspace.dataset_id]
    assert window.project_actions.dirty
    assert window.view.output_dock.windowTitle() == "Masks"
    masks = window.view.output_browser
    assert masks.topLevelItemCount() == 1
    root = masks.topLevelItem(0)
    assert root.text(0) == "Segmentations" and root.childCount() == 1
    assert project.is_stale(mask_id)
    masks.setCurrentItem(root.child(0))
    masks.itemClicked.emit(root.child(0), 0)
    assert window.workspace.mask_id == mask_id
    assert window.workspace.dataset_id == moving and window.workspace.dataset_revision == 1


def test_changing_registration_parameters_discards_a_reviewed_preview(desktop_window, series):
    window = desktop_window
    alignment_inputs(window, series)
    panel = window.view.processing_panel
    panel.preview_button.click()
    wait_task(window)
    panel.review_check.setChecked(True)
    panel.interpolation_combo.setCurrentIndex(1)
    assert window.preparation_actions.preview is None
    assert not panel.save_button.isEnabled()
    assert not panel.review_check.isChecked()
    assert len(window.workspace.project.objects) == 2


def test_brain_extraction_preview_scroll_save_and_manual_refinement(
    desktop_window, monkeypatch, qt_app
):
    fake_engine(monkeypatch)
    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    acquisition = Acquisition(np.arange(125).reshape(5, 5, 5), np.eye(4))
    window.set_acquisition(acquisition, "T2")
    panel = window.view.processing_panel
    panel.select_tool("brain")
    options = panel.brain_options
    assert options.preview_button.text() == "Estimate"
    assert options.apply_button.isVisible() and not options.apply_button.isEnabled()
    assert options.save_button.isVisible() and not options.save_button.isEnabled()
    options.preview_button.click()
    wait_task(window)
    preview = window.preparation_actions.preview
    assert preview is not None and len(window.workspace.project.objects) == 1
    assert_panel_fits(panel, qt_app)
    window.step_plane(2, -1)
    assert window.preparation_actions.preview is preview
    assert window.view.source_view._preview_fill is not None
    assert options.save_button.isEnabled()
    options.save_button.click()
    assert window.workspace.mask.sum() == 8
    assert len(window.workspace.project.items(ObjectKind.SEGMENTATION)) == 1
    refinement = window.view.refinement_panel
    window.view.preparation_tabs.setCurrentWidget(refinement)
    refinement.select_effect("dilate")
    refinement.apply_button.click()
    assert window.workspace.mask.sum() > 8
    np.testing.assert_array_equal(window.workspace.acquisition.data, acquisition.data)


def test_extraction_locks_input_until_estimated_and_applies_to_the_whole_image(
    desktop_window, monkeypatch, qt_app
):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest

    from easyqmr.application import brain

    fake_engine(monkeypatch)
    run_native = brain._run_native
    started, release = Event(), Event()

    def wait_then_run(*args):
        started.set()
        assert release.wait(5)
        return run_native(*args)

    monkeypatch.setattr(brain, "_run_native", wait_then_run)
    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    volume = np.arange(125).reshape(5, 5, 5)
    acquisition = Acquisition(np.stack((volume, volume + 100), axis=-1), np.eye(4))
    window.set_acquisition(acquisition, "Input")
    project = window.workspace.project
    original_id = window.workspace.dataset_id
    view = window.view
    view.echo_combo.setCurrentIndex(1)
    panel = view.processing_panel
    panel.select_tool("brain")
    options = panel.brain_options
    options.preview_button.click()
    try:
        assert started.wait(3)
        assert options.progress_controls.isVisible()
        assert not view.progress.isVisible()
        assert options.cancel_button.isEnabled()
        assert_panel_fits(panel, qt_app)
        clicks = QSignalSpy(view.reset_button.clicked)
        QTest.mouseClick(view.reset_button, Qt.MouseButton.LeftButton)
        assert clicks.count() == 0
        assert not options.apply_button.isEnabled()
        assert not options.save_button.isEnabled()
        QTest.mouseClick(options.cancel_button, Qt.MouseButton.LeftButton)
        assert window.task.isInterruptionRequested()
    finally:
        release.set()
    wait_task(window)
    assert not options.progress_controls.isVisible()
    assert "cancelled" in options.feedback.text()
    assert not options.apply_button.isEnabled()
    QTest.mouseClick(view.reset_button, Qt.MouseButton.LeftButton)
    assert clicks.count() == 1

    options.preview_button.click()
    wait_task(window)
    assert options.feedback.text().startswith("Estimate ready")
    assert len(project.objects) == 1
    assert options.apply_button.isEnabled() and options.save_button.isEnabled()
    options.apply_button.click()

    expected = np.zeros_like(acquisition.data)
    expected[1:3, 1:3, 1:3, :] = acquisition.data[1:3, 1:3, 1:3, :]
    assert window.workspace.dataset_id == original_id and window.workspace.dataset_revision == 2
    assert len(project.items(ObjectKind.DATASET)) == 1
    assert view.echo_combo.currentIndex() == 1
    assert not project.items(ObjectKind.SEGMENTATION)
    assert window.workspace.mask is None
    np.testing.assert_array_equal(window.workspace.acquisition.data, expected)
    np.testing.assert_array_equal(project.versions[original_id, 1].payload.data, acquisition.data)
    assert view.input_browser.object_ids() == [original_id]
    assert view.output_browser.topLevelItem(0).childCount() == 0
    assert options.apply_button.isVisible() and not options.apply_button.isEnabled()
    assert options.save_button.isVisible() and not options.save_button.isEnabled()


def test_anatomical_brainchop_tool_requires_explicit_t1_confirmation(
    desktop_window, monkeypatch, qt_app
):
    fake_engine(monkeypatch)
    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    window.set_acquisition(Acquisition(np.arange(125).reshape(5, 5, 5), np.eye(4)), "T1")
    window.view.preparation_tabs.setCurrentIndex(1)
    panel = window.view.segmentation_panel
    panel.select_effect("brain")
    options = panel.brain_options
    assert not options.preview_button.isEnabled()
    options.confirm_t1.setChecked(True)
    assert options.preview_button.isEnabled()
    options.preview_button.click()
    wait_task(window)
    assert options.label_combo.count() == 3
    assert_panel_fits(panel, qt_app)
    options.label_combo.setCurrentIndex(1)
    options.review_check.setChecked(True)
    options.save_button.click()
    assert len(window.workspace.project.items(ObjectKind.SEGMENTATION)) == 2
    window.set_acquisition(Acquisition(np.arange(125).reshape(5, 5, 5), np.eye(4)), "T2")
    assert not options.confirm_t1.isChecked()
    assert not options.preview_button.isEnabled()


def test_import_and_prepare_opens_alignment_without_combining_incompatible_images(
    desktop_window, series, monkeypatch
):
    from PySide6.QtWidgets import QDialog

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    first = Acquisition.from_echo_series(series)
    affine = first.affine.copy()
    affine[2, 3] += 40
    second = replace(first, affine=affine)

    def review(dialog):
        assert not dialog.combine_check.isEnabled()
        dialog.prepare_button.click()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AcquisitionEditor, "exec", review)
    window = desktop_window
    window.view.processing_panel.tool_search.setText("brain")
    window.project_actions.review_import([("First", first), ("Second", second)])
    wait_task(window)
    panel = window.view.processing_panel
    assert window.view.preparation_tabs.currentWidget() is panel
    assert not panel.tool_search.text()
    assert panel.moving_list.count() == 1 and len(panel.moving_ids()) == 1
    assert len(window.workspace.project.objects) == 2
    assert window.preparation_actions.preview is None
    assert panel.preview_button.isEnabled()
    assert panel.reference_combo.currentText() == "First"


def test_switching_project_or_dataset_does_not_reuse_a_processing_preview(desktop_window, series):
    window = desktop_window
    alignment_inputs(window, series)
    panel = window.view.processing_panel
    panel.preview_button.click()
    wait_task(window)
    assert window.preparation_actions.preview is not None
    replacement = Project()
    replacement.add_dataset(Acquisition(np.ones((2, 2, 2)), np.eye(4)), "Different shape")
    window.project_actions.adopt(replacement)
    assert window.preparation_actions.preview is None
    assert panel.reference_combo.count() == 1
    assert panel.moving_list.count() == 0
    assert not panel.save_button.isEnabled()


@pytest.mark.skipif(os.environ.get("EASYQMR_RENDER_TESTS") != "1", reason="Requires OpenGL")
def test_preview_changes_display_range_and_keeps_all_three_vtk_planes_visible(
    desktop_window, qt_app
):
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

    window = desktop_window
    window.show()
    x, y, z = np.indices((24, 28, 20))
    volume = (x + y + z).astype(float) * 20
    first = Acquisition(volume, np.diag([1.3, 1.3, 1.7, 1.0]))
    window.set_acquisition(first, "Reference")
    reference = window.workspace.dataset_id
    window.set_acquisition(replace(first, data=volume * 0.7), "Moving")
    moving = window.workspace.dataset_id
    window.preparation_actions.open_alignment([reference, moving])
    panel = window.view.processing_panel
    panel.method_combo.setCurrentIndex(panel.method_combo.findData("resample"))
    panel.preview_button.click()
    wait_task(window)
    qt_app.processEvents()
    for viewer in (window.view.source_view, window.view.plane_i_view, window.view.plane_j_view):
        assert viewer.lut.GetRange() == (0, 1)
        viewer.canvas.render_scene()
        capture = vtkWindowToImageFilter()
        capture.SetInput(viewer.canvas.GetRenderWindow())
        capture.ReadFrontBufferOff()
        capture.Update()
        pixels = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars())
        assert np.count_nonzero(np.all(pixels[:, :3] > 50, axis=1)) > 1000
    panel.discard_button.click()
    assert window.view.source_view.lut.GetRange()[1] > 100
