"""Verify the dotted output and spool submission without contacting a printer."""

import io
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PIL import Image
except ModuleNotFoundError:
    raise unittest.SkipTest("Receipt Press tests require the desktop Pillow package.")

from thermal_studio import printer


class ReceiptEncodingTests(unittest.TestCase):
    def test_each_preview_row_becomes_one_printed_row_across_band_boundaries(self):
        image = Image.new("1", (512, 513), 255)
        for y in range(image.height):
            image.putpixel((y % 512, y), 0)
        stream = io.BytesIO(printer.encode_receipt(image))
        self.assertEqual(stream.read(9), b"\x1b=\x01\x1b@\x1dP\xb4\xb4")
        raster = bytearray()
        for rows in (256, 256, 1):
            self.assertEqual(stream.read(7), b"\x1b$\0\0\x1d8L")
            self.assertEqual(struct.unpack("<I", stream.read(4)), (10 + 64 * rows,))
            self.assertEqual(stream.read(6), bytes((48, 112, 48, 1, 1, 49)))
            self.assertEqual(struct.unpack("<HH", stream.read(4)), (512, rows))
            raster.extend(stream.read(rows * 64))
            self.assertEqual(stream.read(7), b"\x1d(L\x02\x0002")
        # The first black pixel is bit 7; the last black pixel in row 511 is bit 0.
        self.assertEqual(raster[0], 0x80)
        self.assertEqual(raster[511 * 64 + 63], 1)
        self.assertEqual(raster, image.tobytes("raw", "1;I"))
        self.assertEqual(stream.read(), b"\x1bJ\x00\x1dVB\x00")

    def test_epson_realtime_protection_is_shared_with_preview_and_idempotent(self):
        dots = bytearray(128)
        dots[:6] = bytes.fromhex("1004 1005 1014")
        dots[63:65] = bytes.fromhex("1b3d")  # Spans two scanlines.
        image = Image.frombytes("1", (512, 2), bytes(dots), "raw", "1;I")
        printable = printer.prepare_receipt(image)
        expected = bytearray(dots)
        expected[:6] = bytes.fromhex("3004 3005 3014")
        expected[63:65] = bytes.fromhex("3b3d")
        self.assertEqual(image.tobytes("raw", "1;I"), dots)
        self.assertEqual(printable.tobytes("raw", "1;I"), expected)
        self.assertIs(printer.prepare_receipt(printable), printable)
        self.assertIn(bytes(expected), printer.encode_receipt(image))
        self.assertEqual(printer.encode_receipt(printable), printer.encode_receipt(image))

    def test_incorrect_width_or_pixel_format_is_rejected_before_spooling(self):
        with patch.object(printer.subprocess, "run") as run:
            for image in (Image.new("1", (504, 1)), Image.new("L", (512, 1))):
                with self.assertRaises(ValueError):
                    printer.print_receipt(image)
            run.assert_not_called()


class ReceiptSubmissionTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("1", (512, 20), 255)
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}))
        self.config = Path(folder) / "receipt-press" / "printer.ini"
        self.config.parent.mkdir()
        self.config.write_text("[printer]\nqueue = TM-Receipt\nserver = print.example:631\nname = Print server\n")

    def test_only_native_graphics_go_to_remote_queue_in_one_raw_job(self):
        reply = subprocess.CompletedProcess([], 0, b"request id is TM-Receipt-42 (0 file(s))\n", b"")
        with patch.object(printer.subprocess, "run", return_value=reply) as run:
            self.assertEqual(printer.print_receipt(self.image), "TM-Receipt-42")
        args, kwargs = run.call_args
        self.assertEqual(args[0][:7], ["lp", "-h", "print.example:631", "-d", "TM-Receipt", "-n", "1"])
        self.assertIn("raw", args[0])
        self.assertEqual(args[0][-1], "-")
        self.assertEqual(kwargs["input"], printer.encode_receipt(self.image))

    def test_local_server_and_optional_display_name(self):
        self.config.write_text("[printer]\nqueue = Local-TM\n")
        self.assertEqual(printer.load_destination().name, "Local-TM")
        reply = subprocess.CompletedProcess([], 0, b"request id is Local-TM-2 (0 file(s))\n", b"")
        with patch.object(printer.subprocess, "run", return_value=reply) as run:
            self.assertEqual(printer.print_receipt(self.image), "Local-TM-2")
        self.assertEqual(run.call_args.args[0][:3], ["lp", "-d", "Local-TM"])
        self.assertNotIn("-h", run.call_args.args[0])

    def test_missing_or_invalid_configuration_does_not_submit(self):
        self.config.unlink()
        with patch.object(printer.subprocess, "run") as run:
            for content in (None, "queue = Local-TM", "[printer]\nserver = print.example\n",
                            "[printer]\nqueue = Bad Queue\n", "[printer]\nqueue = TM\nserver = -d\n"):
                with self.subTest(content=content):
                    if content is not None:
                        self.config.write_text(content)
                    with self.assertRaisesRegex(ValueError, r"printer\.ini"):
                        printer.print_receipt(self.image)
            run.assert_not_called()

    def test_rejection_and_indeterminate_submissions_are_not_retried(self):
        cases = (
            (subprocess.CompletedProcess([], 1, b"", b"lp: Host is down"), "Host is down"),
            (subprocess.CompletedProcess([], 0, b"", b""), "before printing again"),
            (subprocess.TimeoutExpired("lp", 30), "Print server.*before printing again"),
            (FileNotFoundError("lp"), "CUPS client tools"),
        )
        for result, message in cases:
            with self.subTest(message=message), patch.object(printer.subprocess, "run") as run:
                if isinstance(result, Exception):
                    run.side_effect = result
                else:
                    run.return_value = result
                with self.assertRaisesRegex(RuntimeError, message):
                    printer.print_receipt(self.image)
                run.assert_called_once()
