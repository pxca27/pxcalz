from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QTransform
import math


def lyric_transform(width, top, height, perspective=0, angle=0, vertical=0):
    """Project one rigid plane, with true edge-on quarter-turn endpoints.

    Yaw turns about its near vertical edge; pitch about its near horizontal
    edge. Typography is independent of the camera, so dragging reuses glyphs.
    The analytic homography also represents singular 90-degree views without
    quadToQuad falling back to an identity (front-facing) transform.
    """
    yaw = math.radians(max(-90, min(90, perspective)))
    pitch = math.radians(max(-90, min(90, vertical)))
    sin_yaw, cos_yaw = math.sin(yaw), math.cos(yaw)
    sin_pitch, cos_pitch = math.sin(pitch), math.cos(pitch)
    if abs(perspective) >= 90:
        cos_yaw = 0.0
    if abs(vertical) >= 90:
        cos_pitch = 0.0
    depth_x = sin_yaw * cos_pitch
    px = (0 if depth_x > 0 else width) if abs(depth_x) > 1e-8 else width / 2
    py = top + ((0 if sin_pitch > 0 else height) if abs(sin_pitch) > 1e-8 else height / 2)
    focal = max(1, width, height) * 1.5
    a, b = depth_x / focal, sin_pitch / focal
    c = 1 - a * px - b * py
    transform = QTransform(
        cos_yaw + px*a, py*a - sin_yaw*sin_pitch, a,
        px*b, cos_pitch + py*b, b,
        px*(c-cos_yaw), py*(c-cos_pitch) + px*sin_yaw*sin_pitch, c)
    if angle:
        rotation = QTransform()
        rotation.translate(width / 2, top + height / 2)
        rotation.rotate(angle)
        rotation.translate(-width / 2, -top - height / 2)
        transform *= rotation
        # Fit the complete plane, including its existing fixed toolbar, after
        # roll. Preserve layout relationships and avoid clipping at 90°/180°.
        outer_height = top + height
        bounds = transform.mapRect(QRectF(0, 0, width, outer_height))
        fit_scale = min(1, width / max(1e-6, bounds.width()), outer_height / max(1e-6, bounds.height()))
        fit = QTransform()
        fit.translate(width / 2, outer_height / 2)
        fit.scale(fit_scale, fit_scale)
        fit.translate(-bounds.center().x(), -bounds.center().y())
        transform *= fit
    return transform


def apply_lyric_spacing(font, settings):
    """Use identical tracking for wrapping, outlines, preview and karaoke edges."""
    from PySide6.QtGui import QFont
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,
                          settings.letter_spacing * settings.scale)


def perspective_line_gap(font_size, vertical):
    # A rigid plane keeps the same source layout at every viewing angle.
    return 0.0
