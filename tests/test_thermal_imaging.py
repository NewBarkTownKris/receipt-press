import math
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PIL import Image, ImageDraw, ImageOps
except ModuleNotFoundError:
    raise unittest.SkipTest("Receipt Press image tests require the desktop Pillow installation.")

from thermal_studio.imaging import HEAD_DOTS, Settings, load_image, original_on_paper, render, render_panel


class ImagePreparationTests(unittest.TestCase):
    def test_sauvola_matches_local_statistics_at_edges_and_inside(self):
        rng = random.Random(180)
        for width, height in ((5, 3), (39, 35)):
            with self.subTest(size=(width, height)):
                source = Image.frombytes("L", (width, height), rng.randbytes(width * height))
                pixels = source.load()
                result = render_panel(source, source.size, Settings(mode="sauvola", auto_levels=False))
                self.assertEqual((result.mode, result.size), ("1", source.size))
                for y in range(height):
                    rows = [min(max(row, 0), height - 1) for row in range(y - 15, y + 16)]
                    for x in range(width):
                        cols = [min(max(col, 0), width - 1) for col in range(x - 15, x + 16)]
                        values = [pixels[col, row] for row in rows for col in cols]
                        mean = sum(values) / len(values)
                        deviation = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
                        threshold = mean * (1 + 0.2 * (deviation / 128 - 1))
                        ink = pixels[x, y] == 0 or pixels[x, y] < threshold
                        self.assertEqual(bool(result.getpixel((x, y))), not ink, (x, y))

    def test_sauvola_recovers_the_same_marks_across_a_shaded_document(self):
        marks = Image.new("1", (160, 40), 255)
        draw = ImageDraw.Draw(marks)
        for x in (4, 60, 116):
            draw.text((x, 5), "No. 8", fill=0)
        draw.line((4, 28, 155, 28), fill=0)
        shaded = Image.new("L", marks.size)
        for x in range(marks.width):
            paper = 80 + x
            for y in range(marks.height):
                shaded.putpixel((x, y), paper if marks.getpixel((x, y)) else paper // 2)
        result = render_panel(shaded, shaded.size, Settings(mode="sauvola", auto_levels=False))
        self.assertEqual(result.tobytes(), marks.tobytes())
        for level in (0, 255):
            solid = Image.new("L", (64, 64), level)
            dots = render_panel(solid, solid.size, Settings(mode="sauvola", auto_levels=False))
            self.assertEqual(dots.getextrema(), (level, level))

    def test_scaling_preserves_aspect_and_centers_ink_on_head(self):
        source = Image.new("RGB", (128, 64), "black")
        raster = render(source, Settings(scale_percent=50))
        self.assertEqual((raster.mode, raster.size), ("1", (HEAD_DOTS, 128)))
        self.assertEqual(raster.convert("L").point(lambda value: 255 - value).getbbox(), (128, 0, 384, 128))

    def test_invert_reverses_source_luminance_before_tones_and_halftoning(self):
        source = Image.linear_gradient("L").resize((64, HEAD_DOTS)).transpose(Image.Transpose.ROTATE_90)
        for mode in ("photo", "ordered", "threshold"):
            with self.subTest(mode=mode):
                options = dict(mode=mode, darkness=25, contrast=135, threshold=175, auto_levels=False)
                expected = render(ImageOps.invert(source), Settings(**options))
                result = render(source, Settings(invert=True, **options))
                self.assertEqual(result.tobytes(), expected.tobytes())
                self.assertNotEqual(result.tobytes(), render(source, Settings(**options)).tobytes())

    def test_inverting_a_straightened_image_leaves_paper_and_original_white(self):
        source = Image.new("RGB", (120, 60), "white")
        settings = Settings(invert=True, rotation=36, scale_percent=50, mode="threshold")
        dots = render(source, settings)
        self.assertEqual(dots.getpixel((HEAD_DOTS // 2, dots.height // 2)), 0)
        self.assertEqual(dots.getpixel((0, dots.height // 2)), 255)  # Centering margin
        self.assertEqual(dots.getpixel((HEAD_DOTS // 4 + 2, 2)), 255)  # Rotated corner
        self.assertEqual(original_on_paper(source, settings).getextrema(), ((255, 255),) * 3)

    def test_clockwise_rotation_before_fitting_to_width(self):
        source = Image.new("L", (4, 2), 255)
        source.paste(0, (0, 0, 2, 2))
        raster = render(source, Settings(rotation=90, mode="threshold", auto_levels=False))
        self.assertEqual(raster.size, (HEAD_DOTS, HEAD_DOTS * 2))
        self.assertEqual(raster.getpixel((256, 128)), 0)
        self.assertEqual(raster.getpixel((256, 896)), 255)

    def test_signed_fine_angles_keep_four_corner_marks_in_print_and_original(self):
        source = Image.new("RGB", (160, 80), "white")
        marks = [(8, 8, (180, 0, 0)), (152, 8, (0, 180, 0)),
                 (8, 72, (0, 0, 180)), (152, 72, (80, 80, 80))]
        for x, y, color in marks:
            source.paste(color, (x-8, y-8, x+8, y+8))
        for angle in (-37.5, 37.5):
            with self.subTest(angle=angle):
                settings = Settings(rotation=angle, scale_percent=65, auto_levels=False,
                                    mode="threshold", threshold=200)
                original = original_on_paper(source, settings)
                dots = render(source, settings)
                cosine = math.cos(math.radians(angle))
                sine = math.sin(math.radians(angle))
                scale = round(HEAD_DOTS * 0.65) / (160 * cosine + 80 * abs(sine))
                expected_height = round((160 * abs(sine) + 80 * cosine) * scale)
                self.assertEqual(original.size, (HEAD_DOTS, expected_height))
                self.assertEqual(dots.size, original.size)
                for x, y, color in marks:
                    dx, dy = x-80, y-40
                    point = (round(HEAD_DOTS / 2 + scale * (dx * cosine - dy * sine)),
                             round(expected_height / 2 + scale * (dx * sine + dy * cosine)))
                    self.assertEqual(original.getpixel(point), color)
                    self.assertEqual(dots.getpixel(point), 0)
                corner = ((HEAD_DOTS - round(HEAD_DOTS * 0.65)) // 2 + 2, 2)
                self.assertEqual(original.getpixel(corner), (255, 255, 255))
                self.assertEqual(dots.getpixel(corner), 255)

    def test_signed_quarter_turns_are_identical_to_positive_angles(self):
        source = Image.linear_gradient("L").resize((90, 60))
        for negative_angle in (-90, -180, -270, -360):
            with self.subTest(angle=negative_angle):
                signed = render(source, Settings(rotation=negative_angle))
                positive = render(source, Settings(rotation=negative_angle % 360))
                self.assertEqual(signed.size, positive.size)
                self.assertEqual(signed.tobytes(), positive.tobytes())

    def test_long_scan_is_reduced_before_diagonal_rotation(self):
        source = Image.new("L", (10, 100_000), 0)
        rotate = Image.Image.rotate

        def rotate_small(image, *args, **kwargs):
            self.assertLess(max(image.size), 800)
            return rotate(image, *args, **kwargs)

        with patch.object(Image.Image, "rotate", rotate_small):
            self.assertEqual(render(source, Settings(rotation=45)).size, (512, 512))
        with self.assertRaisesRegex(ValueError, "2 metres"):
            render(source, Settings(rotation=0.1))

    def test_open_applies_camera_orientation_and_returns_detached_image(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sideways.jpg"
            exif = Image.Exif()
            exif[274] = 6
            Image.new("RGB", (20, 10), "red").save(path, exif=exif)
            upright = load_image(path)
        self.assertEqual(upright.size, (10, 20))
        self.assertEqual(render(upright).size, (512, 1024))

    def test_transparent_black_in_palette_png_falls_on_white_paper(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "logo.png"
            source = Image.new("P", (512, 1), 0)
            source.putpalette([0, 0, 0, 0, 0, 0] + [0] * (768 - 6))
            source.putpixel((256, 0), 1)
            source.save(path, transparency=0)
            logo = load_image(path)
        self.assertEqual(logo.getpixel((0, 0)), (255, 255, 255))
        for mode in ("threshold", "photo", "ordered"):
            with self.subTest(mode=mode):
                raster = render(logo, Settings(darkness=100, contrast=50, mode=mode))
                self.assertEqual(raster.histogram()[0], 1)
                self.assertEqual(raster.getpixel((256, 0)), 0)

    def test_16_bit_grayscale_keeps_midtones(self):
        image = Image.new("I;16", (512, 8), 32768)
        raster = render(image, Settings(mode="ordered"))
        self.assertEqual(raster.histogram()[0], 512 * 4)

    def test_dithering_turns_midtones_into_more_ink_as_darkness_increases(self):
        source = Image.new("L", (512, 32), 170)
        for mode in ("photo", "ordered"):
            with self.subTest(mode=mode):
                counts = [render(source, Settings(mode=mode, darkness=value)).histogram()[0]
                          for value in (-50, 0, 50)]
                self.assertLess(counts[0], counts[1])
                self.assertLess(counts[1], counts[2])
                self.assertLess(counts[2], 512 * 32)

    def test_increasing_contrast_deepens_a_shadow(self):
        shadow = Image.new("L", (512, 32), 70)
        low = render(shadow, Settings(contrast=50))
        high = render(shadow, Settings(contrast=200))
        self.assertGreater(high.histogram()[0], low.histogram()[0])

    def test_auto_levels_recovers_faded_line_art(self):
        source = Image.new("L", (512, 8), 240)
        source.paste(200, (8, 0, 40, 8))
        untouched = render(source, Settings(mode="threshold", auto_levels=False))
        recovered = render(source, Settings(mode="threshold", auto_levels=True))
        manual = render(source, Settings(mode="threshold", threshold=210, auto_levels=False))
        self.assertEqual(untouched.histogram()[0], 0)
        self.assertEqual(recovered.histogram()[0], 32 * 8)
        self.assertEqual(manual.tobytes(), recovered.tobytes())

    def test_auto_levels_preserves_sparse_faint_marks(self):
        source = Image.new("L", (512, 16), 255)
        source.paste(220, (32, 0, 33, 16))
        self.assertEqual(render(source, Settings(mode="threshold")).histogram()[0], 16)

    def test_overlength_source_can_be_recovered_with_smaller_width(self):
        source = Image.new("L", (1, 36), 0)
        with self.assertRaisesRegex(ValueError, "Reduce the width"):
            render(source)
        self.assertEqual(render(source, Settings(scale_percent=10)).size, (512, 51 * 36))

    def test_invalid_image_has_readable_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.png"
            path.write_bytes(b"plain text")
            with self.assertRaisesRegex(ValueError, "readable PNG"):
                load_image(path)


if __name__ == "__main__":
    unittest.main()
