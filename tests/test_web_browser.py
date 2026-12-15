"""Opt-in Chromium verification against a running Receipt Press test server."""

import io
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


@unittest.skipUnless(os.getenv("RECEIPT_PRESS_TEST_URL"), "Set RECEIPT_PRESS_TEST_URL to a configured test server.")
class BrowserWorkflowTests(unittest.TestCase):
    def test_upload_rotate_invert_and_export_on_desktop_and_phone(self):
        from PIL import Image
        from playwright.sync_api import expect, sync_playwright

        # A dark left half becomes the top half after one clockwise turn.
        source = Image.new("RGB", (128, 64), "white")
        source.paste("black", (0, 0, 64, 64))
        upload = io.BytesIO()
        source.save(upload, format="PNG")
        filename = "unbrokenfilename" * 8 + ".png"

        with sync_playwright() as playwright, tempfile.TemporaryDirectory() as directory:
            browser = playwright.chromium.launch(executable_path=os.getenv("RECEIPT_PRESS_TEST_CHROMIUM"))
            for width, height in ((1280, 850), (390, 844), (320, 640)):
                with self.subTest(width=width), closing(browser.new_context(
                    viewport={"width": width, "height": height}, is_mobile=width < 700, has_touch=width < 700
                )) as context:
                    attempted_prints = []

                    def block_print(route):
                        attempted_prints.append(route.request.url)
                        route.abort()

                    context.route("**/api/print", block_print)
                    page = context.new_page()
                    page.goto(os.environ["RECEIPT_PRESS_TEST_URL"])
                    expect(page.locator("#print")).to_be_enabled()
                    page.locator("#file").set_input_files({
                        "name": filename, "mimeType": "image/png", "buffer": upload.getvalue()
                    })
                    expect(page.locator("#source-name")).to_have_text(filename)
                    expect(page.locator("#print")).to_have_text("Print image")
                    invert = page.get_by_role("checkbox", name="Invert tones")
                    expect(invert).not_to_be_checked()
                    invert.check()
                    page.locator("#right").click()
                    expect(page.locator("#rotation")).to_have_value("90")
                    expect(page.locator("#paper img")).to_have_js_property("naturalHeight", 1024)
                    expect(page.locator("#print")).to_be_enabled()

                    # Zoom the uploaded proof and verify that only the preview can
                    # overflow horizontally, with its toolbar and primary actions accessible.
                    page.locator("#zoom").select_option("200")
                    self.assertTrue(page.evaluate("""() => {
                        const settings = document.querySelector('.settings');
                        const stage = document.getElementById('viewport');
                        const visible = ['open', 'view', 'zoom', 'save', 'print'].every(id => {
                            const b = document.getElementById(id).getBoundingClientRect();
                            return b.width > 0 && b.left >= -1 && b.right <= innerWidth + 1
                                && b.top >= -1 && b.bottom <= innerHeight + 1;
                        });
                        return visible && stage.scrollHeight > stage.clientHeight
                            && settings.scrollWidth <= settings.clientWidth + 1
                            && document.documentElement.scrollWidth <= innerWidth + 1;
                    }"""))

                    picture = page.locator("#paper img")
                    displayed = context.request.get(picture.evaluate("image => image.src"))
                    self.assertTrue(displayed.ok)
                    page.locator("#view").select_option("original")
                    expect(picture).to_have_attribute("alt", "Original image at the selected print size")
                    original = context.request.get(picture.evaluate("image => image.src"))
                    self.assertTrue(original.ok)
                    with Image.open(io.BytesIO(original.body())) as unaltered:
                        self.assertEqual(unaltered.getpixel((256, 128)), (0, 0, 0))
                        self.assertEqual(unaltered.getpixel((256, 896)), (255, 255, 255))
                    with page.expect_download() as pending:
                        page.locator("#save").click()
                    path = Path(directory) / f"receipt-{width}.png"
                    pending.value.save_as(path)
                    self.assertEqual(path.read_bytes(), displayed.body())
                    with Image.open(path) as exported:
                        self.assertEqual((exported.mode, exported.size), ("1", (512, 1024)))
                        self.assertEqual(exported.getpixel((256, 128)), 255)
                        self.assertEqual(exported.getpixel((256, 896)), 0)
                    page.reload()
                    expect(invert).to_be_checked()
                    page.get_by_role("button", name="Reset adjustments").click()
                    expect(invert).not_to_be_checked()
                    page.reload()
                    expect(page.locator("#print")).to_be_enabled()
                    expect(invert).not_to_be_checked()
                    self.assertFalse(attempted_prints)
            browser.close()


if __name__ == "__main__":
    unittest.main()
