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
        if name == "cursor":
            painter.drawEllipse(QRectF(8, 8, 8, 8))
            paths = [
                [(12, 2), (12, 8)],
                [(12, 16), (12, 22)],
                [(2, 12), (8, 12)],
                [(16, 12), (22, 12)],
            ]
        elif name == "pan":
            paths = [
                [(12, 3), (12, 21)],
                [(3, 12), (21, 12)],
                [(9, 6), (12, 3), (15, 6)],
                [(9, 18), (12, 21), (15, 18)],
                [(6, 9), (3, 12), (6, 15)],
                [(18, 9), (21, 12), (18, 15)],
            ]
        elif name == "zoom":
            painter.drawEllipse(QRectF(3, 3, 12, 12))
            paths = [[(14, 14), (21, 21)], [(9, 6), (9, 12)], [(6, 9), (12, 9)]]
        elif name == "window":
            painter.drawEllipse(QRectF(3, 3, 18, 18))
            half = QPainterPath(QPointF(12, 3))
            half.arcTo(QRectF(3, 3, 18, 18), 90, 180)
            half.closeSubpath()
            painter.fillPath(half, QColor(color))
            paths = []
        elif name == "fit":
            paths = [
                [(3, 9), (3, 3), (9, 3)],
                [(15, 3), (21, 3), (21, 9)],
                [(21, 15), (21, 21), (15, 21)],
                [(9, 21), (3, 21), (3, 15)],
            ]
        elif name == "levels":
            paths = [
                [(3, 6), (21, 6)],
                [(3, 12), (21, 12)],
                [(3, 18), (21, 18)],
                [(8, 3), (8, 9)],
                [(16, 9), (16, 15)],
                [(11, 15), (11, 21)],
            ]
        elif name in ("undo", "redo"):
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
        elif name == "circle":
            painter.drawEllipse(QRectF(4, 4, 16, 16))
            paths = [[(12, 12), (18, 7)]]
        elif name == "freehand":
            paths = [
                [
                    (5, 14),
                    (3, 10),
                    (6, 5),
                    (11, 6),
                    (17, 3),
                    (21, 7),
                    (18, 13),
                    (20, 17),
                    (14, 21),
                    (8, 18),
                    (5, 14),
                ]
            ]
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
        elif name == "alignment":
            painter.drawRect(QRectF(3, 3, 12, 12))
            painter.drawRect(QRectF(9, 9, 12, 12))
            paths = [[(3, 20), (7, 20), (7, 16)], [(17, 4), (17, 8), (21, 8)]]
        elif name == "project":
            paths = [
                [(3, 19), (3, 5), (9, 5), (11, 8), (19, 8), (19, 11)],
                [(3, 19), (7, 11), (22, 11), (18, 19), (3, 19)],
            ]
        elif name == "dicom":
            paths = [
                [(3, 8), (12, 3), (21, 8), (12, 13), (3, 8)],
                [(3, 12), (12, 17), (21, 12)],
                [(3, 16), (12, 21), (21, 16)],
            ]
        elif name == "nifti":
            paths = [
                [(6, 3), (14, 3), (19, 8), (19, 21), (6, 21), (6, 3)],
                [(14, 3), (14, 8), (19, 8)],
                [(9, 12), (16, 12), (16, 17), (9, 17), (9, 12)],
            ]
        elif name == "image set":
            paths = [
                [(3, 15), (3, 3), (15, 3)],
                [(8, 8), (21, 8), (21, 21), (8, 21), (8, 8)],
                [(11, 14.5), (18, 14.5)],
                [(14.5, 11), (14.5, 18)],
            ]
        elif name == "brain":
            brain = QPainterPath(QPointF(12, 5))
            brain.cubicTo(6, 0, 1, 6, 4, 11)
            brain.cubicTo(0, 15, 5, 22, 11, 19)
            brain.lineTo(12, 5)
            brain.cubicTo(18, 0, 23, 6, 20, 11)
            brain.cubicTo(24, 15, 19, 22, 13, 19)
            brain.lineTo(12, 5)
            painter.drawPath(brain)
            paths = [[(5, 10), (8, 10), (9, 13)], [(19, 10), (16, 10), (15, 13)]]
        elif name == "total_segmentation":
            painter.drawEllipse(QRectF(9, 2, 6, 6))
            paths = [[(6, 16), (8, 10), (16, 10), (18, 16)], [(9, 22), (12, 14), (15, 22)]]
        elif name == "largest region":
            painter.drawEllipse(QRectF(3, 5, 12, 12))
            painter.drawEllipse(QRectF(17, 15, 4, 4))
            paths = [[(6, 11), (8, 13), (12, 9)]]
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
