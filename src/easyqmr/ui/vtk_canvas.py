"""Qt-owned VTK context with explicit rendering and resource cleanup."""

# Register rendering factories before constructing context views or image actors.
import vtkmodules.vtkInteractionStyle  # noqa: F401, I001
import vtkmodules.vtkRenderingContextOpenGL2  # noqa: F401
import vtkmodules.vtkRenderingOpenGL2  # noqa: F401
from PySide6.QtCore import QTimer, Signal, Qt
from PySide6.QtWidgets import QApplication
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor


class VTKCanvas(QVTKRenderWindowInteractor):
    clicked = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._initialized = False
        self._finalized = False
        self._click_start = None
        self.GetRenderWindow().SetMultiSamples(0)
        if QApplication.platformName() == "offscreen":
            # Qt's offscreen plugin has no native HWND; let VTK own a hidden context.
            self.GetRenderWindow().SetWindowInfo("0")
            self.GetRenderWindow().SetParentInfo("0")
            self.GetRenderWindow().SetOffScreenRendering(1)

    def showEvent(self, event):
        super().showEvent(event)
        if self._finalized:
            return
        if not self._initialized:
            self.Initialize()
            self._initialized = True
        QTimer.singleShot(0, self.render_scene)

    def mousePressEvent(self, event):
        self._click_start = (
            event.position() if event.button() == Qt.MouseButton.LeftButton else None
        )
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if (
            self._click_start is not None
            and (event.position() - self._click_start).manhattanLength() < 5
        ):
            self.clicked.emit(event.position().x(), event.position().y())
        self._click_start = None

    def render_scene(self):
        if self.isVisible() and not self._finalized:
            self.GetRenderWindow().Render()

    def shutdown(self):
        if not self._finalized:
            self._finalized = True
            self._Timer.stop()
            # A queued Qt paint can still reach the interactor during close.
            self.GetRenderWindow().GetInteractor().EnableRenderOff()
            self.Finalize()

    def closeEvent(self, event):
        self.shutdown()
        event.accept()
