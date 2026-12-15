import os

import numpy as np
import pytest

from easyqmr.application.acquisitions import (
    import_acquisitions,
    organize_datasets,
    suggest_group_name,
)
from easyqmr.application.project import Project
from easyqmr.core.acquisition import Acquisition
from easyqmr.io.project import load_project, save_project


def test_two_imports_stay_in_separate_named_folders_after_reopening(
    desktop_window, series, tmp_path
):
    from PySide6.QtCore import QItemSelectionModel

    project = Project()
    batches = []
    for subject in ("training05", "training02"):
        acquisitions = [Acquisition(series.data[..., i], series.affine) for i in range(4)]
        labels = [f"{subject}_{i + 1:02}_t2.nii.gz" for i in range(4)]
        batches.append(import_acquisitions(project, acquisitions, labels))
    assert (
        batches[0][0].payload.metadata["ImportGroup"]["id"]
        != batches[1][0].payload.metadata["ImportGroup"]["id"]
    )
    restored = load_project(save_project(project, tmp_path / "two-groups.easyqmr"))
    window = desktop_window
    window.project_actions.adopt(restored)
    window.view.workspace_tabs.setCurrentIndex(1)
    browser = window.view.reference_browser
    root = browser.topLevelItem(0)
    assert root.text(0) == "Individual images"
    assert root.childCount() == 2
    assert [root.child(i).text(0) for i in range(2)] == ["training05", "training02"]
    for index in range(2):
        folder = root.child(index)
        assert folder.childCount() == 4
        assert folder.child(0).text(0).startswith(("training05", "training02")[index])
    browser.setCurrentItem(root.child(0), 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
    assert browser.object_ids() == [node.id for node in batches[0]]
    assert window.view.combine_button.isEnabled()


def test_organizing_existing_images_does_not_invalidate_their_rois(series):
    project = Project()
    acquisition = Acquisition(series.data[..., 0], series.affine)
    first = project.add_dataset(acquisition, "training05_01_t2.nii.gz")
    second = project.add_dataset(acquisition, "training05_02_t2.nii.gz")
    roi = project.add_segmentation(first.id, np.ones(series.shape, dtype=bool), "ROI")
    group_id = organize_datasets(project, [first.id, second.id], "training05")
    for node in (first, second):
        current = project.get(node.id)
        assert current.revision == 1
        assert current.payload.data is acquisition.data
        assert current.payload.metadata["ImportGroup"] == {"id": group_id, "name": "training05"}
    assert not project.is_stale(roi.id)


def test_existing_flat_images_can_be_organized_from_the_current_selection(
    desktop_window, series, monkeypatch
):
    from PySide6.QtCore import QItemSelectionModel
    from PySide6.QtWidgets import QInputDialog

    window = desktop_window
    for i in range(2):
        window.set_acquisition(
            Acquisition(series.data[..., i], series.affine), f"training05_{i + 1:02}_t2.nii.gz"
        )
    window.view.workspace_tabs.setCurrentIndex(1)
    browser = window.view.reference_browser
    group = browser.topLevelItem(0)
    browser.clearSelection()
    for i in range(2):
        browser.setCurrentItem(group.child(i), 0, QItemSelectionModel.SelectionFlag.Select)
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("training05", True))
    window.project_actions.organize_selected()
    folder = browser.topLevelItem(0).child(0)
    assert folder.text(0) == "training05"
    assert folder.childCount() == 2
    assert all(window.workspace.project.get(key).revision == 1 for key in browser.object_ids())


def test_inputs_can_reopen_collapsed_image_sets(desktop_window, qt_app, series):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    project = Project()
    acquisitions = [Acquisition(series.data[..., i], series.affine) for i in range(2)]
    import_acquisitions(project, acquisitions, ["Echo 1", "Echo 2"], combine=True, name="Echoes")
    window = desktop_window
    window.project_actions.adopt(project)
    window.show()
    qt_app.processEvents()
    browser = window.view.input_browser
    group = browser.topLevelItem(0)
    row = browser.visualItemRect(group)
    arrow = QPoint(row.left() - browser.indentation() // 2, row.center().y())
    QTest.mouseClick(browser.viewport(), Qt.MouseButton.LeftButton, pos=arrow)
    qt_app.processEvents()
    assert not group.isExpanded()
    assert browser.visualItemRect(group.child(0)).isEmpty()

    QTest.mouseClick(browser.viewport(), Qt.MouseButton.LeftButton, pos=arrow)
    qt_app.processEvents()
    assert group.isExpanded()
    assert not browser.visualItemRect(group.child(0)).isEmpty()


def test_compatible_multi_file_import_defaults_to_one_image_set(qt_app, series):
    from PySide6.QtWidgets import QLabel, QSplitter

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    acquisition = Acquisition.from_echo_series(series)
    dialog = AcquisitionEditor(
        [acquisition, acquisition],
        ["training05_01_t2.nii.gz", "training05_02_t2.nii.gz"],
        mode="import",
    )
    dialog.show()
    qt_app.processEvents()
    assert dialog.combine
    assert dialog.name_label.text() == "Image set name"
    assert dialog.name_edit.text() == "training05"
    assert isinstance(dialog.layout().itemAt(0).widget(), QSplitter)
    images = dialog.image_list
    labels = {label.text(): label for label in images.parentWidget().findChildren(QLabel)}
    heading = labels["IMAGES / OBSERVATION ORDER"]
    count = labels[f"{2 * acquisition.observation_count} images"]
    assert dialog.name_row.y() < heading.y() < images.y() < count.y()
    assert count.geometry().right() == images.geometry().right()
    assert count.y() < dialog.combine_check.y() < dialog.up_button.y()
    dialog.combine_check.click()
    assert not dialog.combine
    assert dialog.name_label.text() == "Import group name"
    dialog.close()


def test_group_names_are_suggestions_without_inferring_scientific_parameters():
    assert (
        suggest_group_name(["training05_01_t2.nii.gz", "training05_04_t2.nii.gz"]) == "training05"
    )
    assert (
        suggest_group_name(["training02_01_t2.nii.gz", "training02_04_t2.nii.gz"]) == "training02"
    )
    assert suggest_group_name(["training05_04_t2.nii.gz"]) == "training05_04_t2"


def test_opening_a_different_project_discards_the_previous_tree_selection(desktop_window, series):
    window = desktop_window
    old = Project()
    item = Acquisition(series.data[..., 0], series.affine)
    original = import_acquisitions(old, [item], ["training05_01_t2.nii.gz"])
    window.project_actions.adopt(old)
    window.view.workspace_tabs.setCurrentIndex(1)
    browser = window.view.reference_browser
    browser.select_object(original[0].id)
    new = Project()
    replacement = import_acquisitions(new, [item], ["training02_01_t2.nii.gz"])
    window.project_actions.adopt(new)
    window.view.workspace_tabs.setCurrentIndex(1)
    assert window.workspace.dataset_id == replacement[0].id
    assert not window.project_actions.selected_dataset_ids()
    assert browser.topLevelItem(0).child(0).text(0) == "training02_01_t2"


@pytest.mark.skipif(os.environ.get("EASYQMR_RENDER_TESTS") != "1", reason="Requires OpenGL")
def test_switching_project_keeps_the_new_set_visible_in_all_three_planes(desktop_window, qt_app):
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

    window = desktop_window
    window.show()
    data = np.full((24, 28, 20), 750.0)
    image = Acquisition(data, np.diag([1.3, 1.3, 1.7, 1.0]))
    window.set_acquisition(Acquisition(data * 0.3, image.affine), "First import")
    qt_app.processEvents()
    project = Project()
    import_acquisitions(
        project, [image, image], ["echo01", "echo02"], combine=True, name="Second set"
    )
    window.project_actions.adopt(project)
    qt_app.processEvents()
    for viewer in (window.view.source_view, window.view.plane_j_view, window.view.plane_i_view):
        viewer.canvas.render_scene()
        capture = vtkWindowToImageFilter()
        capture.SetInput(viewer.canvas.GetRenderWindow())
        capture.ReadFrontBufferOff()
        capture.Update()
        pixels = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars())
        assert np.count_nonzero(np.all(pixels[:, :3] > 150, axis=1)) > 1000
