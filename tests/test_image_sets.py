import numpy as np

from easyqmr.application.acquisitions import import_acquisitions
from easyqmr.application.analysis import analyze
from easyqmr.application.project import ObjectKind, Project
from easyqmr.core.acquisition import Acquisition
from easyqmr.core.t2 import FitStatus
from easyqmr.io.project import load_project, save_project


def project_with_set(series):
    project = Project()
    echoes = [
        Acquisition(series.data[..., i], series.affine, {"EchoTime": np.array([te])})
        for i, te in enumerate(series.echo_times_ms)
    ]
    nodes = import_acquisitions(
        project,
        echoes,
        [f"Echo {i + 1}" for i in range(len(echoes))],
        combine=True,
        name="T2 image set",
    )
    return project, nodes


def select_item(browser, item):
    from PySide6.QtCore import QItemSelectionModel

    browser.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)


def test_inputs_organize_combined_images_under_one_set_without_source_duplicates(
    desktop_window, series
):
    from PySide6.QtCore import Qt

    from easyqmr.ui.object_browser import OBSERVATION_ROLE

    project, nodes = project_with_set(series)
    project.add_dataset(Acquisition(series.data[..., 0], series.affine), "Individual image")
    window = desktop_window
    window.project_actions.adopt(project)
    browser = window.view.input_browser
    assert browser.topLevelItemCount() == 1
    group = browser.topLevelItem(0)
    assert group.text(0).splitlines()[0] == nodes[-1].name
    assert group.data(0, Qt.ItemDataRole.UserRole) == nodes[-1].id
    assert group.childCount() == len(series.echo_times_ms)
    assert "shared ROIs" in group.text(0)
    assert window.workspace.dataset_id == nodes[-1].id
    for i in range(group.childCount()):
        child = group.child(i)
        assert child.data(0, Qt.ItemDataRole.UserRole) == nodes[-1].id
        assert child.data(0, OBSERVATION_ROLE) == i
        assert f"{series.echo_times_ms[i]:g} ms" in child.text(0)
    assert len(project.items(ObjectKind.DATASET)) == len(nodes) + 1


def test_roi_is_shared_across_every_image_when_clicking_children_or_using_navigator(
    desktop_window, series
):
    from PySide6.QtCore import Qt

    from easyqmr.ui.object_browser import OBSERVATION_ROLE

    project, nodes = project_with_set(series)
    window = desktop_window
    window.project_actions.adopt(project)
    window.project_actions.rectangle(0, 0, 1, 1)
    mask_id = window.workspace.mask_id
    mask = window.workspace.mask.copy()
    cursor = window.cursor_ijk
    browser = window.view.input_browser
    group = browser.topLevelItem(0)
    for i in range(group.childCount()):
        select_item(browser, group.child(i))
        assert window.workspace.dataset_id == nodes[-1].id
        assert window.workspace.mask_id == mask_id
        assert window.cursor_ijk == cursor
        assert window.view.echo_combo.currentIndex() == i
        assert window.view.source_view._mask_fill is not None
        np.testing.assert_array_equal(window.workspace.mask, mask)
        assert browser.object_ids() == [nodes[-1].id]
    select_item(browser, group)
    assert window.workspace.mask_id == mask_id
    window.view.echo_combo.setCurrentIndex(2)
    assert browser.currentItem().data(0, OBSERVATION_ROLE) == 2
    assert browser.currentItem().data(0, Qt.ItemDataRole.UserRole) == nodes[-1].id
    assert window.workspace.mask_id == mask_id
    assert "shared across 5" in window.mask_description()
    assert len(project.items(ObjectKind.SEGMENTATION)) == 1


def test_sets_keep_independent_rois_and_restore_them_when_returning_or_reopening(
    desktop_window, series, tmp_path
):
    project, nodes = project_with_set(series)
    other = project.add_dataset(Acquisition.from_echo_series(series), "Other set")
    window = desktop_window
    window.project_actions.adopt(project)
    window.project_actions.rectangle(0, 0, 1, 1)
    first_mask = window.workspace.mask_id
    browser = window.view.input_browser
    assert browser.topLevelItemCount() == 2
    select_item(browser, browser.topLevelItem(1))
    assert window.workspace.dataset_id == other.id
    assert window.workspace.mask is None
    window.project_actions.rectangle(2, 0, 3, 1)
    other_mask = window.workspace.mask_id
    select_item(browser, browser.topLevelItem(0).child(3))
    assert window.workspace.mask_id == first_mask
    select_item(browser, browser.topLevelItem(1).child(1))
    assert window.workspace.mask_id == other_mask
    restored = load_project(save_project(project, tmp_path / "sets.easyqmr"))
    window.project_actions.adopt(restored)
    assert window.workspace.dataset_id == nodes[-1].id
    assert window.workspace.mask_id == first_mask
    assert window.view.input_browser.topLevelItem(0).childCount() == 5


def test_quantification_fits_all_echoes_with_the_single_set_roi(desktop_window, series):
    from test_workflows import wait_task

    project, nodes = project_with_set(series)
    window = desktop_window
    window.project_actions.adopt(project)
    window.project_actions.rectangle(0, 0, 1, 1)
    mask_id = window.workspace.mask_id
    mask = window.workspace.mask.copy()
    window.view.workspace_tabs.setCurrentIndex(1)
    browser = window.view.input_browser
    group = browser.topLevelItem(0)
    select_item(browser, group.child(4))
    assert window.workspace.mask_id == mask_id
    window.view.confirm_sequence.setChecked(True)
    window.run_analysis()
    wait_task(window)
    result = window.workspace.analysis.result
    assert np.count_nonzero(result.status == FitStatus.VALID) == np.count_nonzero(mask)
    assert np.all(result.status[~mask] == FitStatus.EXCLUDED)
    np.testing.assert_array_equal(result.echo_times_ms, series.echo_times_ms)
    run = project.get(window.workspace.run_id)
    assert {parent.id for parent in run.parents} == {nodes[-1].id, mask_id}
    group = browser.topLevelItem(0)
    select_item(browser, group.child(1))
    assert window.workspace.analysis is not None
    assert window.workspace.mask_id == mask_id


def test_reopening_unmasked_fit_does_not_implicitly_use_a_set_roi(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Set")
    window._analysis_ready(analyze(series))
    unmasked_run = window.workspace.run_id
    window.project_actions.rectangle(0, 0, 1, 1)
    assert window.workspace.mask_id is not None
    window.project_actions.activate_run(unmasked_run)
    assert window.workspace.mask_id is None
    assert window.workspace.mask is None


def test_individual_imports_remain_available_in_reference_images(desktop_window, series):
    project = Project()
    items = [Acquisition(series.data[..., i], series.affine) for i in range(2)]
    import_acquisitions(project, items, ["Image A", "Image B"])
    window = desktop_window
    window.project_actions.adopt(project)
    assert window.view.input_browser.topLevelItemCount() == 0
    window.view.workspace_tabs.setCurrentIndex(1)
    browser = window.view.reference_browser
    assert browser.topLevelItem(0).text(0) == "Individual images"
    batch = browser.topLevelItem(0).child(0)
    assert batch.childCount() == 2
    window.project_actions.rectangle(0, 0, 1, 1)
    batch = browser.topLevelItem(0).child(0)
    select_item(browser, batch.child(1))
    assert window.workspace.mask_id is None
