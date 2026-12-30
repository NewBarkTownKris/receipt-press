"""Native-dot regressions for independently screened zine panels and reusable projects."""

import base64
import copy
import io
import json
import unittest
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

from thermal_studio.imaging import DPI, HEAD_DOTS, Settings, load_image, render
from thermal_studio.printer import prepare_receipt
from thermal_studio.zine import LABEL_FIELDS, PAGE_HEIGHT, PANEL_BOXES, load_templates, render_project
from thermal_studio.zine_sources import asset_loader

ROOT = Path(__file__).resolve().parents[1]


class ZineTests(unittest.TestCase):
    def test_every_template_label_can_be_replaced_hidden_and_restored(self):
        common = {"header_left", "header_right", "footer_left"}
        expected = {
            "photographic-essay": {"caption_prefix", "entry_heading", "footer_right"},
            "negative-collage": {"footer_right", *(f"badge_{n}" for n in range(1, 4)),
                               *(f"caption_prefix_{n}" for n in range(1, 4))},
            "experimental-typography": {"panel_heading", "footer_right"},
            "contact-sheet": {"footer_right", *(f"frame_{n}" for n in range(1, 7))},
            "collectible-receipt": {"accession_line", "stub_heading", "stub_folio", "stub_code"},
        }
        for kind, page in load_templates().items():
            fields = LABEL_FIELDS[kind]
            self.assertEqual(set(fields), common | expected[kind])
            page.pop("labels", None)  # Version 1 projects originally carried no label settings.
            project = {"version": 1, "pages": [page], "assets": {}}
            resolve = asset_loader(project)
            original = render_project(project, resolve).tobytes()
            page["labels"] = {key: field["default"] for key, field in fields.items()}
            self.assertEqual(render_project(project, resolve).tobytes(), original, kind)
            for key in fields:
                with self.subTest(template=kind, label=key):
                    page["labels"] = {key: ""}
                    hidden = render_project(project, resolve).tobytes()
                    self.assertNotEqual(hidden, original)
                    page["labels"][key] = "X"
                    changed = render_project(project, resolve).tobytes()
                    self.assertNotEqual(changed, original)
                    self.assertNotEqual(changed, hidden)
            page["labels"].clear()
            self.assertEqual(render_project(project, resolve).tobytes(), original, kind)

    def test_custom_folio_follows_page_order_and_receipt_identifiers_stay_in_sync(self):
        pages = load_templates()
        receipt = pages["collectible-receipt"]
        project = {"version": 1, "pages": [pages["photographic-essay"], receipt], "assets": {}}
        resolve = asset_loader(project)
        original = render_project(project, resolve, 1)
        receipt["labels"] = {"header_left": "Back room", "stub_folio": "SHEET {folio}"}
        final = render_project(project, resolve, 1)
        for region in ((50, 114, 462, 130), (24, 627, 487, 677)):
            self.assertEqual(original.crop(region).tobytes(), final.crop(region).tobytes())
        receipt["labels"]["stub_folio"] = "SHEET 02 / 02"
        self.assertEqual(render_project(project, resolve, 1).tobytes(), final.tobytes())
        project["pages"].reverse()
        receipt["labels"]["stub_folio"] = "SHEET {folio}"
        first = render_project(project, resolve, 0)
        receipt["labels"]["stub_folio"] = "SHEET 01 / 02"
        self.assertEqual(render_project(project, resolve, 0).tobytes(), first.tobytes())
        self.assertNotEqual(first.tobytes(), final.tobytes())
        # Every printed column encodes the corresponding hexadecimal digit, high bit first.
        receipt["labels"]["stub_code"] = "12ABCDEF"
        custom = render_project(project, resolve, 0)
        for col, digit in enumerate("12ABCDEF"):
            for row in range(4):
                bit = custom.getpixel((366 + 16 * col, 630 + 10 * row))
                self.assertEqual(bool(bit), not bool(int(digit, 16) & (8 >> row)))
        receipt["labels"]["stub_code"] = "Claim ticket"
        plain = render_project(project, resolve, 0)
        self.assertEqual(plain.crop((360, 626, 485, 668)).getextrema(), (255, 255))

    def test_panel_settings_use_native_dots_and_only_change_their_own_frame(self):
        page = load_templates()["contact-sheet"]
        project = {"version": 1, "assets": {}, "pages": [page]}
        resolve = asset_loader(project)
        # Two of the slots use the same source, but each has its own tone controls.
        panel = page["panels"][0]
        page["panels"][1]["asset"] = panel["asset"]
        before = render_project(project, resolve)
        panel["settings"].update(mode="threshold", threshold=96, auto_levels=False, darkness=0, contrast=100, invert=True)
        after = render_project(project, resolve)
        left, top, right, bottom = PANEL_BOXES["contact-sheet"][0]
        source = ImageOps.invert(resolve(panel["asset"]).convert("L"))
        gray = ImageOps.fit(source, (right - left, bottom - top), method=Image.Resampling.LANCZOS)
        expected = before.copy()
        expected.paste(gray.point(lambda x: 0 if x < 96 else 255, "1"), (left, top))
        self.assertEqual(after.tobytes(), prepare_receipt(expected).tobytes())
        diff = ImageChops.difference(before, after).getbbox()
        self.assertIsNotNone(diff)
        self.assertTrue(left <= diff[0] < diff[2] <= right and top <= diff[1] < diff[3] <= bottom)
        panel["settings"]["mode"] = "sauvola"
        shaded_document = render_project(project, resolve)
        diff = ImageChops.difference(shaded_document, after).getbbox()
        self.assertIsNotNone(diff)
        self.assertTrue(left <= diff[0] < diff[2] <= right and top <= diff[1] < diff[3] <= bottom)

    def test_framing_turns_then_crops_one_panel_before_screening(self):
        left, top, right, bottom = PANEL_BOXES["contact-sheet"][0]
        width, height = right - left, bottom - top
        # These two targets fit at exactly one source pixel per output dot.
        # Build them upright, then undo the requested turn to form the input.
        cases = (
            (90, Image.Transpose.ROTATE_90, (2 * width, height), {"x": 25}, (width // 4, 0)),
            (270, Image.Transpose.ROTATE_270, (width, 2 * height), {"y": 100}, (0, height)),
        )
        for turn, undo, size, anchor, (x, y) in cases:
            with self.subTest(turn=turn, anchor=anchor):
                upright = Image.new("L", size, 200)
                upright.paste(45, (size[0] // 3, 6, size[0] - 20, size[1] - 7))
                upright.paste(210, (12, size[1] // 2, size[0] // 2, size[1] - 14))
                source = upright.transpose(undo)
                page = load_templates()["contact-sheet"]
                panel = page["panels"][0]
                panel["settings"] = {"mode": "threshold", "threshold": 90, "auto_levels": False}
                project = {"version": 1, "assets": {}, "pages": [page]}
                before = render_project(project, lambda _: source)
                panel["framing"] = {"rotation": turn, **anchor}
                after = render_project(project, lambda _: source)
                native_crop = upright.crop((x, y, x + width, y + height))
                expected = before.copy()
                expected.paste(native_crop.point(lambda g: 0 if g < 90 else 255, "1"), (left, top))
                self.assertEqual(after.tobytes(), prepare_receipt(expected).tobytes())
                diff = ImageChops.difference(before, after).getbbox()
                self.assertIsNotNone(diff)
                self.assertTrue(left <= diff[0] < diff[2] <= right and top <= diff[1] < diff[3] <= bottom)

    def test_complete_strip_matches_individual_pages_with_the_same_folios(self):
        project = json.loads((ROOT / "zines/night-shift.zine.json").read_text())
        resolve = asset_loader(project)
        strip = render_project(project, resolve)
        for n in range(len(project["pages"])):
            page = render_project(project, resolve, n)
            cropped = strip.crop((0, n * PAGE_HEIGHT, HEAD_DOTS, (n + 1) * PAGE_HEIGHT))
            self.assertEqual(cropped.tobytes(), page.tobytes())
        self.assertEqual(strip.size, (HEAD_DOTS, PAGE_HEIGHT * 5))

    def test_finished_examples_preserve_every_dot_on_neutral_reimport(self):
        for name in [*load_templates(), "night-shift"]:
            with self.subTest(example=name):
                path = ROOT / "zines" / "examples" / f"{name}.png"
                with Image.open(path) as png:
                    pages = 5 if name == "night-shift" else 1
                    self.assertEqual((png.format, png.mode, png.size), ("PNG", "1", (HEAD_DOTS, PAGE_HEIGHT * pages)))
                    for density in png.info["dpi"]:
                        self.assertAlmostEqual(density, DPI, delta=0.02)
                    reloaded = prepare_receipt(render(load_image(path), Settings(mode="threshold", auto_levels=False)))
                    self.assertEqual(reloaded.tobytes(), png.tobytes())

    def test_portable_project_restores_embedded_photo_without_local_paths(self):
        page = load_templates()["collectible-receipt"]
        patch = Image.new("RGBA", (40, 80), (0, 0, 0, 0))
        patch.paste((255, 255, 255, 255), (10, 10, 30, 70))
        data = io.BytesIO()
        patch.save(data, format="PNG")
        project = {"version": 1, "pages": [page], "assets": {
            "upload-001": "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()
        }}
        page["panels"][0].update(asset="upload-001", caption="Local plate")
        page["panels"][0]["settings"].update(invert=True)
        reopened = json.loads(json.dumps(project))
        self.assertEqual(asset_loader(reopened)("upload-001").tobytes(), patch.tobytes())
        self.assertEqual(render_project(reopened, asset_loader(reopened)).tobytes(),
                         render_project(project, asset_loader(project)).tobytes())
        for invalid in ("file:///etc/passwd", "https://example.com/image.jpg", "data:image/png;base64,?", "data:image/gif;base64,AAAA"):
            broken = copy.deepcopy(project)
            broken["assets"]["upload-001"] = invalid
            with self.subTest(source=invalid), self.assertRaises(ValueError):
                render_project(broken, asset_loader(broken))
