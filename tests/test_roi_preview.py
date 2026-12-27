import os

import numpy as np
import pytest

from easyqmr.application.project import ObjectKind
from easyqmr.io.project import load_project, save_project


@pytest.mark.parametrize("axis", [None, 0, 1, 2])
def test_threshold_preview_matches_saved_scope_and_does_not_publish_objects(
    desktop_window, series, axis, monkeypatch
):
    window = desktop_window
    window.set_series(series, "Input")
    panel = window.view.segmentation_panel
    panel.effect_buttons["threshold"].click()
    assert panel.region_scope.currentText() == "All slices"
    if axis is not None:
        panel.region_scope.setCurrentIndex(panel.region_scope.findData(axis))
    panel.threshold_lower.setValue(400)
    panel.threshold_upper.setValue(1200)
    assert window.workspace.project.items(ObjectKind.SEGMENTATION) == []
    index = None if axis is None else window.cursor_ijk[axis]
    previews = [
        window.project_actions.preview_for_plane(a, window.cursor_ijk[a], 0) for a in range(3)
    ]
    expected = np.zeros(series.shape, dtype=bool)
    selection = [slice(None)] * 3
    if axis is not None:
        selection[axis] = index
    signal = series.data[tuple(selection) + (0,)]
    expected[tuple(selection)] = (signal >= 400) & (signal <= 1200)
    for a, preview in enumerate(previews):
        np.testing.assert_array_equal(preview, np.take(expected, window.cursor_ijk[a], axis=a))
    assert window.view.source_view._preview_fill is not None
    panel.apply_button.click()
    np.testing.assert_array_equal(window.workspace.mask, expected)
    node = window.workspace.project.get(window.workspace.mask_id)
    assert node.payload.plane_axis == axis
    assert node.payload.slice_index == index
    assert window.view.source_view._preview_actor is None
    assert window.view.source_view._mask_actor is not None
    np.testing.assert_array_equal(series.data, window.workspace.acquisition.data)
    if axis is None:
        errors = []
        monkeypatch.setattr(window, "_show_error", errors.append)
        panel.threshold_lower.setValue(1300)
        panel.apply_button.click()
        assert "ordered" in errors[0]
        assert len(window.workspace.project.items(ObjectKind.SEGMENTATION)) == 1


def test_threshold_slider_drags_both_bounds_and_updates_the_preview(desktop_window, qt_app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from easyqmr.core.acquisition import Acquisition

    window = desktop_window
    window.resize(window.minimumSize())
    window.show()
    volume = np.arange(-12, 12, dtype=float).reshape(4, 3, 2)
    window.set_acquisition(Acquisition(volume, np.eye(4)), "Signed image")
    panel = window.view.segmentation_panel
    window.view.preparation_tabs.setCurrentWidget(panel)
    panel.threshold_lower.setValue(-12)
    panel.threshold_upper.setValue(11)
    qt_app.processEvents()
    slider = panel.threshold_slider
    left = slider.INSET
    width = slider.width() - 2 * left
    y = slider.height() // 2
    button = Qt.MouseButton.LeftButton

    def drag(start, end):
        QTest.mousePress(slider, button, pos=QPoint(start, y))
        QTest.mouseMove(slider, QPoint(end, y))
        QTest.mouseRelease(slider, button, pos=QPoint(end, y))

    drag(left, left + width // 4)
    assert -7 < panel.threshold_lower.value() < -6
    assert panel.threshold_upper.value() == 11
    drag(left + width, left + width * 3 // 4)
    assert 5 < panel.threshold_upper.value() < 6
    lower, upper = panel.threshold_lower.value(), panel.threshold_upper.value()
    expected = (volume >= lower) & (volume <= upper)
    axis, index = 2, window.cursor_ijk[2]
    np.testing.assert_array_equal(
        window.project_actions.preview_for_plane(axis, index, 0), expected[:, :, index]
    )
    assert window.workspace.mask is None

    drag(left + width // 4, left + width)
    assert panel.threshold_lower.value() == panel.threshold_upper.value() == upper
    drag(left + width * 3 // 4, left + width)
    assert panel.threshold_lower.value() == upper
    assert panel.threshold_upper.value() == 11


def test_threshold_slider_tracks_selected_observation_and_handles_constant_data(desktop_window):
    from easyqmr.core.acquisition import Acquisition

    volume = np.arange(8, dtype=float).reshape(2, 2, 2)
    data = np.stack((volume, volume - 20, np.ones_like(volume)), axis=-1)
    data[0, 0, 0, 1] = np.nan
    window = desktop_window
    window.set_acquisition(Acquisition(data, np.eye(4)), "Observations")
    panel = window.view.segmentation_panel
    slider = panel.threshold_slider
    assert (slider.minimum, slider.maximum) == (0, 7)
    window.view.echo_combo.setCurrentIndex(1)
    assert (slider.minimum, slider.maximum) == (-19, -13)
    window.view.echo_combo.setCurrentIndex(2)
    assert not slider.isEnabled()
    assert panel.threshold_lower.isEnabled()
    assert panel.threshold_upper.isEnabled()
    window.view.echo_combo.setCurrentIndex(0)
    assert slider.isEnabled()


def test_dynamic_preview_can_be_hidden_cancelled_or_changed_without_modifying_saved_mask(
    desktop_window, series
):
    window = desktop_window
    window.set_series(series, "Input")
    window.project_actions.rectangle(0, 0, 1, 1)
    node = window.workspace.project.get(window.workspace.mask_id)
    original = node.payload.mask.copy()
    viewer = window.view.source_view
    assert viewer._mask_actor is not None
    panel = window.view.segmentation_panel
    panel.effect_buttons["threshold"].click()
    panel.threshold_lower.setValue(100)
    panel.threshold_upper.setValue(1100)
    before = window.project_actions.preview_for_plane(2, window.cursor_ijk[2], 0).copy()
    assert viewer._mask_actor is None and viewer._preview_actor is not None
    panel.threshold_lower.setValue(1100)
    after = window.project_actions.preview_for_plane(2, window.cursor_ijk[2], 0)
    assert before.any() and not after.any()
    assert viewer._mask_actor is None and viewer._preview_actor is None
    panel.threshold_lower.setValue(100)
    panel.preview_toggle.setChecked(False)
    assert viewer._preview_actor is None and viewer._mask_actor is None
    panel.preview_toggle.setChecked(True)
    assert viewer._preview_actor is not None and viewer._mask_actor is None
    panel.cancel_button.click()
    assert viewer._preview_actor is None and viewer._mask_actor is None
    assert window.workspace.project.get(node.id).revision == 1
    np.testing.assert_array_equal(window.workspace.mask, original)
    assert len(window.workspace.project.items(ObjectKind.SEGMENTATION)) == 1


def test_saved_mask_visibility_follows_the_mask_list(desktop_window, series, qt_app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    window = desktop_window
    window.show()
    window.set_series(series, "Input", mask=np.ones(series.shape, dtype=bool))
    project = window.workspace.project
    original = project.get(window.workspace.mask_id)
    window.project_actions.dirty = False
    view = window.view
    panel = view.segmentation_panel
    browser = view.prepared_browser
    viewer = view.source_view
    left = Qt.MouseButton.LeftButton
    qt_app.processEvents()
    QTest.mouseClick(view.orientation_label, left, pos=view.orientation_label.rect().center())
    assert browser.selectedItems() == []
    assert viewer._mask_actor is None
    assert window.workspace.mask_id == original.id
    assert project.get(original.id) is original
    assert not window.project_actions.dirty

    original_item = browser.topLevelItem(0).child(0)
    original_row = browser.visualItemRect(original_item).center()
    QTest.mouseClick(browser.viewport(), left, pos=original_row)
    assert browser.selectedItems() == [original_item]
    assert viewer._mask_actor is not None
    empty_space = QPoint(12, browser.viewport().height() - 2)
    assert browser.itemAt(empty_space) is None
    QTest.mouseClick(browser.viewport(), left, pos=empty_space)
    assert browser.selectedItems() == [] and viewer._mask_actor is None
    view.workspace_tabs.setCurrentIndex(1)
    assert window.workspace.mask_id == original.id
    view.workspace_tabs.setCurrentIndex(0)
    assert browser.selectedItems() == [] and viewer._mask_actor is None

    view.preparation_tabs.setCurrentWidget(panel)
    QTest.mouseClick(browser.viewport(), left, pos=original_row)
    panel.effect_buttons["threshold"].click()
    assert browser.selectedItems() == [] and viewer._mask_actor is None
    panel.threshold_lower.setValue(100)
    panel.threshold_upper.setValue(1100)
    panel.cancel_button.click()
    assert viewer._mask_actor is None and viewer._preview_actor is None

    panel.apply_button.click()
    assert project.get(original.id) is original
    assert len(project.items(ObjectKind.SEGMENTATION)) == 2
    assert window.workspace.mask_id != original.id
    assert viewer._mask_actor is not None and viewer._preview_actor is None
    assert browser.object_ids() == [window.workspace.mask_id]

    browser.setCurrentItem(browser.topLevelItem(0).child(0))
    assert window.workspace.mask_id == original.id
    assert browser.object_ids() == [original.id]
    assert viewer._mask_actor is not None and viewer._preview_actor is None


@pytest.mark.parametrize("all_slices", [False, True])
@pytest.mark.parametrize(
    ("tool", "points", "area"),
    [
        ("rectangle", ((0, 0), (2, 1)), 6),
        ("circle", ((1, 0), (2, 0)), 3),
        ("freehand", ((0, 0), (2, 0), (0, 1)), 4),
    ],
)
def test_drawing_previews_then_saves_only_on_release(
    desktop_window, series, all_slices, tool, points, area
):
    window = desktop_window
    window.set_series(series, "Input")
    panel = window.view.segmentation_panel
    panel.effect_buttons[tool].click()
    if not all_slices:
        panel.region_scope.setCurrentIndex(panel.region_scope.findData(1))
        window.view.source_view.roi_preview.emit(tool, points)
        assert window.project_actions.roi_draft is None
        window.view.source_view.roi_selected.emit(tool, points)
        assert window.workspace.mask is None
    viewer = window.view.plane_j_view
    viewer.roi_preview.emit(tool, points)
    assert window.workspace.project.items(ObjectKind.SEGMENTATION) == []
    assert viewer._preview_actor is not None
    previews = [
        window.project_actions.preview_for_plane(axis, window.cursor_ijk[axis], 0).copy()
        for axis in range(3)
    ]
    viewer.roi_selected.emit(tool, points)
    viewer.roi_finished.emit()
    node = window.workspace.project.get(window.workspace.mask_id)
    assert node.payload.plane_axis == 1
    assert node.payload.slice_index == (None if all_slices else window.cursor_ijk[1])
    assert node.payload.mask.sum() == area * (series.shape[1] if all_slices else 1)
    for axis, preview in enumerate(previews):
        np.testing.assert_array_equal(
            np.take(node.payload.mask, window.cursor_ijk[axis], axis=axis), preview
        )
    assert viewer._preview_actor is None
    assert "slice" in window.view.output_browser.currentItem().text(0)


def test_circle_mouse_drag_uses_the_press_as_center(desktop_window, series, qt_app, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    window = desktop_window
    window.show()
    window.set_series(series, "Input")
    window.view.segmentation_panel.effect_buttons["circle"].click()
    qt_app.processEvents()
    viewer = window.view.source_view
    monkeypatch.setattr(viewer, "screen_index", lambda x, y: (int(x) // 10, int(y) // 10))
    left = Qt.MouseButton.LeftButton
    QTest.mousePress(viewer.canvas, left, pos=QPoint(10, 10))
    QTest.mouseMove(viewer.canvas, QPoint(20, 10))
    assert viewer._preview_actor is not None
    assert window.workspace.mask is None
    QTest.mouseRelease(viewer.canvas, left, pos=QPoint(20, 10))
    expected = np.zeros(series.shape, dtype=bool)
    expected[:3, 1, :] = True
    np.testing.assert_array_equal(window.workspace.mask, expected)
    assert viewer._preview_actor is None


def test_freehand_mouse_trace_closes_and_fills_the_contour(desktop_window, qt_app, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from easyqmr.core.acquisition import Acquisition

    window = desktop_window
    window.show()
    window.set_acquisition(Acquisition(np.ones((8, 8, 2)), np.eye(4)), "Input")
    window.view.segmentation_panel.effect_buttons["freehand"].click()
    qt_app.processEvents()
    viewer = window.view.source_view
    monkeypatch.setattr(viewer, "screen_index", lambda x, y: (int(x) // 10, int(y) // 10))
    left = Qt.MouseButton.LeftButton
    start = QPoint(10, 10)
    QTest.mousePress(viewer.canvas, left, pos=start)
    QTest.mouseMove(viewer.canvas, QPoint(50, 10))
    assert viewer._preview_actor is not None
    QTest.mouseRelease(viewer.canvas, left, pos=QPoint(50, 10))
    assert window.workspace.mask is None

    QTest.mousePress(viewer.canvas, left, pos=start)
    for x, y in ((5, 1), (5, 5), (3, 5), (3, 3), (1, 3)):
        QTest.mouseMove(viewer.canvas, QPoint(x * 10, y * 10))
    assert window.workspace.mask is None
    preview = window.project_actions.preview_for_plane(2, 1, 0).copy()
    QTest.mouseRelease(viewer.canvas, left, pos=QPoint(10, 30))
    expected = np.zeros((8, 8, 2), dtype=bool)
    expected[1:6, 1:4, :] = True
    expected[3:6, 4:6, :] = True
    np.testing.assert_array_equal(window.workspace.mask, expected)
    np.testing.assert_array_equal(preview, expected[:, :, 1])
    assert viewer._preview_actor is None
    assert not viewer.canvas.roi_points


def test_selecting_saved_roi_restores_its_dataset_plane_slice_and_observation(
    desktop_window, series, tmp_path
):
    from PySide6.QtCore import QItemSelectionModel, Qt
    from PySide6.QtWidgets import QTreeWidgetItemIterator

    window = desktop_window
    window.set_series(series, "Original dataset")
    original_id = window.workspace.dataset_id
    window._set_cursor((0, 0, 0))
    window.view.echo_combo.setCurrentIndex(3)
    scope = window.view.segmentation_panel.region_scope
    scope.setCurrentIndex(scope.findData(1))
    window.project_actions.rectangle(0, 0, 1, 1, axis=1)
    region_id = window.workspace.mask_id
    project = load_project(save_project(window.workspace.project, tmp_path / "slice.easyqmr"))
    scope.setCurrentIndex(0)
    window.project_actions.adopt(project)
    window.set_series(series, "Other dataset")
    browser = window.view.output_browser
    iterator = QTreeWidgetItemIterator(browser)
    while iterator.value():
        item = iterator.value()
        if item.data(0, Qt.ItemDataRole.UserRole) == region_id:
            browser.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
            browser.itemClicked.emit(item, 0)
            break
        iterator += 1
    assert window.workspace.dataset_id == original_id
    assert window.workspace.mask_id == region_id
    assert window.cursor_ijk == project.get(region_id).payload.focus_ijk
    assert window.view.echo_combo.currentIndex() == 3
    assert {
        viewer.plane_axis
        for viewer in (window.view.source_view, window.view.plane_i_view, window.view.plane_j_view)
    } == {0, 1, 2}
    assert window.workspace.mask[:, 0, :].any()
    assert not window.workspace.mask[:, 1:, :].any()
    assert scope.currentText() == "All slices"


@pytest.mark.parametrize("tool", ["rectangle", "circle", "freehand"])
def test_escape_cancels_an_in_progress_drawing_before_release(desktop_window, series, tool):
    from PySide6.QtCore import QPointF

    window = desktop_window
    window.set_series(series, "Input")
    window.view.segmentation_panel.effect_buttons[tool].click()
    viewer = window.view.source_view
    viewer.canvas.press_position = viewer.canvas.last_position = QPointF(10, 10)
    if tool == "freehand":
        viewer.canvas.roi_points.extend(((0, 0), (2, 1)))
    viewer.roi_preview.emit(tool, ((0, 0), (2, 1)))
    window.cancel_preview_shortcut.activated.emit()
    assert viewer.canvas.press_position is None
    assert not viewer.canvas.roi_points
    assert viewer.mode == "cursor"
    assert viewer._preview_actor is None
    assert window.workspace.project.items(ObjectKind.SEGMENTATION) == []


def test_scrolling_during_drag_discards_the_draft_instead_of_saving_on_another_slice(
    desktop_window, series
):
    from PySide6.QtCore import QPointF

    window = desktop_window
    window.set_series(series, "Input")
    window.view.segmentation_panel.effect_buttons["rectangle"].click()
    viewer = window.view.source_view
    viewer.canvas.press_position = viewer.canvas.last_position = QPointF(10, 10)
    viewer.roi_preview.emit("rectangle", ((0, 0), (2, 1)))
    window.step_plane(2, -1)
    assert window.project_actions.roi_draft is None
    assert viewer.canvas.press_position is None
    assert viewer._preview_actor is None
    assert window.workspace.project.items(ObjectKind.SEGMENTATION) == []


@pytest.mark.skipif(os.environ.get("EASYQMR_RENDER_TESTS") != "1", reason="Requires OpenGL")
@pytest.mark.parametrize("tool", ["rectangle", "circle", "freehand"])
def test_actual_mouse_drag_renders_a_preview_and_saves_the_same_voxels(
    desktop_window, series, qt_app, tool
):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

    window = desktop_window
    window.show()
    window.set_series(series, "Input")
    panel = window.view.segmentation_panel
    panel.effect_buttons[tool].click()
    qt_app.processEvents()
    viewer = window.view.source_view
    viewer.canvas.render_scene()
    z = window.cursor_ijk[2]

    def position(x, y):
        viewer.renderer.SetWorldPoint(*(series.affine @ [x, y, z, 1]))
        viewer.renderer.WorldToDisplay()
        sx, sy, _ = viewer.renderer.GetDisplayPoint()
        width, height = viewer.canvas.GetRenderWindow().GetSize()
        return QPointF(
            sx * viewer.canvas.width() / width,
            viewer.canvas.height() - 1 - sy * viewer.canvas.height() / height,
        )

    def pixels():
        viewer.canvas.render_scene()
        capture = vtkWindowToImageFilter()
        capture.SetInput(viewer.canvas.GetRenderWindow())
        capture.ReadFrontBufferOff()
        capture.Update()
        return vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).copy()

    before = pixels()
    # Keep picks inside their voxels rather than exactly on an image boundary.
    expected = np.zeros(series.shape, dtype=bool)
    if tool == "rectangle":
        points = ((1.1, 0.2), (2.1, 1.1))
        expected[1:3, :2, :] = True
    elif tool == "circle":
        points = ((1.1, 1.1), (2.1, 1.1))
        expected[:3, 1, :] = True
    else:
        points = ((0.1, 0.2), (2.1, 0.2), (2.1, 1.2), (1.1, 1.2), (1.1, 1.8), (0.1, 1.8))
        expected[:3, :2, :] = True
        expected[:2, 2, :] = True
    start, *moves = [position(x, y) for x, y in points]
    QApplication.sendEvent(
        viewer.canvas,
        QMouseEvent(
            QEvent.Type.MouseButtonPress,
            start,
            start,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        ),
    )
    for end in moves:
        QApplication.sendEvent(
            viewer.canvas,
            QMouseEvent(
                QEvent.Type.MouseMove,
                end,
                end,
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            ),
        )
    assert viewer._preview_actor is not None
    assert window.workspace.project.items(ObjectKind.SEGMENTATION) == []
    assert np.any(pixels() != before)
    QApplication.sendEvent(
        viewer.canvas,
        QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            end,
            end,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        ),
    )
    np.testing.assert_array_equal(window.workspace.mask, expected)
    assert viewer._preview_actor is None
    assert viewer._mask_fill is not None
