"""Exercise multi-page zine authoring on desktop and mobile against a test server."""

import io
import json
import os
import re
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


class ZineBrowserTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("RECEIPT_PRESS_TEST_URL"), "Set RECEIPT_PRESS_TEST_URL to a test server.")
    def test_edit_panels_save_reopen_and_export_strip(self):
        self.check_zine_workflow(os.environ["RECEIPT_PRESS_TEST_URL"], standalone=False)

    @unittest.skipUnless(os.getenv("THERMAL_ZINE_TEST_URL"), "Set THERMAL_ZINE_TEST_URL to a standalone server.")
    def test_standalone_studio_save_reopen_and_export_strip(self):
        self.check_zine_workflow(os.environ["THERMAL_ZINE_TEST_URL"], standalone=True)

    def check_zine_workflow(self, url, standalone):
        from PIL import Image
        from playwright.sync_api import expect, sync_playwright

        image_data = io.BytesIO()
        Image.linear_gradient("L").save(image_data, "PNG")
        with sync_playwright() as playwright, tempfile.TemporaryDirectory() as tmp:
            browser = playwright.chromium.launch(executable_path=os.getenv("RECEIPT_PRESS_TEST_CHROMIUM"))
            for width, height in ((1280, 850), (320, 640)):
                with self.subTest(width=width), closing(browser.new_context(
                    viewport={"width": width, "height": height}, is_mobile=width < 700, has_touch=width < 700
                )) as context:
                    context.route("**/api/print", lambda route: route.abort())
                    page = context.new_page()
                    page.on("dialog", lambda dialog: dialog.accept())
                    page.goto(url.rstrip("/") + "/")
                    if not standalone:
                        page.get_by_role("link", name="Thermal Zine Studio").click()
                    save_png = page.locator("#save-png")
                    expect(save_png).to_be_enabled()
                    expect(page).to_have_title("Thermal Zine Studio")
                    expect(page.get_by_role("heading", name="Thermal Zine Studio")).to_be_visible()
                    parent_link = page.get_by_role("link", name="Receipt Press image editor")
                    if standalone:
                        expect(parent_link).to_have_count(0)
                    else:
                        expect(parent_link).to_be_visible()
                    credit = page.get_by_role("link", name="Jack Delano, 1942 · Library of Congress")
                    expect(credit).to_have_attribute("href", "https://www.loc.gov/item/2017839423/")
                    self.assertEqual(page.locator("#template option").count(), 5)
                    page.locator("#template").select_option("negative-collage")
                    page.locator("#title").fill("Night inventory")
                    page.locator("#page-labels summary").click()
                    header = page.locator("#label-header_left")
                    footer = page.locator("#label-footer_left")
                    expect(header).to_have_value("DARKROOM  /  TEST PRINT")
                    header.fill("Back room archive")
                    footer.fill("")
                    page.locator("#label-header_right").fill("Trial")
                    page.locator("#reset-label-header_right").click()
                    expect(page.locator("#label-header_right")).to_have_value("{folio}")
                    panel = page.locator("#panel-select")
                    panel.select_option(index=1)
                    page.locator("#panel-file").set_input_files({
                        "name": "sample.png", "mimeType": "image/png", "buffer": image_data.getvalue(),
                    })
                    expect(page.locator("#asset option:checked")).to_have_attribute("value", re.compile("^upload-"))
                    expect(page.locator("#plate-credit")).to_be_hidden()
                    page.locator("#caption").fill("Hand-coated sample")
                    page.locator("#mode").select_option("threshold")
                    page.locator("#threshold").focus()
                    page.locator("#threshold").press("Home")
                    page.locator("#threshold").press("ArrowRight")
                    page.locator("summary").filter(has_text="Image framing").click()
                    page.locator("#panel-rotation").select_option("90")
                    page.locator("#focus-x").focus()
                    page.locator("#focus-x").press("Home")
                    page.locator("#focus-y").focus()
                    page.locator("#focus-y").press("End")
                    panel.select_option(index=0)
                    self.assertNotEqual(page.locator("#caption").input_value(), "Hand-coated sample")
                    expect(page.locator("#panel-rotation")).to_have_value("0")
                    expect(page.locator("#focus-x")).to_have_value("50")
                    panel.select_option(index=1)
                    expect(page.locator("#threshold")).to_have_value("1")
                    expect(page.locator("#caption")).to_have_value("Hand-coated sample")
                    page.locator("#add-page").click()
                    expect(header).to_have_value("DARKROOM  /  TEST PRINT")
                    expect(footer).to_have_value("REASSEMBLED NEGATIVES")
                    page.locator("#template").select_option("collectible-receipt")
                    header_reset = page.locator("#reset-label-header_left")
                    expect(header).to_have_value("NIGHT SHIFT PRESS")
                    expect(header_reset).to_be_disabled()
                    header.fill("MUNICIPAL STORES")
                    expect(header_reset).to_be_enabled()
                    header_reset.click()
                    expect(header).to_have_value("NIGHT SHIFT PRESS")
                    expect(header_reset).to_be_disabled()
                    page.locator("#title").fill("Object file")
                    page.locator("#earlier").click()
                    page.locator("#scope").select_option("strip")
                    expect(page.locator("#proof-image")).to_have_js_property("naturalHeight", 1440)
                    expect(save_png).to_be_enabled()
                    page.locator("#zoom").select_option("200")
                    self.assertTrue(page.evaluate("""() => {
                        const pane = document.querySelector('#viewport');
                        const button = document.querySelector('#save-png').getBoundingClientRect();
                        return document.documentElement.scrollWidth <= innerWidth + 1 &&
                            pane.scrollHeight > pane.clientHeight && button.bottom <= innerHeight + 1;
                    }"""))
                    with page.expect_download() as download:
                        page.locator("#save-project").click()
                    project_file = Path(tmp) / "edition.json"
                    download.value.save_as(project_file)
                    project = json.loads(project_file.read_text())
                    self.assertEqual([p["title"] for p in project["pages"]], ["Object file", "Night inventory"])
                    self.assertEqual(project["pages"][1]["labels"], {"header_left": "Back room archive", "footer_left": ""})
                    self.assertEqual(project["pages"][0]["labels"]["header_left"], "NIGHT SHIFT PRESS")
                    saved_panel = project["pages"][1]["panels"][1]
                    self.assertIn(saved_panel["asset"], project["assets"])
                    self.assertEqual(saved_panel["framing"], {"x": 0, "y": 100, "rotation": 90})
                    self.assertEqual((saved_panel["settings"]["mode"], saved_panel["settings"]["threshold"]),
                                     ("threshold", 1))
                    proof = context.request.get(page.locator("#proof-image").evaluate("image => image.src"))
                    self.assertTrue(proof.ok)
                    with page.expect_download() as download:
                        save_png.click()
                    strip_file = Path(tmp) / "edition.png"
                    download.value.save_as(strip_file)
                    self.assertEqual(strip_file.read_bytes(), proof.body())
                    with Image.open(strip_file) as png:
                        self.assertEqual((png.mode, png.size), ("1", (512, 1440)))
                        self.assertEqual(png.crop((20, 720 + 688, 320, 1440)).getextrema(), (255, 255))
                    page.reload()
                    expect(page.locator("#open-project")).to_be_enabled()
                    page.locator("#project-file").set_input_files(str(project_file))
                    expect(page.locator("#page-select option")).to_have_count(2)
                    page.locator("#page-select").select_option(index=1)
                    page.locator("#page-labels summary").click()
                    expect(header).to_have_value("Back room archive")
                    expect(footer).to_have_value("")
                    page.locator("#reset-label-footer_left").click()
                    expect(footer).to_have_value("REASSEMBLED NEGATIVES")
                    panel.select_option(index=1)
                    expect(page.locator("#caption")).to_have_value("Hand-coated sample")
                    expect(page.locator("#threshold")).to_have_value("1")
                    page.locator("summary").filter(has_text="Image framing").click()
                    expect(page.locator("#panel-rotation")).to_have_value("90")
                    expect(page.locator("#focus-x")).to_have_value("0")
                    expect(page.locator("#focus-y")).to_have_value("100")
                    expect(save_png).to_be_enabled()
            browser.close()
