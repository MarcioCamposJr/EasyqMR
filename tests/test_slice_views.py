import os

import numpy as np
import pytest

from easyqmr.application.analysis import analyze


def test_default_layout_has_three_source_planes_and_no_demo_header_or_slider(
    desktop_window, series
):
    from PySide6.QtWidgets import QAbstractButton, QFrame, QSlider

    window = desktop_window
    window.set_series(series, "Input")
    view = window.view
    assert [view.layout_combo.itemText(i) for i in range(view.layout_combo.count())] == [
        "Three slices",
        "Side by side",
    ]
    assert view.layout_combo.currentIndex() == 0
    assert not view.map_view.isVisibleTo(view.image_splitter)
    for viewer in (view.source_view, view.plane_j_view, view.plane_i_view):
        assert viewer.isVisibleTo(view.image_splitter)
        assert viewer.renderer.GetBackground() == (0, 0, 0)
        assert viewer._source is not None
    assert not view.findChildren(QSlider)
    assert not view.findChild(QFrame, "header")
    assert not any(
        button.text() in ("Demo", "Export…") for button in view.findChildren(QAbstractButton)
    )
    assert not hasattr(window, "open_demo")


def test_desktop_entry_point_opens_maximized(desktop_window, qt_app, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from easyqmr.main import main

    monkeypatch.setattr("easyqmr.ui.window.MainWindow", lambda: desktop_window)
    monkeypatch.setattr(QApplication, "exec", lambda *args: 0)
    assert main() == 0
    assert desktop_window.isMaximized()


def test_plane_selector_scroll_and_picking_share_the_same_voxel(desktop_window, series):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    window = desktop_window
    window.set_series(series, "Input")
    window.select_voxel(1, 1)
    viewer = window.view.source_view
    viewer.plane_combo.setCurrentIndex(viewer.plane_combo.findData(0))
    event = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(viewer.canvas, event)
    assert window.cursor_ijk == (2, 1, 1)
    np.testing.assert_array_equal(viewer._source, series.data[2, :, :, 0])
    viewer.voxel_clicked.emit(2, 0)
    assert window.cursor_ijk == (2, 2, 0)
    np.testing.assert_array_equal(window.view.decay_view._point_data[1], series.data[2, 2, 0])
    world = (series.affine @ [2, 2, 0, 1])[:3]
    assert viewer.world_index(world) == (2, 0)
    assert window.view.plane_j_view.world_index(world) == (2, 0)
    np.testing.assert_array_equal(series.data, window.workspace.acquisition.data)


def test_side_by_side_uses_source_images_until_a_result_is_selected(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input")
    view = window.view
    view.workspace_tabs.setCurrentIndex(1)
    view.layout_combo.setCurrentIndex(1)
    assert view.source_view.isVisibleTo(view.image_splitter)
    assert view.plane_j_view.isVisibleTo(view.image_splitter)
    assert not view.map_view.isVisibleTo(view.image_splitter)
    assert not view.plane_i_view.isVisibleTo(view.image_splitter)
    window._analysis_ready(analyze(series))
    view.workspace_tabs.setCurrentIndex(1)
    assert view.layout_combo.currentIndex() == 1
    assert view.map_view.isVisibleTo(view.image_splitter)
    assert not view.plane_j_view.isVisibleTo(view.image_splitter)
    view.map_view.plane_combo.setCurrentIndex(view.map_view.plane_combo.findData(1))
    np.testing.assert_array_equal(
        view.map_view._source, window.workspace.analysis.result.t2_ms[:, window.cursor_ijk[1], :]
    )
    camera = view.map_view.camera_state()
    view.source_view.zoom(0.8)
    assert view.map_view.camera_state() == camera
    view.workspace_tabs.setCurrentIndex(0)
    assert not view.map_view.isVisibleTo(view.image_splitter)
    assert view.plane_j_view.isVisibleTo(view.image_splitter)


def test_double_click_focus_restores_three_planes(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input")
    view = window.view
    view.plane_j_view.maximize_requested.emit(view.plane_j_view)
    assert not view.source_view.isVisibleTo(view.image_splitter)
    assert view.plane_j_view.isVisibleTo(view.image_splitter)
    assert not view.plane_i_view.isVisibleTo(view.image_splitter)
    view.plane_j_view.maximize_requested.emit(view.plane_j_view)
    assert view.source_view.isVisibleTo(view.image_splitter)
    assert view.plane_i_view.isVisibleTo(view.image_splitter)


def test_analysis_always_opens_side_by_side(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input")
    window._analysis_ready(analyze(series))
    view = window.view

    for layout in (0, 1):
        view.workspace_tabs.setCurrentIndex(1)
        view.layout_combo.setCurrentIndex(layout)
        if layout == 1:
            view.source_view.maximize_requested.emit(view.source_view)
            assert not view.map_view.isVisibleTo(view.image_splitter)

        view.workspace_tabs.setCurrentIndex(2)
        assert view.layout_combo.currentText() == "Side by side"
        assert view.source_view.isVisibleTo(view.image_splitter)
        assert view.map_view.isVisibleTo(view.image_splitter)
        assert not view.plane_i_view.isVisibleTo(view.image_splitter)
        assert not view.plane_j_view.isVisibleTo(view.image_splitter)


def test_preparation_always_uses_three_slices_without_layout_selector(desktop_window, series):
    window = desktop_window
    window.set_series(series, "Input")
    view = window.view
    assert view.layout_combo.isHidden()
    view.workspace_tabs.setCurrentIndex(1)
    assert not view.layout_combo.isHidden()
    view.layout_combo.setCurrentIndex(1)
    assert not view.plane_i_view.isVisibleTo(view.image_splitter)
    view.workspace_tabs.setCurrentIndex(0)
    assert view.layout_combo.isHidden()
    assert view.plane_i_view.isVisibleTo(view.image_splitter)
    assert view.plane_j_view.isVisibleTo(view.image_splitter)
    assert not view.map_view.isVisibleTo(view.image_splitter)
    view.workspace_tabs.setCurrentIndex(1)
    assert view.layout_combo.currentIndex() == 1
    assert not view.plane_i_view.isVisibleTo(view.image_splitter)


def test_workspace_tabs_fill_width_equally_and_image_tools_have_tooltips(
    desktop_window, series, qt_app
):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QToolButton

    window = desktop_window
    window.show()
    window.set_series(series, "Input")
    view = window.view
    for width, height in [(1380, 920), (1180, 800)]:
        window.resize(width, height)
        qt_app.processEvents()
        rectangles = [view.workspace_tabs.tabRect(i) for i in range(3)]
        assert (
            max(rect.width() for rect in rectangles) - min(rect.width() for rect in rectangles) <= 1
        )
        assert rectangles[0].left() == 0
        assert abs(rectangles[-1].right() + 1 - view.workspace_tabs.width()) <= 1
    for button in [*view.tool_buttons.values(), view.reset_button, view.levels_button]:
        assert isinstance(button, QToolButton)
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
        assert not button.text()
        assert not button.icon().isNull()
        assert button.toolTip()
        assert button.accessibleName()
    view.tool_buttons["pan"].click()
    assert view.source_view.mode == "pan"
    view.tool_buttons["cursor"].click()
    assert view.source_view.mode == "cursor"


@pytest.mark.skipif(os.environ.get("EASYQMR_RENDER_TESTS") != "1", reason="Requires OpenGL")
def test_auto_fit_keeps_oblique_image_corners_in_view_when_resized(desktop_window, series, qt_app):
    from dataclasses import replace

    affine = np.array([[0, -3, 0.2, 10], [2, 0.3, 0, -20], [0, 0.4, 4, 8], [0, 0, 0, 1.0]])
    window = desktop_window
    window.show()
    window.set_series(replace(series, affine=affine), "Oblique input")
    for width, height in [(1380, 920), (1180, 800)]:
        window.resize(width, height)
        qt_app.processEvents()
        for viewer in (window.view.source_view, window.view.plane_j_view, window.view.plane_i_view):
            viewer.canvas.render_scene()
            screen_width, screen_height = viewer.canvas.GetRenderWindow().GetSize()
            for i in (-0.5, viewer._source.shape[0] - 0.5):
                for j in (-0.5, viewer._source.shape[1] - 0.5):
                    point = viewer._affine @ [i, j, 0, 1]
                    viewer.renderer.SetWorldPoint(*point)
                    viewer.renderer.WorldToDisplay()
                    x, y, _ = viewer.renderer.GetDisplayPoint()
                    assert 0 <= x <= screen_width
                    assert 0 <= y <= screen_height
    window.view.source_view.zoom(0.8)
    scale = window.view.source_view.camera_state()["scale"]
    window.resize(1380, 920)
    qt_app.processEvents()
    assert window.view.source_view.camera_state()["scale"] == scale
