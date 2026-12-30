"""Exercise multi-page zine authoring on desktop and mobile against a test server."""

import base64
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
                        expect(save_png).to_have_text("Export PNG")
                        expect(page.locator("#print")).to_be_hidden()
                        expect(page.locator("#add-to-queue")).to_be_enabled()
                    else:
                        expect(parent_link).to_be_visible()
                        expect(page.locator("#add-to-queue")).to_be_hidden()
                        # The integrated editor still submits its current proof through its
                        # configured server. Intercept the request before it leaves Chromium.
                        def simulate_queue(route):
                            route.fulfill(json={"job_id": "offline-1"})

                        context.route("**/api/print", simulate_queue)
                        with page.expect_request("**/api/print") as submission:
                            page.locator("#print").click()
                        self.assertIn("proof_id", submission.value.post_data_json)
                        expect(page.locator("#status")).to_have_text("Queued · offline-1")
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

    @unittest.skipUnless(os.getenv("THERMAL_ZINE_TEST_URL"), "Set THERMAL_ZINE_TEST_URL to a standalone server.")
    def test_visitor_queue_retains_original_pages_and_prints_in_order(self):
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.getenv("RECEIPT_PRESS_TEST_CHROMIUM"))
            for width, height in ((1280, 850), (320, 640)):
                with self.subTest(width=width), closing(browser.new_context(
                    viewport={"width": width, "height": height}, is_mobile=width < 700, has_touch=width < 700
                )) as context:
                    server_prints = []

                    def block_printer(route):
                        server_prints.append(route.request.url)
                        route.abort()

                    context.route("**/api/print", block_printer)
                    context.add_init_script("""window.print = () => {
                        window.printedQueue = document.querySelector('#queue-print-pages').cloneNode(true);
                    };""")
                    page = context.new_page()
                    page.on("dialog", lambda dialog: dialog.accept())
                    page.goto(os.environ["THERMAL_ZINE_TEST_URL"])
                    add = page.locator("#add-to-queue")
                    count = page.locator("#queue-count")
                    items = page.locator("#queue-list li")
                    expect(add).to_be_enabled()

                    expected_pngs = []
                    for number in (1, 2):
                        if number == 2:
                            page.locator("#add-page").click()
                            page.locator("#scope").select_option("strip")
                        page.locator("#title").fill(f"Archive proof {number}")
                        expect(add).to_be_enabled()
                        image = page.locator("#proof-image")
                        expect(image).to_have_js_property("naturalHeight", 720 * number)
                        proof = context.request.get(image.evaluate("img => img.src"))
                        self.assertTrue(proof.ok)
                        expected_pngs.append(proof.body())
                        add.click()
                        expect(count).to_have_text(str(number))

                    # A second visitor to the same server starts with their own empty queue.
                    with closing(browser.new_context()) as other_visitor:
                        other_page = other_visitor.new_page()
                        other_page.goto(os.environ["THERMAL_ZINE_TEST_URL"])
                        other_page.locator("#open-queue").click()
                        expect(other_page.locator("#queue-message")).to_have_text("Your print queue is empty.")
                        expect(other_page.locator("#print-queue")).to_be_disabled()

                    page.locator("#title").fill("Changed after both snapshots")
                    expect(add).to_be_enabled()
                    page.reload()
                    expect(count).to_have_text("2")
                    page.locator("#open-queue").click()
                    expect(items).to_have_count(2)
                    for index, png in enumerate(expected_pngs):
                        thumbnail = items.nth(index).locator("img")
                        encoded = thumbnail.get_attribute("src").split(",", 1)[1]
                        self.assertEqual(base64.b64decode(encoded), png)
                    self.assertTrue(page.evaluate("""() => {
                        const dialog = document.querySelector('#queue-dialog');
                        const print = document.querySelector('#print-queue').getBoundingClientRect();
                        return document.documentElement.scrollWidth <= innerWidth + 1 &&
                            dialog.scrollWidth <= dialog.clientWidth + 1 &&
                            print.left >= 0 && print.right <= innerWidth + 1;
                    }"""))

                    # Inspect exactly what the dialog would print, with real print CSS applied.
                    # Cloning the pages at window.print() keeps this independent of cleanup timing.
                    page.locator("#print-queue").click()
                    page.wait_for_function("Boolean(window.printedQueue)")
                    page.emulate_media(media="print")
                    expect(page.locator("html")).to_have_css("background-color", "rgb(255, 255, 255)")
                    sheets = page.evaluate("""() => {
                        const live = document.querySelector('#queue-print-pages');
                        const snapshot = window.printedQueue;
                        live.replaceWith(snapshot);
                        const result = Array.from(snapshot.querySelectorAll('.print-page'), sheet => {
                            const image = sheet.querySelector('img');
                            const box = sheet.getBoundingClientRect();
                            const imageBox = image.getBoundingClientRect();
                            return [box.width, box.height, imageBox.y - box.y, image.src];
                        });
                        snapshot.replaceWith(live);
                        return result;
                    }""")
                    page.emulate_media(media="screen")
                    self.assertEqual(len(sheets), 3)
                    for (w, h, offset, src), (png, page_offset) in zip(
                        sheets, ((expected_pngs[0], 0), (expected_pngs[1], 0), (expected_pngs[1], 720)), strict=True
                    ):
                        self.assertAlmostEqual(w, 512 * 96 / 180, delta=0.1)
                        self.assertAlmostEqual(h, 720 * 96 / 180, delta=0.1)
                        self.assertAlmostEqual(offset, -page_offset * 96 / 180, delta=0.1)
                        self.assertEqual(base64.b64decode(src.split(",", 1)[1]), png)

                    expect(count).to_have_text("2")  # Opening or cancelling a print dialog keeps the jobs.
                    items.first.get_by_role("button", name="Remove", exact=False).click()
                    expect(items).to_have_count(1)
                    remaining = items.first.locator("img").get_attribute("src")
                    self.assertEqual(base64.b64decode(remaining.split(",", 1)[1]), expected_pngs[1])
                    items.first.get_by_role("button", name="Remove", exact=False).click()
                    expect(page.locator("#print-queue")).to_be_disabled()
                    expect(count).to_have_text("0")
                    self.assertFalse(server_prints)
            browser.close()
