"""Read-only dependency graph generated from real project objects."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QGraphicsScene, QGraphicsView, QLabel, QVBoxLayout


class HistoryView(QGraphicsView):
    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            if 0.2 < self.transform().m11() * factor < 4:
                self.scale(factor, factor)
            event.accept()
        else:
            super().wheelEvent(event)


class ProcessingHistory(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Processing history")
        self.resize(1100, 650)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Project dependencies · drag to pan · Ctrl + wheel to zoom"))
        scene = QGraphicsScene(self)
        scene.setBackgroundBrush(QColor("#191b1f"))
        view = HistoryView(scene)
        view.setRenderHint(QPainter.RenderHint.Antialiasing)
        view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        layout.addWidget(view)
        positions, levels = {}, {}

        def level(key):
            if key not in levels:
                node = project.get(key)
                levels[key] = max((level(parent.id) + 1 for parent in node.parents), default=0)
            return levels[key]

        counts = {}
        for node in project.objects.values():
            column = level(node.id)
            row = counts.get(column, 0)
            counts[column] = row + 1
            positions[node.id] = (column * 260.0, row * 110.0)
        pen = QPen(QColor("#697681"), 1.3)
        for node in project.objects.values():
            x, y = positions[node.id]
            for dependency in node.parents:
                px, py = positions[dependency.id]
                start, end = QPointF(px + 205, py + 35), QPointF(x, y + 35)
                scene.addLine(start.x(), start.y(), end.x(), end.y(), pen)
                direction = end - start
                length = max((direction.x() ** 2 + direction.y() ** 2) ** 0.5, 1)
                tip = QPointF(direction.x() / length * 9, direction.y() / length * 9)
                orthogonal = QPointF(-tip.y() * 0.45, tip.x() * 0.45)
                scene.addPolygon(
                    QPolygonF([end, end - tip + orthogonal, end - tip - orthogonal]),
                    pen,
                    QBrush(pen.color()),
                )
                caption = scene.addText(f"rev {dependency.revision}")
                caption.setDefaultTextColor(QColor("#9ca8b4"))
                caption.setPos((start.x() + end.x()) / 2 - 15, (start.y() + end.y()) / 2 - 25)
        for node in project.objects.values():
            x, y = positions[node.id]
            stale = project.is_stale(node.id)
            border = QColor("#c69257" if stale else "#45525b")
            scene.addRect(x, y, 205, 75, QPen(border), QBrush(QColor("#272d33")))
            title = scene.addText(node.name)
            title.setDefaultTextColor(QColor("#e0e6eb"))
            title.setTextWidth(190)
            title.setPos(x + 5, y + 1)
            detail = scene.addText(
                f"{node.kind.value} · rev {node.revision}" + (" · Outdated" if stale else "")
            )
            detail.setDefaultTextColor(QColor("#a7b4be"))
            detail.setPos(x + 5, y + 45)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-25, -25, 25, 25))
