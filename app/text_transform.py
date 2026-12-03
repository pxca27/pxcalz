from PySide6.QtCore import QPointF
from PySide6.QtGui import QPolygonF, QTransform
import math


def lyric_transform(width, top, height, perspective=0, angle=0, vertical=0):
    """Project a single plane after horizontal and vertical rotations in 3D.

    Positive yaw sends the right edge back, negative sends the left edge back.
    Positive pitch sends the bottom edge back, negative sends the top edge back.
    The opposite edge stays fixed when just one axis is used.
    """
    yaw = math.radians(max(-65, min(65, perspective)))
    pitch = math.radians(max(-65, min(65, vertical)))
    pivot_x = (0 if yaw > 0 else width) if yaw else width / 2
    pivot_y = (0 if pitch > 0 else height) if pitch else height / 2
    focal = max(width, height) * 1.8

    def project(x, y):
        dx, dy = x - pivot_x, y - pivot_y
        rotated_x = dx * math.cos(yaw)
        depth = dx * math.sin(yaw)
        rotated_y = dy * math.cos(pitch) - depth * math.sin(pitch)
        depth = dy * math.sin(pitch) + depth * math.cos(pitch)
        scale = focal / (focal + depth)
        return QPointF(pivot_x + rotated_x * scale, top + pivot_y + rotated_y * scale)
    source = QPolygonF([QPointF(0, top), QPointF(width, top),
                        QPointF(width, top + height), QPointF(0, top + height)])
    destination = QPolygonF([project(0, 0), project(width, 0), project(width, height), project(0, height)])
    transform = QTransform()
    QTransform.quadToQuad(source, destination, transform)
    if angle:
        rotation = QTransform()
        rotation.translate(width / 2, top + height / 2)
        rotation.rotate(angle)
        rotation.translate(-width / 2, -top - height / 2)
        transform *= rotation
    return transform
