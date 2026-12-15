"""VTK acquisition-plane viewing with geometry-aware picking and native interactions."""

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)
from vtkmodules.vtkCommonCore import vtkLookupTable
from vtkmodules.vtkFiltersCore import vtkMarchingSquares
from vtkmodules.vtkFiltersSources import vtkLineSource
from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkCellPicker,
    vtkImageSlice,
    vtkImageSliceMapper,
    vtkPolyDataMapper,
    vtkRenderer,
)

from easyqmr.application.segmentation import DRAW_TOOLS
from easyqmr.ui.vtk_canvas import VTKCanvas
from easyqmr.ui.vtk_support import ACCENT, MUTED, image_data, lookup_table, matrix4x4


class ImageCanvas(VTKCanvas):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.last_position = None
        self.press_position = None
        self.roi_points = []

    def cancel_drag(self):
        self.last_position = self.press_position = None
        self.roi_points.clear()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.owner.fit_after_resize)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.owner.fit_after_resize)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.cancel_drag()
            self.last_position = self.press_position = event.position()
            if self.owner.mode in DRAW_TOOLS:
                self._draw_roi(event.position())
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if self.owner.mode in DRAW_TOOLS:
            self.mousePressEvent(event)
            return
        self.owner.maximize_requested.emit(self.owner)
        self.cancel_drag()
        event.accept()

    def mouseMoveEvent(self, event):
        if self.last_position is not None:
            delta = event.position() - self.last_position
            self.last_position = event.position()
            self.owner.drag(delta.x(), delta.y())
            if self.owner.mode in DRAW_TOOLS:
                self._draw_roi(event.position())
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.press_position is not None and self.owner.mode == "cursor":
            if (event.position() - self.press_position).manhattanLength() < 5:
                self.owner.pick(event.position().x(), event.position().y())
        elif self.press_position is not None and self.owner.mode in DRAW_TOOLS:
            self._draw_roi(event.position(), final=True)
            self.owner.roi_finished.emit()
        self.cancel_drag()
        event.accept()

    def _draw_roi(self, position, *, final=False):
        end = self.owner.screen_index(position.x(), position.y())
        if end is None:
            return
        tool = self.owner.mode
        if tool == "freehand":
            if not self.roi_points and position != self.press_position:
                return
            if not self.roi_points or end != self.roi_points[-1]:
                self.roi_points.append(end)
            elif not final:
                return
            points = tuple(self.roi_points)
        else:
            start = self.owner.screen_index(self.press_position.x(), self.press_position.y())
            if start is None:
                return
            points = (start, end)
        signal = self.owner.roi_selected if final else self.owner.roi_preview
        signal.emit(tool, points)

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.owner.zoom(np.exp(-steps * 0.15))
        else:
            self.owner.slice_step.emit(int(np.sign(steps)))
        event.accept()


class ImageViewer(QFrame):
    voxel_clicked = Signal(int, int)
    slice_step = Signal(int)
    camera_changed = Signal(object)
    roi_selected = Signal(str, object)
    roi_preview = Signal(str, object)
    roi_finished = Signal()
    maximize_requested = Signal(object)
    plane_changed = Signal()

    def __init__(self, title, *, axis=2):
        super().__init__()
        self.setObjectName("viewport")
        self.setMinimumSize(160, 140)
        self.mode = "cursor"
        self._auto_fit = True
        self._source = None
        self._key = None
        self._lut_key = None
        self._affine = None
        self._crosshairs = []
        self._mask_actor = None
        self._mask_fill = None
        self._preview_actor = self._preview_fill = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.title = QLabel(title)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title.setObjectName("viewportTitle")
        header = QHBoxLayout()
        header.setContentsMargins(4, 2, 4, 2)
        header.setSpacing(6)
        self.plane_combo = QComboBox()
        self.plane_combo.setObjectName("planeSelector")
        for name, value in [("Plane K", 2), ("Plane J", 1), ("Plane I", 0)]:
            self.plane_combo.addItem(name, value)
        self.plane_combo.setCurrentIndex(self.plane_combo.findData(axis))
        self.plane_combo.setToolTip(
            "Select an acquisition plane; it may be oblique. "
            "Scroll over the image to change slices. Images are not resampled."
        )
        self.plane_combo.setAccessibleName("Image plane")
        self.plane_combo.currentIndexChanged.connect(self.plane_changed)
        header.addWidget(self.plane_combo)
        header.addWidget(self.title, 1)
        self.slice_label = QLabel()
        self.slice_label.setObjectName("viewportSlice")
        header.addWidget(self.slice_label)
        layout.addLayout(header)
        self.stack = QStackedLayout()
        empty_page = QWidget()
        empty_layout = QVBoxLayout(empty_page)
        self.empty_label = QLabel("Import an image dataset from File")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setObjectName("muted")
        empty_layout.addWidget(self.empty_label)
        self.stack.addWidget(empty_page)
        self.canvas = ImageCanvas(self)
        self.stack.addWidget(self.canvas)
        layout.addLayout(self.stack, 1)
        self.scale_label = QLabel("Wheel: slices   ·   Ctrl + wheel: zoom")
        self.scale_label.setWordWrap(True)
        self.scale_label.setObjectName("scaleLabel")
        layout.addWidget(self.scale_label)
        self.renderer = vtkRenderer()
        self.renderer.SetBackground(0, 0, 0)
        self.canvas.GetRenderWindow().AddRenderer(self.renderer)
        self.mapper = vtkImageSliceMapper()
        self.mapper.SetOrientationToZ()
        self.actor = vtkImageSlice()
        self.actor.SetMapper(self.mapper)
        self.actor.GetProperty().SetInterpolationTypeToNearest()
        self.actor.GetProperty().UseLookupTableScalarRangeOn()
        self.renderer.AddViewProp(self.actor)
        self.scalar_bar = vtkScalarBarActor()
        self.scalar_bar.SetPosition(0.88, 0.17)
        self.scalar_bar.SetWidth(0.09)
        self.scalar_bar.SetHeight(0.62)
        self.scalar_bar.SetNumberOfLabels(4)
        self.scalar_bar.GetLabelTextProperty().SetColor(*MUTED)
        self.scalar_bar.GetLabelTextProperty().SetFontSize(10)
        self.scalar_bar.GetLabelTextProperty().BoldOff()
        self.scalar_bar.GetLabelTextProperty().ItalicOff()
        self.scalar_bar.UnconstrainedFontSizeOn()
        self.scalar_bar.GetLabelTextProperty().ShadowOff()
        self.scalar_bar.SetVisibility(False)
        self.scalar_bar.PickableOff()
        self.renderer.AddViewProp(self.scalar_bar)
        self.picker = vtkCellPicker()
        self.picker.SetTolerance(0.0001)
        self.picker.PickFromListOn()
        self.picker.AddPickList(self.actor)
        self.stack.setCurrentIndex(0)

    @property
    def plane_axis(self):
        return self.plane_combo.currentData()

    def set_plane_labels(self, directions):
        names = {
            "R": "Sagittal",
            "L": "Sagittal",
            "A": "Coronal",
            "P": "Coronal",
            "S": "Axial",
            "I": "Axial",
        }
        for index in range(self.plane_combo.count()):
            axis = self.plane_combo.itemData(index)
            self.plane_combo.setItemText(index, f"{names[directions[axis]]} · {'IJK'[axis]}")

    def show_empty(self, message):
        self.empty_label.setText(message)
        self.stack.setCurrentIndex(0)
        self._key = None
        self._lut_key = None
        self._source = None
        self._affine = None
        self.slice_label.clear()

    def show_image(
        self,
        image,
        affine,
        *,
        title,
        cmap="gray",
        limits=None,
        colorbar=None,
        units="Intensity",
        selected=None,
        statuses=False,
        mask=None,
        mask_color=ACCENT,
        preview=None,
    ):
        image = np.asarray(image)
        key = (image.__array_interface__["data"][0], image.shape, image.strides, cmap, statuses)
        changed = key != self._key
        if changed:
            self._source, self._key = image, key
            self.mapper.SetInputData(image_data(image))
        self._default_limits = (-0.5, 5.5) if statuses else limits or (0, 1)
        lut_key = (cmap, statuses, colorbar, units)
        if self._lut_key != lut_key:
            self._lut_key = lut_key
            self.lut = lookup_table(cmap, self._default_limits, statuses=statuses)
            self.actor.GetProperty().SetLookupTable(self.lut)
        previous_affine = self._affine
        self._affine = np.asarray(affine, dtype=float).copy()
        self.actor.SetUserMatrix(matrix4x4(affine))
        self.title.setText(title)
        self.title.setToolTip(title)
        self._units = colorbar or units
        self._statuses = statuses
        self.scalar_bar.SetLookupTable(self.lut)
        self.scalar_bar.SetVisibility(colorbar is not None)
        self.scalar_bar.SetLabelFormat("%.2f" if colorbar == "R²" else "%.3g")
        self.stack.setCurrentIndex(1)
        if previous_affine is None or image.shape != getattr(self, "_shape", None):
            self._shape = image.shape
            self.reset_view()
        elif not np.allclose(previous_affine[:3, :3], affine[:3, :3]):
            self.reset_view()
        else:
            delta = affine[:3, 3] - previous_affine[:3, 3]
            camera = self.renderer.GetActiveCamera()
            camera.SetPosition(np.array(camera.GetPosition()) + delta)
            camera.SetFocalPoint(np.array(camera.GetFocalPoint()) + delta)
        self._draw_mask(mask if preview is None else None, mask_color)
        self._draw_preview(preview)
        self._draw_crosshair(selected)
        self._update_scale_label()
        self.canvas.render_scene()

    def _update_scale_label(self):
        low, high = self.lut.GetRange()
        self.scale_label.setText(
            f"{self._units}  {low:g} — {high:g}  ·  Wheel: slices  ·  Ctrl+wheel: zoom"
        )
        if self._statuses:
            self.scale_label.setText(
                "0 Excluded · 1 Valid · 2 Signal · 3 Decay · 4 Failed · 5 Bound"
            )

    def reset_view(self):
        if self._source is None:
            return
        self._auto_fit = True
        affine = self._affine
        center = (affine @ [*(np.array(self._source.shape) - 1) / 2, 0, 1])[:3]
        normal = np.cross(affine[:3, 0], affine[:3, 1])
        normal /= np.linalg.norm(normal)
        camera = self.renderer.GetActiveCamera()
        camera.SetFocalPoint(center)
        camera.SetPosition(center + normal * 1000)
        camera.SetViewUp(affine[:3, 1])
        camera.OrthogonalizeViewUp()
        camera.ParallelProjectionOn()
        corners = np.array(
            [
                (affine @ [i, j, 0, 1])[:3]
                for i in (-0.5, self._source.shape[0] - 0.5)
                for j in (-0.5, self._source.shape[1] - 0.5)
            ]
        )
        up = np.array(camera.GetViewUp())
        right = np.cross(camera.GetDirectionOfProjection(), up)
        width, height = np.ptp(corners @ right), np.ptp(corners @ up)
        aspect = max(self.canvas.width(), 1) / max(self.canvas.height(), 1)
        camera.SetParallelScale(max(height, width / aspect) * 0.505)
        self.renderer.ResetCameraClippingRange()
        self.canvas.render_scene()
        self.camera_changed.emit(self.camera_state())

    def fit_after_resize(self):
        if self._auto_fit and self.canvas.isVisible() and not self.canvas._finalized:
            self.reset_view()

    def reset_levels(self):
        if self._source is not None:
            self.lut.SetRange(*self._default_limits)
            self._update_scale_label()
            self.canvas.render_scene()

    def camera_state(self):
        camera = self.renderer.GetActiveCamera()
        return {
            "position": camera.GetPosition(),
            "focal": camera.GetFocalPoint(),
            "up": camera.GetViewUp(),
            "scale": camera.GetParallelScale(),
            "auto_fit": self._auto_fit,
        }

    def apply_camera(self, state):
        if self._source is None:
            return
        camera = self.renderer.GetActiveCamera()
        self._auto_fit = state.get("auto_fit", False)
        camera.SetPosition(state["position"])
        camera.SetFocalPoint(state["focal"])
        camera.SetViewUp(state["up"])
        camera.SetParallelScale(state["scale"])
        camera.ParallelProjectionOn()
        self.renderer.ResetCameraClippingRange()
        self.canvas.render_scene()

    def set_mode(self, mode):
        self.mode = mode
        cursors = {
            "cursor": Qt.CursorShape.CrossCursor,
            "pan": Qt.CursorShape.OpenHandCursor,
            "zoom": Qt.CursorShape.SizeVerCursor,
            "window": Qt.CursorShape.SizeAllCursor,
        }
        self.canvas.setCursor(Qt.CursorShape.CrossCursor if mode in DRAW_TOOLS else cursors[mode])

    def zoom(self, factor):
        if self._source is None:
            return
        camera = self.renderer.GetActiveCamera()
        self._auto_fit = False
        camera.SetParallelScale(float(np.clip(camera.GetParallelScale() * factor, 1e-4, 1e8)))
        self.canvas.render_scene()
        self.camera_changed.emit(self.camera_state())

    def drag(self, dx, dy):
        if self._source is None:
            return
        camera = self.renderer.GetActiveCamera()
        if self.mode == "pan":
            self._auto_fit = False
            up = np.array(camera.GetViewUp())
            right = np.cross(camera.GetDirectionOfProjection(), up)
            step = 2 * camera.GetParallelScale() / max(self.canvas.height(), 1)
            delta = (-dx * right + dy * up) * step
            camera.SetPosition(np.array(camera.GetPosition()) + delta)
            camera.SetFocalPoint(np.array(camera.GetFocalPoint()) + delta)
            self.canvas.render_scene()
            self.camera_changed.emit(self.camera_state())
        elif self.mode == "zoom":
            self.zoom(np.exp(dy * 0.01))
        elif self.mode == "window" and not self._statuses:
            low, high = self.lut.GetRange()
            width = max((high - low) * np.exp(dx * 0.01), 1e-12)
            center = (low + high) / 2 + dy * (high - low) * 0.005
            self.lut.SetRange(center - width / 2, center + width / 2)
            self._update_scale_label()
            self.canvas.render_scene()

    def pick(self, x, y):
        index = self.screen_index(x, y)
        if index is not None:
            self.voxel_clicked.emit(*index)

    def screen_index(self, x, y):
        if self._source is None:
            return
        rw = self.canvas.GetRenderWindow()
        width, height = rw.GetSize()
        display_x = x * width / max(self.canvas.width(), 1)
        display_y = (self.canvas.height() - y - 1) * height / max(self.canvas.height(), 1)
        if self.picker.Pick(display_x, display_y, 0, self.renderer):
            return self.world_index(self.picker.GetPickPosition())
        return None

    def pick_world(self, position):
        index = self.world_index(position)
        if index is not None:
            self.voxel_clicked.emit(*index)

    def world_index(self, position):
        """Map a physical pick through the full affine, including obliquity and shear."""
        if self._source is None:
            return
        index = np.linalg.solve(self._affine, [*position, 1])[:2]
        x, y = np.floor(index + 0.5).astype(int)
        if 0 <= x < self._source.shape[0] and 0 <= y < self._source.shape[1]:
            return int(x), int(y)
        return None

    def _draw_mask(self, mask, color=ACCENT):
        self._mask_actor, self._mask_fill = self._draw_overlay(
            mask, (self._mask_actor, self._mask_fill), color, 0.16
        )

    def _draw_preview(self, mask):
        self._preview_actor, self._preview_fill = self._draw_overlay(
            mask, (self._preview_actor, self._preview_fill), (1.0, 0.68, 0.27), 0.32
        )

    def _draw_overlay(self, mask, previous, color, opacity):
        for actor in previous:
            if actor is not None:
                self.renderer.RemoveViewProp(actor)
        if mask is None or not np.any(mask):
            return None, None
        lut = vtkLookupTable()
        lut.SetNumberOfTableValues(2)
        lut.SetRange(0, 1)
        lut.Build()
        lut.SetTableValue(0, 0, 0, 0, 0)
        lut.SetTableValue(1, *color, opacity)
        fill_mapper = vtkImageSliceMapper()
        fill_mapper.SetInputData(image_data(mask))
        fill = vtkImageSlice()
        fill.SetMapper(fill_mapper)
        fill.GetProperty().SetLookupTable(lut)
        fill.GetProperty().UseLookupTableScalarRangeOn()
        fill.GetProperty().SetInterpolationTypeToNearest()
        affine = self._affine.copy()
        normal = np.cross(affine[:3, 0], affine[:3, 1])
        affine[:3, 3] += normal / np.linalg.norm(normal) * 0.02
        fill.SetUserMatrix(matrix4x4(affine))
        fill.PickableOff()
        self.renderer.AddViewProp(fill)
        contour = vtkMarchingSquares()
        padded = image_data(np.pad(mask, 1))
        padded.SetOrigin(-1, -1, 0)
        contour.SetInputData(padded)
        contour.SetValue(0, 0.5)
        mapper = vtkPolyDataMapper()
        mapper.SetInputConnection(contour.GetOutputPort())
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-1, -1)
        mapper.ScalarVisibilityOff()
        actor = vtkActor()
        actor.SetMapper(mapper)
        actor.SetUserMatrix(matrix4x4(affine))
        actor.GetProperty().SetColor(*color)
        actor.GetProperty().SetLineWidth(1.7)
        actor.PickableOff()
        self.renderer.AddActor(actor)
        return actor, fill

    def _draw_crosshair(self, selected):
        for actor in self._crosshairs:
            self.renderer.RemoveActor(actor)
        self._crosshairs.clear()
        if selected is None:
            return
        x, y = selected
        nx, ny = self._source.shape
        normal = np.cross(self._affine[:3, 0], self._affine[:3, 1])
        normal = normal / np.linalg.norm(normal) * 0.01
        for start, end in [((x, 0), (x, ny - 1)), ((0, y), (nx - 1, y))]:
            line = vtkLineSource()
            line.SetPoint1((self._affine @ [*start, 0, 1])[:3] + normal)
            line.SetPoint2((self._affine @ [*end, 0, 1])[:3] + normal)
            mapper = vtkPolyDataMapper()
            mapper.SetInputConnection(line.GetOutputPort())
            actor = vtkActor()
            actor.SetMapper(mapper)
            actor.GetProperty().SetColor(*ACCENT)
            actor.GetProperty().SetOpacity(0.55)
            actor.PickableOff()
            self.renderer.AddActor(actor)
            self._crosshairs.append(actor)

    def shutdown(self):
        self.canvas.shutdown()
