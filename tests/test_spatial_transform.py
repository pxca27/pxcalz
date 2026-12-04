from dataclasses import asdict
import math
import unittest

from PySide6.QtCore import QPointF
from app.core import Settings
from app.text_transform import lyric_transform


class SpatialTransformTests(unittest.TestCase):
    def test_interior_views_are_finite_and_invertible(self):
        for yaw in range(-85, 86, 5):
            for pitch in (-85, -65, 0, 65, 85):
                t = lyric_transform(552, 104, 870, yaw, 0, pitch)
                inverse, valid = t.inverted()
                self.assertTrue(valid, (yaw, pitch))
                for source in (QPointF(18, 200), QPointF(276, 500), QPointF(500, 800)):
                    mapped = t.map(source)
                    self.assertTrue(math.isfinite(mapped.x()) and math.isfinite(mapped.y()))
                    restored = inverse.map(mapped)
                    self.assertAlmostEqual(restored.x(), source.x(), places=5)
                    self.assertAlmostEqual(restored.y(), source.y(), places=5)

    def test_quarter_turn_is_edge_on_without_front_facing_fallback(self):
        for sign in (-1, 1):
            widths, heights = [], []
            for angle in (0, 30, 60, 85, 89, 90):
                wall = lyric_transform(552,104,870,sign*angle)
                a,b = wall.map(QPointF(0,500)),wall.map(QPointF(552,500))
                widths.append(abs(b.x()-a.x()))
                floor = lyric_transform(552,104,870,0,0,sign*angle)
                a,b = floor.map(QPointF(276,104)),floor.map(QPointF(276,974))
                heights.append(abs(b.y()-a.y()))
            self.assertTrue(all(a>b for a,b in zip(widths,widths[1:])))
            self.assertTrue(all(a>b for a,b in zip(heights,heights[1:])))
            self.assertAlmostEqual(widths[-1],0)
            self.assertAlmostEqual(heights[-1],0)
            self.assertFalse(lyric_transform(552,104,870,90*sign).inverted()[1])
            self.assertFalse(lyric_transform(552,104,870,0,0,90*sign).inverted()[1])

    def test_near_and_far_edges_converge_physically(self):
        wall = lyric_transform(552,104,870,75)
        near = wall.map(QPointF(0,974)).y() - wall.map(QPointF(0,104)).y()
        far = wall.map(QPointF(552,974)).y() - wall.map(QPointF(552,104)).y()
        self.assertGreater(near,far)
        self.assertLess(wall.map(QPointF(552,104)).x(),552*.3)
        floor = lyric_transform(552,104,870,0,0,-75)
        near_width = floor.map(QPointF(552,974)).x()-floor.map(QPointF(0,974)).x()
        far_width = floor.map(QPointF(552,104)).x()-floor.map(QPointF(0,104)).x()
        self.assertGreater(near_width,far_width)
        self.assertLess(floor.map(QPointF(0,974)).y()-floor.map(QPointF(0,104)).y(),870*.3)

    def test_overall_tilt_rotates_glyph_axes_and_line_baselines(self):
        t = lyric_transform(552,104,870,0,23,0)
        origin=t.map(QPointF(200,400))
        right=t.map(QPointF(230,400))-origin
        down=t.map(QPointF(200,430))-origin
        self.assertAlmostEqual(math.degrees(math.atan2(right.y(),right.x())),23)
        self.assertAlmostEqual(math.degrees(math.atan2(down.y(),down.x())),113)

    def test_angles_spacing_and_older_profiles_roundtrip(self):
        self.assertEqual(Settings.from_dict({}).letter_spacing,0)
        settings=Settings(perspective=75,vertical_perspective=-85,angle=23.5,letter_spacing=4.5)
        self.assertEqual(Settings.from_dict(asdict(settings)),settings)
        legacy=Settings.from_dict(dict(perspective=360,vertical_perspective=-270,angle=200))
        self.assertEqual((legacy.perspective,legacy.vertical_perspective,legacy.angle),(0,90,200))

    def test_tilt_keeps_the_existing_toolbar_plane_in_the_window(self):
        for angle in (-90,-25,25,90):
            t=lyric_transform(552,104,870,65,angle,-35)
            for x,y in ((0,0),(552,0),(552,974),(0,974)):
                p=t.map(QPointF(x,y))
                self.assertTrue(-.001<=p.x()<=552.001,(angle,p))
                self.assertTrue(-.001<=p.y()<=974.001,(angle,p))
