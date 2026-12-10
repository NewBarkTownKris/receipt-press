"""Geometry checks for custom images in Receipt Press."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PIL import Image
    from PySide6.QtCore import QPoint, QRect, QSettings
    from PySide6.QtGui import QFont
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea, QToolButton
except ModuleNotFoundError:
    raise unittest.SkipTest("Receipt Press layout tests require the desktop Pillow and PySide6 installations.")

from thermal_studio.window import Studio


class CustomImageLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["studio-layout", "-platform", "offscreen"])

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / ("longunbrokenimagefilename" * 7 + ".png")
        Image.new("RGB", (512, 2400), "silver").save(self.path)
        preferences = QSettings(str(Path(folder) / "preferences.ini"), QSettings.Format.IniFormat)
        with patch("thermal_studio.window.QSettings", return_value=preferences):
            self.window = Studio(self.path)
        self.addCleanup(self.window.close)
        self.window.setFont(QFont("Roboto", 11))
        css_path = Path(__file__).resolve().parents[1] / "thermal_studio/studio.qss"
        self.window.setStyleSheet(css_path.read_text())
        self.window.show()
        deadline = time.monotonic() + 5
        while not self.window.print_button.isEnabled():
            if time.monotonic() > deadline:
                self.fail("Custom image preview did not finish rendering")
            QTest.qWait(10)
        self.side = self.window.findChild(QScrollArea)

    def bounds(self, widget, parent):
        return QRect(widget.mapTo(parent, QPoint()), widget.size())

    def fixed_controls(self):
        open_button = next(b for b in self.window.findChildren(QToolButton) if b.text() == "Open image…")
        return (open_button, self.window.view, self.window.zoom, self.window.save_button, self.window.print_button)

    def test_long_filename_keeps_sidebar_controls_within_the_viewport(self):
        side_view = self.side.viewport()
        reset = next(b for b in self.side.findChildren(QPushButton) if b.text() == "Reset adjustments")
        for width, height in ((1215, 755), (800, 500), (620, 380)):
            with self.subTest(width=width, height=height):
                self.window.resize(width, height)
                QTest.qWait(30)
                self.assertEqual(self.window.size().toTuple(), (width, height))
                self.assertEqual(self.side.horizontalScrollBar().maximum(), 0)
                self.assertLessEqual(self.side.widget().width(), side_view.width())
                for widget in (self.window.filename, self.window.width.control, self.window.rotate_left,
                               self.window.rotate_right, self.window.rotation, self.window.mode,
                               self.window.darkness.control, self.window.contrast.control, reset):
                    self.side.ensureWidgetVisible(widget, 0, 0)
                    self.assertTrue(side_view.rect().contains(self.bounds(widget, side_view)), widget)
                for widget in self.fixed_controls():
                    self.assertTrue(self.window.rect().contains(self.bounds(widget, self.window)), widget)
                    self.assertEqual(widget.visibleRegion().boundingRect(), widget.rect(), widget)
                self.assertIn(self.path.name, self.window.filename.toolTip())

    def test_zoom_and_scroll_only_move_the_image(self):
        self.window.resize(800, 500)
        QTest.qWait(30)
        widgets = self.fixed_controls() + (self.window.rotation, self.window.width.control)
        original_positions = [self.bounds(widget, self.window) for widget in widgets]
        original_receipt = self.window.receipt
        index = self.window.zoom.findText("200%")
        self.assertGreaterEqual(index, 0)
        self.window.zoom.setCurrentIndex(index)
        QTest.qWait(30)
        for bar in (self.window.preview.horizontalScrollBar(), self.window.preview.verticalScrollBar()):
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(bar.maximum())
        QTest.qWait(30)
        self.assertEqual(original_positions, [self.bounds(widget, self.window) for widget in widgets])
        self.assertEqual(self.side.horizontalScrollBar().value(), 0)
        self.assertEqual(self.side.verticalScrollBar().value(), 0)
        self.window.zoom.setCurrentIndex(self.window.zoom.findData("fit"))
        QTest.qWait(30)
        self.assertEqual(self.window.preview.horizontalScrollBar().maximum(), 0)
        self.assertEqual(self.window.preview.verticalScrollBar().maximum(), 0)
        self.assertIs(self.window.receipt, original_receipt)


if __name__ == "__main__":
    unittest.main()
