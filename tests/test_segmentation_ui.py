import numpy as np

from easyqmr.application.project import ObjectKind


def test_preparation_has_data_on_left_and_segmentation_below(desktop_window, series, qt_app):
    from PySide6.QtCore import Qt

    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    window.set_series(series, "Source")
    qt_app.processEvents()
    view = window.view
    assert view.inspection_dock.windowTitle() == "Preparation tools"
    assert view.inspection_dock.allowedAreas() == Qt.DockWidgetArea.BottomDockWidgetArea
    assert view.inspection_stack.currentWidget() is view.preparation_tabs
    tabs = view.preparation_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Processing",
        "Segmentation",
        "Refinement",
    ]
    assert view.preparation_tabs.currentWidget() is view.processing_panel
    assert view.acquisition_details.isVisible()
    assert view.source_label.parentWidget() is view.acquisition_details
    model_index = view.inspection_tabs.indexOf(view.parameter_panel)
    assert view.inspection_tabs.tabText(model_index) == "Model"
    assert not view.inspection_tabs.isTabVisible(model_index)
    assert not view.clear_mask_button.isVisible()
    content = view.acquisition_dock.widget()
    assert content.rect().contains(view.acquisition_details.geometry())
    assert view.input_dock.size() == view.output_dock.size()
    assert not view.import_panel.isHidden()
    assert not view.inputs_heading.isHidden()
    layout = view.import_panel.parentWidget().layout()
    assert layout.indexOf(view.import_panel) < layout.indexOf(view.inputs_heading)
    assert layout.indexOf(view.inputs_heading) < layout.indexOf(view.input_browser)
    left = Qt.DockWidgetArea.LeftDockWidgetArea
    right = Qt.DockWidgetArea.RightDockWidgetArea
    prepared = view.output_dock
    prepared_title = prepared.windowTitle()
    prepared_width = prepared.width()
    assert window.dockWidgetArea(prepared) == right
    view.workspace_tabs.setCurrentIndex(1)
    qt_app.processEvents()
    assert view.input_dock is prepared
    assert view.input_browser.parentWidget() is prepared.widget()
    assert view.input_dock.size() == view.output_dock.size()
    assert window.dockWidgetArea(prepared) == left
    assert prepared.windowTitle() == prepared_title
    assert prepared.width() == prepared_width
    assert view.inspection_stack.currentWidget() is view.inspection_tabs
    assert view.inspection_dock.windowTitle() == "Quantitative inspection"
    assert not view.acquisition_details.isVisible()
    assert view.clear_mask_button.isVisible()
    assert view.inspection_tabs.currentWidget() is view.parameter_panel
    assert not view.import_panel.isVisible()
    assert not view.inputs_heading.isVisible()
    assert view.input_browser.isVisible()
    maps = view.output_dock
    maps_title = maps.windowTitle()
    maps_width = maps.width()
    assert window.dockWidgetArea(maps) == right
    view.workspace_tabs.setCurrentIndex(2)
    qt_app.processEvents()
    assert view.input_dock is maps
    assert view.input_browser.parentWidget() is maps.widget()
    assert view.input_dock.size() == view.output_dock.size()
    assert window.dockWidgetArea(maps) == left
    assert maps.windowTitle() == maps_title
    assert maps.width() == maps_width
    assert prepared.isHidden()
    assert not prepared.toggleViewAction().isVisible()
    assert maps.toggleViewAction().isVisible()
    assert not view.acquisition_details.isVisible()
    assert not view.clear_mask_button.isVisible()
    assert not view.inspection_tabs.isTabVisible(model_index)
    assert view.inspection_tabs.currentWidget() is view.reference_tab
    assert view.reference_browser.isVisible()
    assert view.analyze_button.isVisible()
    view.workspace_tabs.setCurrentIndex(0)
    assert view.inspection_stack.currentWidget() is view.preparation_tabs
    assert view.acquisition_details.isVisible()
    assert view.import_panel.isVisible()
    assert view.output_dock is prepared
    assert window.dockWidgetArea(prepared) == right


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


def test_sidebar_colors_surround_panels_on_both_sides(desktop_window, qt_app):
    window = desktop_window
    window.show()
    view = window.view
    colors = ("#90aac5", "#a4c4ae", "#b9a6d1", "#c9af97")
    for stage in range(view.workspace_tabs.count()):
        view.workspace_tabs.setCurrentIndex(stage)
        qt_app.processEvents()
        docks = (view.input_dock, view.output_dock)
        for dock, color in zip(docks, colors[stage : stage + 2], strict=True):
            image = dock.grab().toImage()
            width, height = image.width(), image.height()
            # Fractional display scaling can blend the outermost pixel.
            for inset in range(1, int(3 * image.devicePixelRatio())):
                edges = (
                    (width // 2, inset),
                    (width // 2, height - 1 - inset),
                    (inset, height // 2),
                    (width - 1 - inset, height // 2),
                )
                assert all(image.pixelColor(x, y).name() == color for x, y in edges)


def test_preparation_import_buttons_open_the_existing_dialogs(desktop_window, qt_app, monkeypatch):
    from PySide6.QtCore import Qt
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
    assert [button.x() for button in buttons] == sorted({button.x() for button in buttons})
    assert len({button.y() for button in buttons}) == 1
    widths = [button.width() for button in buttons]
    assert max(widths) - min(widths) <= 1
    assert len({button.icon().cacheKey() for button in buttons}) == 3
    for button in buttons:
        assert button.isVisible()
        assert button.minimumHeight() >= 44
        assert not button.icon().isNull()
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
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
    assert browser.geometry().bottom() == (
        content.contentsRect().bottom() - content.layout().contentsMargins().bottom()
    )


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


def test_threshold_options_create_a_new_segment_and_report_invalid_range(
    desktop_window, series, monkeypatch
):
    window = desktop_window
    window.set_series(series, "Source")
    panel = window.view.segmentation_panel
    panel.effect_buttons["threshold"].click()
    assert panel.region_scope.currentText() == "All slices"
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
