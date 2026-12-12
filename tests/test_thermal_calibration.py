"""Check the native-dot chart without a printer or desktop session."""

import unittest
from pathlib import Path

from PIL import Image

from thermal_studio.calibration import comparison_source, make_chart
from thermal_studio.imaging import DPI, HEAD_DOTS, Settings, load_image, render
from thermal_studio.printer import prepare_receipt
from thermal_studio.tone_strip import tone_strip


class CalibrationTests(unittest.TestCase):
    def test_shipped_png_keeps_every_dot_in_receipt_press(self):
        path = Path(__file__).resolve().parents[1] / "calibration" / "tm-t70ii-calibration.png"
        with Image.open(path) as chart:
            self.assertEqual((chart.format, chart.mode, chart.size), ("PNG", "1", (HEAD_DOTS, 911)))
            for density in chart.info["dpi"]:
                self.assertAlmostEqual(density, DPI, delta=0.02)
            settings = Settings(mode="threshold", auto_levels=False)
            exported = prepare_receipt(render(load_image(path), settings))
            self.assertEqual(exported.tobytes(), chart.tobytes())

    def test_each_labeled_sample_matches_the_app_with_a_custom_photo(self):
        photo = Image.linear_gradient("L").rotate(90)
        source = comparison_source(tone_strip(), photo)
        chart = make_chart(photo)
        expected = chart.copy()
        rows = (
            (235, "photo", "darkness", (-25, 0, 25)),
            (336, "photo", "contrast", (75, 100, 140)),
            (501, "ordered", "darkness", (-25, 0, 25)),
            (602, "ordered", "contrast", (75, 100, 140)),
            (767, "threshold", "threshold", (96, 128, 176)),
        )
        for y, mode, field, values in rows:
            for x, value in zip((16, 180, 344), values, strict=True):
                settings = Settings(mode=mode, auto_levels=False, **{field: value})
                dots = render(source, settings).crop((0, 0, 152, 68))
                expected.paste(dots, (x, y))
        # Epson's byte substitutions depend on neighboring dots in the full sheet.
        self.assertEqual(prepare_receipt(expected).tobytes(), chart.tobytes())
