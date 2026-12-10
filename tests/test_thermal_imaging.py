import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image
except ModuleNotFoundError:
    raise unittest.SkipTest("Receipt Press image tests require the desktop Pillow installation.")

from thermal_studio.imaging import HEAD_DOTS, Settings, load_image, render


class ImagePreparationTests(unittest.TestCase):
    def test_scaling_preserves_aspect_and_centers_ink_on_head(self):
        source = Image.new("RGB", (128, 64), "black")
        raster = render(source, Settings(scale_percent=50))
        self.assertEqual((raster.mode, raster.size), ("1", (HEAD_DOTS, 128)))
        self.assertEqual(raster.convert("L").point(lambda value: 255 - value).getbbox(), (128, 0, 384, 128))

    def test_clockwise_rotation_before_fitting_to_width(self):
        source = Image.new("L", (4, 2), 255)
        source.paste(0, (0, 0, 2, 2))
        raster = render(source, Settings(rotation=90, mode="threshold", auto_levels=False))
        self.assertEqual(raster.size, (HEAD_DOTS, HEAD_DOTS * 2))
        self.assertEqual(raster.getpixel((256, 128)), 0)
        self.assertEqual(raster.getpixel((256, 896)), 255)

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
