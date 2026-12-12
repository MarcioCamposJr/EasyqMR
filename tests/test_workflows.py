import numpy as np
import pytest

from easyqmr.application.analysis import analyze
from easyqmr.application.project import ObjectKind, Project
from easyqmr.io.project import load_project, save_project


def wait_task(window):
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    while window.task is not None:
        window.task.finished.connect(loop.quit)
        timer.start(30000)
        loop.exec()
        assert timer.isActive() or window.task is None, (
            "Background operation did not finish in time"
        )
        timer.stop()
    assert window.task is None


@pytest.mark.parametrize("model_id", ["mono_t2", "mono_t2star"])
def test_preparation_quantification_analysis_share_real_objects(desktop_window, series, model_id):
    from PySide6.QtCore import Qt

    window = desktop_window
    window.set_series(series, "T2 acquisition")
    assert window.view.workspace_tabs.count() == 3
    window.view.echo_combo.setCurrentIndex(2)
    window.project_actions.rectangle(0, 0, 2, 1)
    mask_id = window.workspace.mask_id
    project = window.workspace.project
    assert len(project.items(ObjectKind.SEGMENTATION)) == 1
    assert np.count_nonzero(window.workspace.mask) == 6 * series.shape[2]
    prepared = window.view.output_browser
    selected_mask = prepared.currentItem()
    preview_size = window.view.output_browser.iconSize()
    window.view.workspace_tabs.setCurrentIndex(1)
    assert window.workspace.mask_id == mask_id
    browser = window.view.input_browser
    assert browser is prepared
    masks = browser.topLevelItem(0)
    mask = masks.child(0)
    assert masks.text(0) == "Segmentations"
    assert browser.iconSize() == preview_size
    assert mask.data(0, Qt.ItemDataRole.UserRole) == mask_id
    assert browser.currentItem() is mask is selected_mask
    window.view.clear_mask_button.click()
    assert window.workspace.mask_id is None
    assert browser.currentItem() is None
    window.view.echo_combo.setCurrentIndex(0)
    browser.setCurrentItem(mask)
    assert window.workspace.mask_id == mask_id
    assert window.view.echo_combo.currentIndex() == 2
    assert browser.currentItem() is mask
    window.view.model_combo.setCurrentIndex(window.view.model_combo.findData(model_id))
    window.view.confirm_sequence.setChecked(True)
    window.view.run_button.click()
    wait_task(window)
    run_id = window.workspace.run_id
    assert len(project.items(ObjectKind.FIT)) == 1
    assert len(project.items(ObjectKind.MAP)) == 5
    assert window.workspace.analysis.report["model_id"] == model_id
    window.view.workspace_tabs.setCurrentIndex(2)
    window.project_actions.analyze()
    wait_task(window)
    results = project.items(ObjectKind.RESULT)
    assert len(results) == 1
    assert results[0].payload.rows[0]["valid_voxels"] == 6 * series.shape[2]
    window.view.workspace_tabs.setCurrentIndex(0)
    assert window.workspace.run_id == run_id
    assert project.get(mask_id).payload.mask.any()


def test_multiple_fits_and_history_reselection_do_not_publish_duplicates(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input")
    window._analysis_ready(analyze(series))
    first = window.workspace.run_id
    window.view.max_t2.setValue(2000)
    window._analysis_ready(analyze(series))
    second = window.workspace.run_id
    assert first != second
    maps = window.workspace.project.maps_for_run(first)
    window.project_actions.activate_run(first, maps[3].id)
    assert window.workspace.map_id == maps[3].id
    assert len(window.workspace.project.items(ObjectKind.FIT)) == 2


def test_restore_historical_mask_cannot_be_mislabelled_as_current_input(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input", mask=np.ones(series.shape, dtype=bool))
    window._analysis_ready(analyze(series, mask=window.workspace.mask))
    run_id, mask_id = window.workspace.run_id, window.workspace.mask_id
    window.workspace.project.update_mask(mask_id, np.zeros(series.shape, dtype=bool))
    window.project_actions.activate_run(run_id)
    assert window.workspace.mask_revision == 1
    assert window.workspace.mask.all()
    assert window.workspace.project.is_stale(run_id)
    window.view.confirm_sequence.setChecked(True)
    assert not window.view.run_button.isEnabled()


def test_project_reopens_with_all_outputs_and_english_workspaces(desktop_window, series, tmp_path):
    window = desktop_window
    window.set_series(series, "Input")
    window._analysis_ready(analyze(series))
    path = save_project(window.workspace.project, tmp_path / "project.easyqmr")
    project = load_project(path)
    window.project_actions.adopt(project, path)
    assert len(project.items(ObjectKind.MAP)) == 5
    assert not window.project_actions.dirty
    window.view.workspace_tabs.setCurrentIndex(1)
    assert window.view.output_browser.topLevelItemCount() == 1
    assert window.view.output_browser.topLevelItem(0).childCount() == 5


def test_pre_fit_signal_inspection_and_mean_roi_probe_do_not_create_maps(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input", mask=np.ones(series.shape, dtype=bool))
    window.select_voxel(1, 1)
    assert window.view.decay_view.chart.GetNumberOfPlots() == 1
    window.view.workspace_tabs.setCurrentIndex(1)
    window.view.confirm_sequence.setChecked(True)
    window.probe_fit(True)
    wait_task(window)
    assert window.view.decay_view.chart.GetNumberOfPlots() == 2
    assert window.workspace.project.items(ObjectKind.MAP) == []


def test_analysis_multiselection_keeps_map_visible_and_uses_selected_region(desktop_window, series):
    from PySide6.QtCore import QItemSelectionModel, Qt
    from PySide6.QtWidgets import QTreeWidgetItemIterator

    window = desktop_window
    window.set_series(series, "Input")
    project = window.workspace.project
    mask = np.zeros(series.shape, dtype=bool)
    mask[0, :, :] = True
    region = project.add_segmentation(window.workspace.dataset_id, mask, "Selected region")
    window.view.workspace_tabs.setCurrentIndex(1)
    window._analysis_ready(analyze(series))
    maps = window.view.output_browser
    map_ids = [node.id for node in project.maps_for_run(window.workspace.run_id)[:2]]
    run_item = maps.topLevelItem(0)
    flags = QItemSelectionModel.SelectionFlag
    maps.setCurrentItem(run_item.child(0), 0, flags.ClearAndSelect)
    maps.setCurrentItem(run_item.child(1), 0, flags.Select)
    map_id = window.workspace.map_id
    window.view.workspace_tabs.setCurrentIndex(2)
    assert window.view.input_browser is maps
    assert set(maps.object_ids()) == set(map_ids)
    regions = window.view.reference_browser
    iterator = QTreeWidgetItemIterator(regions)
    while iterator.value():
        item = iterator.value()
        if item.data(0, Qt.ItemDataRole.UserRole) == region.id:
            regions.setCurrentItem(item, 0, flags.ClearAndSelect)
            break
        iterator += 1
    assert window.workspace.map_id == map_id
    assert regions.object_ids() == [region.id]
    assert window.view.analyze_button.isEnabled()
    window.view.analyze_button.click()
    wait_task(window)
    rows = project.items(ObjectKind.RESULT)[0].payload.rows
    assert len(rows) == 2
    assert all(row["region"] == "Selected region" and row["valid_voxels"] == 6 for row in rows)


def test_new_project_clears_prior_images_and_regional_results(desktop_window, series):
    from easyqmr.application.regional import analyze_regions

    window = desktop_window
    window.set_series(series, "Input")
    window._analysis_ready(analyze(series))
    result = analyze_regions(window.workspace.project, [window.workspace.map_id])
    window.project_actions.show_result(result)
    assert window.view.statistics_table.rowCount() == 1
    window.project_actions.adopt(Project())
    assert window.workspace.acquisition is None
    assert window.view.statistics_table.rowCount() == 0
    assert window.view.distribution_view._result is None
    assert window.view.distribution_view.unit_combo.count() == 0
    assert window.view.distribution_view.chart.GetNumberOfPlots() == 0
    assert not window.view.run_button.isEnabled()


def test_acquisition_planes_share_a_physical_cursor(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input")
    window.view.layout_combo.setCurrentIndex(0)
    window.select_plane_voxel(0, 2, 0)
    assert window.cursor_ijk == (2, 2, 0)
    assert window.cursor_ijk[2] == 0
    window.step_plane(0, -1)
    assert window.cursor_ijk == (1, 2, 0)
    world = (series.affine @ [*window.cursor_ijk, 1])[:3]
    assert window.view.plane_i_view.world_index(world) == (2, 0)
    assert window.view.plane_j_view.world_index(world) == (1, 0)


def test_a_run_can_be_reopened_after_its_map_objects_are_removed(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input")
    window._analysis_ready(analyze(series))
    project, run_id = window.workspace.project, window.workspace.run_id
    for node in project.maps_for_run(run_id):
        project.remove(node.id)
    window.project_actions.activate_run(run_id)
    assert window.workspace.analysis is not None
    assert window.workspace.map_id is None


def test_file_menu_saves_a_portable_project(desktop_window, series, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    window = desktop_window
    window.set_series(series, "Input")
    path = tmp_path / "menu-save.easyqmr"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(path), ""))
    file_menu = window.menuBar().actions()[0].menu()
    next(action for action in file_menu.actions() if action.text() == "Save project").trigger()
    wait_task(window)
    assert path.is_file()
    assert not window.project_actions.dirty
    assert len(load_project(path).items(ObjectKind.DATASET)) == 1


def test_residual_inspection_uses_original_signal_and_links_observation(desktop_window, series):
    from easyqmr.core.t2 import signal_model

    window = desktop_window
    window.set_series(series, "Input")
    window.select_voxel(1, 1)
    chart = window.view.residual_view
    assert chart.chart.GetNumberOfPlots() == 0
    analysis = analyze(series)
    window._analysis_ready(analysis)
    z = window.cursor_ijk[2]
    result = analysis.result
    expected = series.data[1, 1, z] - signal_model(
        series.echo_times_ms, result.s0[1, 1, z], result.t2_ms[1, 1, z]
    )
    assert chart.chart.GetNumberOfPlots() == 2
    np.testing.assert_allclose(chart._point_data[1], expected)
    assert "RMSE" in chart.title.text()
    assert "S₀" in chart.title.text()
    chart.observation_selected.emit(3)
    assert window.view.echo_combo.currentIndex() == 3


def test_anatomical_acquisition_can_be_prepared_without_a_fitting_protocol(desktop_window, series):
    from easyqmr.core.acquisition import Acquisition

    window = desktop_window
    window.set_acquisition(Acquisition(series.data[..., 0], series.affine), "Anatomy")
    assert window.workspace.series is None
    assert window.view.source_view._source is not None
    assert window.view.segmentation_panel.apply_button.isEnabled()
    window.project_actions.rectangle(0, 0, 1, 1)
    assert np.count_nonzero(window.workspace.mask) == 4 * series.shape[2]
    window.view.workspace_tabs.setCurrentIndex(1)
    window.view.confirm_sequence.setChecked(True)
    assert not window.view.run_button.isEnabled()
