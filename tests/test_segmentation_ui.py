import numpy as np
from qt_helpers import wait_task


def test_research_notice_is_in_about_after_view_menu(desktop_window, monkeypatch):
    from PySide6.QtWidgets import QLabel, QMessageBox

    window = desktop_window
    menus = window.menuBar().actions()
    assert [action.text() for action in menus] == ["File", "View", "Help"]
    notices = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda parent, title, text: notices.append(text)
    )
    menus[-1].menu().actions()[0].trigger()
    assert len(notices) == 1
    assert "Research software" in notices[0]
    assert "Clinical validation pending" in notices[0]
    labels = window.view.acquisition_dock.widget().findChildren(QLabel)
    assert all("Research software" not in label.text() for label in labels)


def test_preparation_import_buttons_open_the_existing_dialogs(desktop_window, qt_app, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QToolButton

    calls = []

    def open_file(parent, title, *args, **kwargs):
        calls.append(title)
        return "", ""

    def open_files(parent, title, *args, **kwargs):
        calls.append(title)
        return [], ""

    def open_folder(parent, title):
        calls.append(title)
        return ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", open_file)
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", open_files)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", open_folder)
    desktop_window.resize(desktop_window.minimumSize())
    desktop_window.show()
    qt_app.processEvents()
    actions = [
        desktop_window.open_project_action,
        desktop_window.import_dicom_action,
        desktop_window.import_nifti_action,
    ]
    buttons = desktop_window.view.import_panel.findChildren(QToolButton)
    assert [button.defaultAction() for button in buttons] == actions
    for button in buttons:
        assert button.isVisible()
        assert button.rect().width() >= button.fontMetrics().horizontalAdvance(button.text())
        button.click()
    assert calls == [
        "Open project",
        "Select a folder containing DICOM MR series",
        "Import NIfTI datasets",
    ]


def test_sidebar_pages_fit_without_scrolling_and_keep_selection(desktop_window, series, qt_app):
    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    window.set_series(series, "Source")
    project = window.workspace.project
    ids = [
        project.add_segmentation(
            window.workspace.dataset_id, np.ones(series.shape, dtype=bool), "Long mask " * 20
        ).id
        for _ in range(24)
    ]
    window.project_actions.refresh()
    qt_app.processEvents()
    browser = window.view.output_browser
    group = browser.topLevelItem(0)
    paged_height = browser.viewport().height()
    group.child(0).setSelected(True)
    seen = set()
    while True:
        assert browser.horizontalScrollBar().maximum() == browser.verticalScrollBar().maximum() == 0
        for index in range(group.childCount()):
            item = group.child(index)
            if not item.isHidden():
                assert browser.viewport().rect().contains(browser.visualItemRect(item))
                seen.add(index)
        if not browser.next_page.isEnabled():
            break
        browser.next_page.click()
        qt_app.processEvents()
    assert seen == set(range(len(ids)))
    assert browser.object_ids() == ids[:1]
    group.child(len(ids) - 1).setSelected(True)
    assert set(browser.object_ids()) == {ids[0], ids[-1]}
    browser.select_object(ids[0])
    assert browser.currentItem() is group.child(0)
    assert not browser.currentItem().isHidden()
    assert not browser.previous_page.isEnabled()
    group.setExpanded(False)
    qt_app.processEvents()
    content = browser.parentWidget()
    content.layout().activate()
    assert not browser.next_page.isVisible()
    assert browser.viewport().height() > paged_height


def test_effect_selection_apply_and_history_work_from_bottom_panel(desktop_window, series, qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QSignalSpy, QTest

    window = desktop_window
    window.show()
    window.set_series(series, "Source")
    view = window.view
    segmentation, refinement = view.segmentation_panel, view.refinement_panel
    view.preparation_tabs.setCurrentWidget(refinement)
    history = refinement.segment_header.history_buttons
    assert not refinement.effect_buttons["dilate"].isEnabled()
    assert not history["undo"].isEnabled()
    assert not refinement.apply_button.isEnabled()
    view.preparation_tabs.setCurrentWidget(segmentation)
    segmentation.effect_buttons["rectangle"].click()
    assert segmentation.current_effect == "rectangle"
    segmentation.region_scope.setCurrentIndex(segmentation.region_scope.findData(2))
    assert window.view.source_view.mode == "rectangle"
    assert not window.view.tool_buttons["cursor"].isChecked()
    window.view.source_view.roi_selected.emit("rectangle", ((1, 1), (1, 1)))
    mask_id = window.workspace.mask_id
    original = window.workspace.mask.copy()
    assert np.count_nonzero(original) == 1
    assert not segmentation.effect_buttons["rectangle"].isChecked()
    view.preparation_tabs.setCurrentWidget(refinement)
    refinement.effect_buttons["dilate"].click()
    assert window.workspace.project.get(mask_id).revision == 1
    assert refinement.apply_button.text() == "Apply to segment"
    refinement.apply_button.click()
    expanded = window.workspace.mask.copy()
    assert np.count_nonzero(expanded) > 1
    assert history["undo"].isEnabled()
    window.activateWindow()
    qt_app.processEvents()
    undo_clicked = QSignalSpy(history["undo"].clicked)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert undo_clicked.count() or undo_clicked.wait(1000)
    np.testing.assert_array_equal(window.workspace.mask, original)
    assert history["redo"].isEnabled()
    history["redo"].click()
    np.testing.assert_array_equal(window.workspace.mask, expanded)
    np.testing.assert_array_equal(series.data, window.workspace.acquisition.data)
    assert all(not button.icon().isNull() for button in refinement.effect_buttons.values())


def test_refinement_keeps_only_the_largest_region(desktop_window, series):
    window = desktop_window
    mask = np.zeros(series.shape, dtype=bool)
    mask[0, :2, 0] = True
    mask[-1, -1, -1] = True
    window.set_series(series, "Source", mask=mask)
    view = window.view
    panel = view.refinement_panel
    view.preparation_tabs.setCurrentWidget(panel)
    panel.effect_buttons["largest region"].click()
    assert np.count_nonzero(window.workspace.mask) == 3
    panel.apply_button.click()
    mask[-1, -1, -1] = False
    np.testing.assert_array_equal(window.workspace.mask, mask)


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
