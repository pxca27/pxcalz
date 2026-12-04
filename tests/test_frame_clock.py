from dataclasses import asdict
import unittest

from app.core import Settings
from app.frame_clock import FRAME_RATES, target_rate


class FrameRateTests(unittest.TestCase):
    def test_auto_preserves_fractional_screen_refresh_and_falls_back(self):
        for refresh in (59.94, 144, 180.001, 239.76):
            self.assertEqual(target_rate(0, refresh), refresh)
        for refresh in (0, -1, float('nan'), float('inf')):
            self.assertEqual(target_rate(0, refresh), 60)

    def test_manual_tiers_and_old_profiles_roundtrip(self):
        self.assertEqual(Settings.from_dict({'font_size': 25}).frame_rate, 0)
        self.assertEqual(Settings.from_dict({'frame_rate': 999}).frame_rate, 0)
        for rate in FRAME_RATES:
            settings = Settings.from_dict(asdict(Settings(frame_rate=rate)))
            self.assertEqual(settings.frame_rate, rate)
            if rate:
                self.assertEqual(target_rate(rate, 59.94), rate)
