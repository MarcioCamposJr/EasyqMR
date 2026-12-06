import numpy as np

from easyqmr.application.project import ObjectKind


def test_preparation_has_data_on_left_and_segmentation_below(desktop_window, series):
    from PySide6.QtWidgets import QAbstractButton

    window = desktop_window
    window.set_series(series, "Source")
    view = window.view
    assert view.inspection_dock.windowTitle() == "Preparation tools"
    assert view.inspection_stack.currentWidget() is view.preparation_tabs
    assert [view.preparation_tabs.tabText(i) for i in range(2)] == ["Processing", "Segmentation"]
    assert view.preparation_tabs.currentWidget() is view.processing_panel
    assert view.acquisition_tabs.currentIndex() == 0
    assert view.acquisition_tabs.isTabVisible(0)
    assert not view.acquisition_tabs.isTabVisible(1)
    assert not view.acquisition_tabs.isTabVisible(2)
    assert not any(
        button.text().startswith(("Import", "Open"))
        for button in view.acquisition_dock.findChildren(QAbstractButton)
    )
    window.view.workspace_tabs.setCurrentIndex(1)
    assert view.inspection_stack.currentWidget() is view.inspection_tabs
    assert view.inspection_dock.windowTitle() == "Quantitative inspection"
    assert view.acquisition_tabs.isTabVisible(2)
    window.view.workspace_tabs.setCurrentIndex(0)
    assert view.inspection_stack.currentWidget() is view.preparation_tabs
    assert view.acquisition_tabs.currentIndex() == 0


def test_effect_selection_apply_and_history_work_from_bottom_panel(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Source")
    panel = window.view.segmentation_panel
    assert not panel.effect_buttons["dilate"].isEnabled()
    assert not panel.history_buttons["undo"].isEnabled()
    panel.effect_buttons["rectangle"].click()
    assert panel.current_effect == "rectangle"
    assert window.view.source_view.mode == "rectangle"
    assert not window.view.tool_buttons["cursor"].isChecked()
    window.view.source_view.rectangle_selected.emit(1, 1, 1, 1)
    mask_id = window.workspace.mask_id
    original = window.workspace.mask.copy()
    assert np.count_nonzero(original) == 1
    assert not panel.effect_buttons["rectangle"].isChecked()
    panel.effect_buttons["dilate"].click()
    assert window.workspace.project.get(mask_id).revision == 1
    assert panel.apply_button.text() == "Apply to segment"
    panel.apply_button.click()
    expanded = window.workspace.mask.copy()
    assert np.count_nonzero(expanded) > 1
    assert panel.history_buttons["undo"].isEnabled()
    panel.history_buttons["undo"].click()
    np.testing.assert_array_equal(window.workspace.mask, original)
    assert panel.history_buttons["redo"].isEnabled()
    panel.history_buttons["redo"].click()
    np.testing.assert_array_equal(window.workspace.mask, expanded)
    np.testing.assert_array_equal(series.data, window.workspace.acquisition.data)
    assert all(not button.icon().isNull() for button in panel.effect_buttons.values())


def test_threshold_options_create_a_new_segment_and_report_invalid_range(
    desktop_window, series, monkeypatch
):
    window = desktop_window
    window.set_series(series, "Source")
    panel = window.view.segmentation_panel
    panel.effect_buttons["threshold"].click()
    panel.region_scope.setCurrentIndex(1)
    panel.threshold_lower.setValue(400)
    panel.threshold_upper.setValue(900)
    panel.apply_button.click()
    expected = (series.data[..., 0] >= 400) & (series.data[..., 0] <= 900)
    np.testing.assert_array_equal(window.workspace.mask, expected)
    errors = []
    monkeypatch.setattr(window, "_show_error", errors.append)
    panel.threshold_lower.setValue(1000)
    panel.apply_button.click()
    assert "ordered" in errors[0]
    assert len(window.workspace.project.items(ObjectKind.SEGMENTATION)) == 1


def test_leaving_segmentation_cancels_rectangle_interaction(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Source")
    panel = window.view.segmentation_panel
    panel.effect_buttons["rectangle"].click()
    window.view.tool_buttons["pan"].click()
    assert panel.current_effect is None
    assert not panel.effect_buttons["rectangle"].isChecked()
    panel.effect_buttons["rectangle"].click()
    window.view.workspace_tabs.setCurrentIndex(1)
    assert window.view.source_view.mode == "cursor"
    assert window.view.tool_buttons["cursor"].isChecked()
    assert panel.current_effect is None


def test_file_menu_imports_nifti_and_segmentation(
    desktop_window, nifti_path, series, tmp_path, monkeypatch
):
    import nibabel as nib
    from PySide6.QtWidgets import QDialog, QFileDialog
    from test_workflows import wait_task

    from easyqmr.ui.acquisition_editor import AcquisitionEditor

    window = desktop_window
    menu = window.menuBar().actions()[0].menu()
    for action in (
        window.import_nifti_action,
        window.import_dicom_action,
        window.import_mask_action,
        window.import_map_action,
    ):
        assert action in menu.actions()
    assert not window.import_mask_action.isEnabled()
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **kw: ([str(nifti_path)], ""))

    def review(dialog):
        for row, te in zip(dialog.drafts[0], series.echo_times_ms, strict=True):
            row["EchoTime"] = float(te)
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AcquisitionEditor, "exec", review)
    window.import_nifti_action.trigger()
    wait_task(window)
    assert window.workspace.acquisition is not None
    assert window.import_mask_action.isEnabled()
    mask = np.ones(series.shape, dtype=np.uint8)
    path = tmp_path / "mask.nii.gz"
    image = nib.Nifti1Image(mask, series.affine)
    image.header.set_xyzt_units("mm")
    nib.save(image, path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(path), ""))
    window.import_mask_action.trigger()
    wait_task(window)
    assert window.workspace.mask.all()
    assert window.project_actions.dirty
