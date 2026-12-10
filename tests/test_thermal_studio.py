"""Exercise the desktop image workflow with an offscreen display and a fake spooler."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PIL import Image
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QToolButton
except ModuleNotFoundError:
    raise unittest.SkipTest("Receipt Press workflow tests require the desktop Pillow and PySide6 installations.")

from thermal_studio.imaging import Settings, render
from thermal_studio.printer import prepare_receipt
from thermal_studio.window import Studio


class DesktopWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test-receipt-press", "-platform", "offscreen"])

    def wait_for(self, condition):
        deadline = time.monotonic() + 5
        while not condition():
            if time.monotonic() > deadline:
                self.fail("Timed out waiting for the desktop workflow")
            QTest.qWait(10)

    def test_turns_and_typed_angle_apply_to_the_image_and_export(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = Image.new("RGB", (120, 60), "white")
        source.paste("black", (0, 0, 60, 60))
        image_path = folder / "horizontal.png"
        source.save(image_path)
        prefs = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        with patch("thermal_studio.window.QSettings", return_value=prefs):
            window = Studio(image_path)
        self.addCleanup(window.close)
        window.show()
        self.wait_for(window.print_button.isEnabled)

        window.rotate_left.click()
        self.assertEqual(window.rotation.value(), -90)
        self.wait_for(window.print_button.isEnabled)
        self.assertEqual(window.receipt.size, (512, 1024))
        self.assertEqual(window.receipt.getpixel((256, 128)), 255)
        self.assertEqual(window.receipt.getpixel((256, 896)), 0)

        window.rotate_left.click()
        self.assertEqual(abs(window.rotation.value()), 180)
        window.rotate_left.click()
        self.assertEqual(window.rotation.value(), 90)
        self.wait_for(window.print_button.isEnabled)
        self.assertEqual(window.receipt.getpixel((256, 128)), 0)
        self.assertEqual(window.receipt.getpixel((256, 896)), 255)

        window.rotate_right.click()
        self.assertEqual(abs(window.rotation.value()), 180)
        window.rotate_right.click()
        self.assertEqual(window.rotation.value(), -90)
        window.rotation.setFocus()
        window.rotation.selectAll()
        QTest.keyClicks(window.rotation, "17" + window.rotation.locale().decimalPoint() + "5")
        QTest.keyClick(window.rotation, Qt.Key.Key_Return)
        self.assertEqual(window.rotation.value(), 17.5)
        self.wait_for(window.print_button.isEnabled)
        expected = prepare_receipt(render(source, Settings(rotation=17.5)))
        self.assertEqual(window.preview.picture.size().toTuple(), expected.size)
        self.assertEqual(bytes(window.preview.picture.constBits()), expected.convert("L").tobytes())
        window.view.setCurrentIndex(1)
        self.assertEqual(window.preview.picture.size().toTuple(), expected.size)
        # The top-left corner of the white backing and the rotated black half are distinct.
        for x, y, level in ((48, 12, 255), (150, expected.height // 2, 0)):
            self.assertEqual(expected.getpixel((x, y)), level)
            self.assertEqual(window.preview.picture.pixelColor(x, y).red(), level)
        output = folder / "rotated.png"
        with patch("thermal_studio.window.QFileDialog.getSaveFileName", return_value=(str(output), "")):
            window.save_button.click()
        with Image.open(output) as saved:
            self.assertEqual((saved.size, saved.tobytes()), (expected.size, expected.tobytes()))

        new_path = folder / "new.png"
        source.save(new_path)
        window.open_path(new_path)
        self.assertEqual(window.rotation.value(), 0)
        self.wait_for(window.print_button.isEnabled)
        self.assertEqual(window.receipt.size, (512, 256))

    def test_open_adjust_export_and_print_share_the_final_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            image_path = Path(folder) / "logo.png"
            saved_path = Path(folder) / "output.png"
            source = Image.new("L", (256, 32), 255)
            source.paste(177, (100, 8, 155, 16))
            # These two ink dots trigger the Epson driver's special byte-pair handling.
            source.putpixel((3, 0), 0)
            source.putpixel((13, 0), 0)
            source.save(image_path)
            temporary_settings = QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
            with patch("thermal_studio.window.QSettings", return_value=temporary_settings):
                window = Studio()
            window.show()
            try:
                with patch("thermal_studio.window.QFileDialog.getOpenFileName", return_value=(str(image_path), "")):
                    open_button = next(b for b in window.findChildren(QToolButton) if b.text() == "Open image…")
                    open_button.click()
                self.wait_for(window.print_button.isEnabled)
                self.assertEqual(window.path, image_path)
                window.mode.setCurrentIndex(window.mode.findData("threshold"))
                window.auto.setChecked(False)
                window.width.control.setValue(45)
                window.width.control.setValue(50)
                window.threshold.control.setValue(183)
                self.assertFalse(window.print_button.isEnabled())
                self.assertFalse(window.save_button.isEnabled())

                raw = render(source, Settings(scale_percent=50, mode="threshold", threshold=183, auto_levels=False))
                expected = prepare_receipt(raw)
                self.assertNotEqual(raw.tobytes(), expected.tobytes())
                self.wait_for(window.print_button.isEnabled)
                self.assertEqual(window.preview.picture.size().toTuple(), expected.size)
                self.assertEqual(bytes(window.preview.picture.constBits()), expected.convert("L").tobytes())

                window.view.setCurrentIndex(1)  # Saving while comparing the original must still export the proof.
                with patch("thermal_studio.window.QFileDialog.getSaveFileName", return_value=(str(saved_path), "")):
                    window.save_button.click()
                with Image.open(saved_path) as saved:
                    self.assertEqual((saved.mode, saved.size, saved.tobytes()), ("1", expected.size, expected.tobytes()))
                    self.assertAlmostEqual(saved.info["dpi"][0], 180, delta=0.1)

                submitted = threading.Event()
                release = threading.Event()

                def queue_image(image):
                    submitted.set()
                    release.wait(5)
                    return "TM-Receipt-17"

                with patch("thermal_studio.window.print_receipt", side_effect=queue_image) as spool:
                    try:
                        window.print_button.click()
                        self.assertTrue(submitted.wait(2))
                        self.assertFalse(window.print_button.isEnabled())
                        window.submit()  # The print shortcut also uses this slot.
                    finally:
                        release.set()
                    self.wait_for(lambda: not window.printing)
                    spool.assert_called_once()
                    queued = spool.call_args.args[0]
                    self.assertEqual((queued.mode, queued.size, queued.tobytes()), ("1", expected.size, expected.tobytes()))
                    self.assertIn("TM-Receipt-17", window.feedback.text())
                    self.assertEqual(window.view.currentIndex(), 0)
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main()
