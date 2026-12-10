"""Exercise receipt navigation at the viewport, including the pixels under the cursor."""

import unittest

try:
    from PIL import Image
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage, QWheelEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
except ModuleNotFoundError:
    raise unittest.SkipTest("Receipt preview tests require the desktop Pillow and PySide6 packages.")

from thermal_studio.preview import ReceiptPreview


class PreviewNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["preview-tests", "-platform", "offscreen"])

    def setUp(self):
        self.preview = ReceiptPreview()
        self.preview.resize(420, 310)
        self.preview.show()
        self.addCleanup(self.preview.close)

    def wheel(self, position, delta, modifiers=Qt.KeyboardModifier.NoModifier):
        viewport = self.preview.viewport()
        event = QWheelEvent(position, viewport.mapToGlobal(position), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.NoScrollPhase, False)
        self.app.sendEvent(viewport, event)
        self.app.processEvents()

    def test_wheel_zoom_keeps_the_detail_under_the_pointer(self):
        # Independent x/y ramps let us identify an image location from its rendered colour.
        size = (512, 1024)
        ramp = Image.linear_gradient("L")
        image = Image.merge("RGB", (ramp.transpose(Image.Transpose.ROTATE_90).resize(size),
                                    ramp.resize(size), Image.new("L", size)))
        self.preview.set_image(image)
        self.preview.set_zoom("150")
        self.app.processEvents()
        for bar in (self.preview.horizontalScrollBar(), self.preview.verticalScrollBar()):
            bar.setValue(bar.maximum() // 2)
        viewport = self.preview.viewport()
        cursor = QPoint(105, 70)

        def colour_under_pointer():
            screenshot = viewport.grab()
            point = cursor * screenshot.devicePixelRatio()
            return screenshot.toImage().pixelColor(point).getRgb()[:3]

        before = colour_under_pointer()
        self.assertEqual(before[2], 0)  # Inside the ramp on the paper.
        self.wheel(cursor, 120, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.preview.zoom_mode, "200")
        for old, new in zip(before, colour_under_pointer()):
            self.assertAlmostEqual(old, new, delta=1)

    def test_drag_pans_both_axes_then_an_unmodified_wheel_scrolls(self):
        self.preview.set_image(Image.new("L", (512, 1200), 128))
        self.preview.set_zoom("200")
        self.app.processEvents()
        x, y = self.preview.horizontalScrollBar(), self.preview.verticalScrollBar()
        start_x, start_y = x.maximum() // 2, y.maximum() // 2
        x.setValue(start_x)
        y.setValue(start_y)
        viewport = self.preview.viewport()
        start, end = QPoint(82, 74), QPoint(147, 115)
        QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(viewport, end)
        QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=end)
        QTest.mouseMove(viewport, start)
        self.assertEqual((x.value(), y.value()), (start_x - 65, start_y - 41))
        self.wheel(start, 120)
        self.assertEqual(self.preview.zoom_mode, "200")
        self.assertEqual(x.value(), start_x - 65)
        self.assertLess(y.value(), start_y - 41)

    def test_whole_receipt_shows_both_ends_for_extreme_aspect_ratios(self):
        for height in (48, 12000):
            with self.subTest(height=height):
                image = Image.new("RGB", (512, height), "red")
                image.paste("blue", (0, height // 2, image.width, height))
                self.preview.set_image(image)
                self.preview.set_zoom("fit")
                self.app.processEvents()
                self.assertEqual(self.preview.horizontalScrollBar().maximum(), 0)
                self.assertEqual(self.preview.verticalScrollBar().maximum(), 0)
                rendered = self.preview.viewport().grab().toImage().convertToFormat(QImage.Format.Format_RGB888)
                proof = Image.frombytes("RGB", rendered.size().toTuple(), bytes(rendered.constBits()),
                                        "raw", "RGB", rendered.bytesPerLine())
                colours = {colour for _, colour in proof.getcolors(proof.width * proof.height)}
                self.assertIn((255, 0, 0), colours)
                self.assertIn((0, 0, 255), colours)
