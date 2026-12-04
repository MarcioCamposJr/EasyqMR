"""Small vector tool icons rendered by Qt, without an icon-font dependency."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def tool_icon(name):
    icon = QIcon()
    for state, color in [(QIcon.State.Off, "#c5ced7"), (QIcon.State.On, "#8cddd0")]:
        pixels = QPixmap(QSize(48, 48))
        pixels.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixels)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(2, 2)
        painter.setPen(
            QPen(
                QColor(color),
                1.7,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        if name in ("undo", "redo"):
            if name == "redo":
                painter.translate(24, 0)
                painter.scale(-1, 1)
            path = QPainterPath(QPointF(4, 9))
            path.cubicTo(21, 4, 24, 20, 10, 19)
            painter.drawPath(path)
            paths = [[(4, 4), (4, 9), (9, 10)]]
        elif name == "threshold":
            painter.fillRect(QRectF(9, 4, 7, 16), QColor("#3c655e"))
            paths = [
                [
                    (3, 19),
                    (6, 19),
                    (6, 14),
                    (10, 14),
                    (10, 7),
                    (14, 7),
                    (14, 11),
                    (18, 11),
                    (18, 17),
                    (21, 17),
                ],
                [(9, 3), (9, 21)],
                [(16, 3), (16, 21)],
            ]
        elif name == "rectangle":
            paths = [[(5, 5), (19, 5), (19, 19), (5, 19), (5, 5)]]
            for x, y in [(5, 5), (19, 5), (19, 19), (5, 19)]:
                painter.fillRect(QRectF(x - 1.5, y - 1.5, 3, 3), QColor(color))
        elif name in ("dilate", "erode"):
            painter.drawRoundedRect(QRectF(7, 7, 10, 10), 1, 1)
            if name == "dilate":
                paths = [
                    [(2, 8), (2, 2), (8, 2)],
                    [(2, 2), (6, 6)],
                    [(22, 16), (22, 22), (16, 22)],
                    [(18, 18), (22, 22)],
                ]
            else:
                paths = [
                    [(2, 2), (6, 6)],
                    [(2, 6), (6, 6), (6, 2)],
                    [(22, 22), (18, 18)],
                    [(18, 22), (18, 18), (22, 18)],
                ]
        elif name == "fill holes":
            painter.drawEllipse(QRectF(3, 3, 18, 18))
            painter.setBrush(QColor("#7dbfb3"))
            painter.drawEllipse(QRectF(9, 9, 6, 6))
            paths = []
        else:
            raise ValueError(f"Unknown tool icon: {name}")
        for points in paths:
            path = QPainterPath(QPointF(*points[0]))
            for point in points[1:]:
                path.lineTo(QPointF(*point))
            painter.drawPath(path)
        painter.end()
        icon.addPixmap(pixels, QIcon.Mode.Normal, state)
    return icon
