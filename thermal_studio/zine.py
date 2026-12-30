"""Compose native-dot archive pages from editable Receipt Press zine projects."""

import argparse
from functools import lru_cache
import json
from pathlib import Path
import re
import zlib

from PIL import Image, ImageDraw, ImageFont

from .imaging import DPI, HEAD_DOTS, MAX_HEIGHT, MODE_NAMES, Settings, render_panel
from .bitmap import prepare_receipt


PAGE_HEIGHT = 720
MAX_PAGES = 12
TEMPLATE_DIR = Path(__file__).with_name("zine_templates")

# Coordinates are print dots. Each image is cropped and screened at its
# final frame size, so adjacent photographs never share error-diffusion state.
PANEL_BOXES = {
    "photographic-essay": [(20, 118, 492, 416), (20, 478, 242, 629)],
    "negative-collage": [(23, 162, 310, 387), (280, 213, 488, 421), (52, 390, 461, 521)],
    "experimental-typography": [(18, 311, 494, 396), (315, 454, 494, 622)],
    "contact-sheet": [(x, y, x + 216, y + 107) for y in (166, 337, 508) for x in (29, 269)],
    "collectible-receipt": [(50, 135, 462, 420)],
}
SETTING_LIMITS = {"darkness": (-100, 100), "contrast": (50, 200), "threshold": (0, 255)}


def _field(label, default, max_length):
    return {"label": label, "default": default, "max_length": max_length}


def _headers(left, right):
    return {"header_left": _field("Left header", left, 48),
            "header_right": _field("Right header", right, 24)}


def _footers(left):
    return {"footer_left": _field("Left footer", left, 56),
            "footer_right": _field("Right footer", "{folio}", 24)}


# The same catalog supplies printed defaults, import limits and the web form.
# Projects only need to store the labels that the author has overridden.
LABEL_FIELDS = {
    "photographic-essay": {
        **_headers("MUNICIPAL FREIGHT ARCHIVE", "FIELD NOTES"),
        "caption_prefix": _field("First caption prefix", "A.", 4),
        "entry_heading": _field("Field entry heading", "B.   FIELD ENTRY", 40),
        **_footers("FIELD NOTEBOOK   /   PHOTO ESSAY"),
    },
    "negative-collage": {
        **_headers("DARKROOM  /  TEST PRINT", "{folio}"),
        **{f"badge_{i}": _field(f"Scrap {i} badge", f"{i:02d}", 4) for i in range(1, 4)},
        **{f"caption_prefix_{i}": _field(f"Caption {i} prefix", f"{i:02d}/", 6) for i in range(1, 4)},
        **_footers("REASSEMBLED NEGATIVES"),
    },
    "experimental-typography": {
        **_headers("TRANSMISSION STUDY", "{folio}"),
        "panel_heading": _field("First image heading", "A   /   TRANSMIT", 56),
        **_footers("B   /   RETURN CHANNEL"),
    },
    "contact-sheet": {
        **_headers("NEGATIVE FILE", "CONTACT PROOF"),
        **{f"frame_{i}": _field(f"Frame {i} tag", f"{i:02d}", 4) for i in range(1, 7)},
        **_footers("SILVER FILE    /    EXPOSURES 1–6"),
    },
    "collectible-receipt": {
        **_headers("MUNICIPAL STORES", "OBJECT RECEIPT"),
        "accession_line": _field("Accession line", "ACCESSION {serial}", 56),
        "stub_heading": _field("Claim stub heading", "CLAIM CHECK", 40),
        "stub_folio": _field("Right stub label", "{folio}", 24),
        "stub_code": _field("Claim stub code", "{serial}", 24),
        "footer_left": _field("Footer", "KEEP WITH OBJECT", 56),
    },
}


def load_templates():
    """Return fresh editable pages, in publication order."""
    return {
        kind: json.loads((TEMPLATE_DIR / f"{kind}.json").read_text(encoding="utf-8"))["pages"][0]
        for kind in PANEL_BOXES
    }


def _text_field(data, key, limit):
    value = data.get(key)
    if not isinstance(value, str) or len(value) > limit or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", value):
        raise ValueError(f"Enter up to {limit} characters for {key}.")


def validate_page(page):
    if not isinstance(page, dict):
        raise ValueError("Expected an editable zine page.")
    kind = page.get("template")
    if not isinstance(kind, str) or kind not in PANEL_BOXES:
        raise ValueError("Choose a zine template.")
    _text_field(page, "title", 64)
    _text_field(page, "subtitle", 160)
    labels = page.get("labels", {})
    if not isinstance(labels, dict) or labels.keys() - LABEL_FIELDS[kind].keys():
        raise ValueError("Choose labels supported by this page template.")
    for key, value in labels.items():
        limit = LABEL_FIELDS[kind][key]["max_length"]
        if (not isinstance(value, str) or len(value) > limit or
                re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]", value)):
            raise ValueError(f"Enter up to {limit} characters on one line for {key}.")
    panels = page.get("panels")
    if not isinstance(panels, list) or len(panels) != len(PANEL_BOXES[kind]):
        raise ValueError(f"This template has {len(PANEL_BOXES[kind])} image panels.")
    for panel in panels:
        if not isinstance(panel, dict) or not isinstance(panel.get("asset"), str) or not re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", panel["asset"]
        ):
            raise ValueError("Choose a valid image for every panel.")
        _text_field(panel, "caption", 72)
        framing = panel.get("framing", {})
        if not isinstance(framing, dict) or framing.keys() - {"x", "y", "rotation"}:
            raise ValueError("Unexpected image framing controls.")
        for axis in ("x", "y"):
            anchor = framing.get(axis, 50)
            if type(anchor) is not int or not 0 <= anchor <= 100:
                raise ValueError("Crop positions must be whole percentages from 0 to 100.")
        turn = framing.get("rotation", 0)
        if type(turn) is not int or turn not in (0, 90, 180, 270):
            raise ValueError("Rotate a zine panel by 0, 90, 180 or 270 degrees.")
        settings = panel.get("settings")
        allowed = {"mode", "auto_levels", "invert", *SETTING_LIMITS}
        if not isinstance(settings, dict) or settings.keys() - allowed:
            raise ValueError("Unexpected panel settings.")
        if settings.get("mode", "photo") not in MODE_NAMES:
            raise ValueError("Choose a supported halftone for each image.")
        for name in ("auto_levels", "invert"):
            if name in settings and type(settings[name]) is not bool:
                raise ValueError(f"{name} must be true or false.")
        for name, (low, high) in SETTING_LIMITS.items():
            if name in settings and (type(settings[name]) is not int or not low <= settings[name] <= high):
                raise ValueError(f"{name} must be a whole number from {low} to {high}.")


def validate_project(project):
    if not isinstance(project, dict) or type(project.get("version")) is not int or project["version"] != 1:
        raise ValueError("Expected a version 1 Receipt Press zine project.")
    pages = project.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
        raise ValueError(f"A zine must contain between 1 and {MAX_PAGES} pages.")
    assets = project.get("assets")
    if not isinstance(assets, dict):
        raise ValueError("Expected a project image collection.")
    for page in pages:
        validate_page(page)
        for panel in page["panels"]:
            key = panel["asset"]
            if key not in assets and not re.fullmatch(r"frame-0[1-6]", key):
                raise ValueError("A panel references an unknown image.")


@lru_cache(maxsize=180)
def _font(face, size):
    return ImageFont.truetype(Path(__file__).with_name("zine_fonts") / f"DejaVu{face}.ttf", size)


def _wrap(paragraphs, face, width):
    """Keep deliberate line breaks; wrap words and split oversized tokens."""
    lines = []
    for paragraph in paragraphs:
        line = ""
        for word in paragraph.split():
            candidate = f"{line} {word}" if line else word
            if face.getlength(candidate) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            line = ""
            for ch in word:
                if line and face.getlength(line + ch) > width:
                    lines.append(line)
                    line = ""
                line += ch
        lines.append(line)
    return lines


class _Page:
    """Typeset and paste directly on the head's native one-bit grid."""

    def __init__(self, data, load_asset, number, count):
        self.image = Image.new("1", (HEAD_DOTS, PAGE_HEIGHT), 255)
        self.ink = ImageDraw.Draw(self.image)
        self.data = data
        self.load_asset = load_asset
        self.folio = f"{number:02d} / {count:02d}"
        self.serial = None

    def label_value(self, key):
        default = LABEL_FIELDS[self.data["template"]][key]["default"]
        value = self.data.get("labels", {}).get(key, default).replace("{folio}", self.folio)
        return value.replace("{serial}", self.serial) if self.serial is not None else value

    def label(self, key, box, *, size=14, face="SansMono", color=0, right=False):
        """Fit single-line type to its own slot, preserving alignment and native pixels."""
        text = self.label_value(key)
        if not text.strip():
            return
        left, top, end_x, end_y = box
        width, height = end_x - left, end_y - top
        anchor = "rt" if right else "lt"
        for pixels in range(size, 5, -1):
            font = _font(face, pixels)
            x0, y0, x1, y1 = font.getbbox(text, mode="1", anchor=anchor)
            if x1 - x0 <= width and y1 - y0 <= height:
                break
        if x1 <= x0 or y1 <= y0:
            return
        mask = Image.new("1", (x1 - x0, y1 - y0))
        ImageDraw.Draw(mask).text((-x0, -y0), text, font=font, anchor=anchor, fill=255)
        # Stacked combining marks can exceed the height even at the minimum size.
        mask.thumbnail((width, height), Image.Resampling.NEAREST)
        x = min(max(left, (end_x if right else left) + x0), end_x - mask.width)
        y = min(max(top, top + y0), end_y - mask.height)
        self.image.paste(color, (x, y, x + mask.width, y + mask.height), mask)

    def text(self, box, text, face="SansMono", size=17, color=0):
        """Fit editable text before rasterization; ordinary copy stays at the design size."""
        left, top, right, bottom = box
        if not text.strip():
            return
        # Preserve intentional breaks and one blank line between paragraphs.
        # A pocket-sized caption can hold only a handful of explicit lines:
        # wrap the excess as prose so the last line of copy is still printable.
        paragraphs = re.split(r"\r\n?|\n", text.strip())
        paragraphs = [line for i, line in enumerate(paragraphs)
                      if line.strip() or i == 0 or paragraphs[i - 1].strip()]
        limit = max(1, (bottom - top) // 10)
        if len(paragraphs) > limit:
            paragraphs = paragraphs[:limit - 1] + [" ".join(paragraphs[limit - 1:])]
        for px in range(size, 3, -1):
            font = _font(face, px)
            lines = _wrap(paragraphs, font, right - left - 2)
            heights = [font.getbbox(line, anchor="lt")[3] if line else max(2, px // 2) for line in lines]
            gap = max(2, px // 6)
            if sum(heights) + gap * (len(lines) - 1) <= bottom - top:
                break
        for line, height in zip(lines, heights):
            self.ink.text((left + 1, top), line, font=font, anchor="lt", fill=color)
            top += height + gap

    def panel(self, index):
        panel = self.data["panels"][index]
        left, top, right, bottom = PANEL_BOXES[self.data["template"]][index]
        image = self.load_asset(panel["asset"])
        tones = panel["settings"]
        defaults = {"auto_levels": False} if tones.get("mode") == "sauvola" else {}
        settings = Settings(**(defaults | tones))
        dots = render_panel(image, (right - left, bottom - top), settings, **panel.get("framing", {}))
        self.image.paste(dots, (left, top))

    def caption(self, index, box, **style):
        self.text(box, self.data["panels"][index]["caption"], **style)

    def rule(self, y, *, left=20, right=492, width=1):
        self.ink.line((left, y, right - 1, y), fill=0, width=width)

    def folio_line(self):
        self.rule(682, width=2)
        self.label("footer_left", (20, 691, 352, 716), size=13)
        self.label("footer_right", (358, 691, 492, 716), size=13, right=True)


def _essay(p):
    p.label("header_left", (20, 15, 314, 36))
    p.label("header_right", (320, 15, 492, 36), right=True)
    p.rule(38, width=3)
    p.text((18, 49, 494, 109), p.data["title"], "Serif-Bold", 49)
    p.panel(0)
    p.label("caption_prefix", (20, 427, 49, 465), size=16)
    p.caption(0, (52, 427, 492, 465), size=16)
    p.rule(468)
    p.panel(1)
    p.caption(1, (20, 638, 242, 676), size=14)
    p.label("entry_heading", (260, 483, 492, 508), size=13)
    p.text((259, 511, 491, 674), p.data["subtitle"], "Serif", 21)
    p.folio_line()


def _negative(p):
    p.label("header_left", (20, 16, 314, 37))
    p.label("header_right", (320, 16, 492, 37), right=True)
    p.rule(39)
    p.text((17, 49, 493, 110), p.data["title"].upper(), "Sans-Bold", 54)
    p.text((20, 113, 492, 155), p.data["subtitle"], size=15)
    for i, (x, y, end_x, end_y) in enumerate(PANEL_BOXES["negative-collage"]):
        # White torn edges and an offset black key distinguish overlapping scraps.
        teeth = [(a, end_y + 4 + (a // 7 % 3)) for a in range(x - 4, end_x + 5, 5)]
        p.ink.polygon([(x - 5, y - 4), (end_x + 4, y - 4), (end_x + 6, end_y + 5),
                       *reversed(teeth)], fill=255, outline=0)
        p.panel(i)
        badge = f"badge_{i + 1}"
        if p.label_value(badge).strip():
            p.ink.rectangle((x + 6, y + 6, x + 32, y + 24), fill=0)
            p.label(badge, (x + 10, y + 8, x + 32, y + 24), color=255)
    for i in range(3):
        y = 537 + i * 47
        p.rule(y)
        p.label(f"caption_prefix_{i + 1}", (20, y + 9, 61, y + 45))
        p.caption(i, (65, y + 8, 492, y + 45), size=16)
    p.folio_line()


def _typography(p):
    p.label("header_left", (18, 15, 314, 38))
    p.label("header_right", (320, 15, 494, 38), right=True)
    p.ink.rectangle((18, 40, 493, 281), fill=0)
    # Two offset slices make a repeatable photocopier slip in the headline.
    p.text((30, 54, 478, 278), p.data["title"].upper(), "Sans-Bold", 108, color=255)
    for top, height, shift in ((115, 7, 4), (177, 11, -4)):
        band = p.image.crop((27, top, 483, top + height))
        p.image.paste(band, (27 + shift, top))
    p.label("panel_heading", (19, 289, 494, 309), size=13)
    p.panel(0)
    p.caption(0, (18, 404, 494, 444), size=16)
    p.rule(445, left=18, right=494, width=2)
    p.text((18, 460, 298, 661), p.data["subtitle"], "Serif", 32)
    p.panel(1)
    p.caption(1, (315, 629, 494, 679), size=15)
    p.folio_line()


def _contact(p):
    p.label("header_left", (20, 15, 314, 36))
    p.label("header_right", (320, 15, 492, 36), right=True)
    p.rule(38, width=2)
    p.text((19, 49, 493, 99), p.data["title"], "Serif-Bold", 43)
    p.text((20, 105, 492, 150), p.data["subtitle"], size=15)
    p.ink.rectangle((10, 156, 501, 670), fill=0)
    for i, (x, y, end_x, end_y) in enumerate(PANEL_BOXES["contact-sheet"]):
        p.panel(i)
        p.label(f"frame_{i + 1}", (x, end_y + 8, x + 23, y + 158), color=255)
        p.caption(i, (x + 26, end_y + 7, end_x, y + 158), color=255, size=15)
    for y in range(166, 663, 22):
        for x in (14, 491):
            p.ink.rectangle((x, y, x + 5, y + 8), fill=255)
    p.folio_line()


def _receipt(p):
    # A human-readable inventory mark is repeated on the detachable stub.
    # Explicit defaults and projects saved before framing have the same mark.
    panel = p.data["panels"][0].copy()
    framing = panel.pop("framing", {})
    defaults = {"x": 50, "y": 50, "rotation": 0}
    adjusted = {name: value for name, value in framing.items() if value != defaults[name]}
    if adjusted:
        panel["framing"] = adjusted
    identity = dict(p.data, panels=[panel])
    identity.pop("labels", None)
    record = json.dumps(identity, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    p.serial = f"{zlib.crc32(record):08X}"
    p.label("header_left", (24, 14, 314, 35))
    p.label("header_right", (320, 14, 488, 35), right=True)
    p.rule(37, left=24, right=488, width=4)
    p.text((23, 50, 488, 111), p.data["title"], "Serif-Bold", 48)
    p.label("accession_line", (50, 115, 462, 130), size=13)
    p.ink.rectangle((45, 130, 466, 424), outline=0, width=2)
    p.panel(0)
    p.caption(0, (49, 436, 462, 473), face="Sans-Bold", size=23)
    p.rule(480, left=50, right=462)
    p.text((49, 493, 462, 570), p.data["subtitle"], "SansMono", 17)
    for x in range(8, 503, 12):
        p.ink.line((x, 585, x + 6, 585), fill=0)
    p.label("stub_heading", (25, 602, 314, 627), size=16)
    p.label("stub_folio", (320, 602, 487, 627), right=True)
    code = p.label_value("stub_code")
    p.label("stub_code", (25, 630, 305, 677), face="SansMono-Bold", size=38)
    # Punch marks encode the displayed eight-digit hex code, four bits per column.
    if re.fullmatch(r"[0-9A-Fa-f]{8}", code):
        for column, digit in enumerate(code):
            for row in range(4):
                x, y = 362 + 16 * column, 627 + 10 * row
                p.ink.rectangle((x, y, x + 9, y + 6), outline=0, fill=0 if int(digit, 16) & (8 >> row) else 255)
    p.rule(681, left=24, right=488, width=3)
    p.label("footer_left", (25, 691, 487, 716), size=13)


_LAYOUTS = {
    "photographic-essay": _essay,
    "negative-collage": _negative,
    "experimental-typography": _typography,
    "contact-sheet": _contact,
    "collectible-receipt": _receipt,
}


def render_page(page, load_asset, *, page_number=1, page_count=1):
    """Return one printer-ready page. The loader resolves the project's asset IDs."""
    validate_page(page)
    return _compose(page, load_asset, page_number, page_count)


def _compose(page, load_asset, number, count):
    canvas = _Page(page, load_asset, number, count)
    _LAYOUTS[page["template"]](canvas)
    return prepare_receipt(canvas.image)


def render_project(project, load_asset, page_index=None):
    """Render a whole strip, or a zero-based page while preserving its printed folio."""
    validate_project(project)
    pages = project["pages"]
    if page_index is not None:
        if type(page_index) is not int or not 0 <= page_index < len(pages):
            raise ValueError("Choose a page in this zine.")
        return _compose(pages[page_index], load_asset, page_index + 1, len(pages))
    height = len(pages) * PAGE_HEIGHT
    if height > MAX_HEIGHT:
        raise ValueError("This zine exceeds the printer's two-metre receipt limit.")
    strip = Image.new("1", (HEAD_DOTS, height), 255)
    for i, page in enumerate(pages):
        strip.paste(_compose(page, load_asset, i + 1, len(pages)), (0, i * PAGE_HEIGHT))
    return prepare_receipt(strip)


def main():
    from .zine_sources import asset_loader

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="editable project or a bundled template JSON")
    parser.add_argument("-o", "--output", type=Path, required=True, help="destination one-bit PNG")
    parser.add_argument("--page", type=int, help="one-based page number (default: the entire strip)")
    args = parser.parse_args()
    if args.project.resolve() == args.output.resolve():
        parser.error("Choose a different output path from your project.")
    try:
        project = json.loads(args.project.read_text(encoding="utf-8"))
        validate_project(project)
        index = None if args.page is None else args.page - 1
        image = render_project(project, asset_loader(project), index)
        image.save(args.output, format="PNG", dpi=(DPI, DPI))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"{args.output}  ({image.width} × {image.height} dots, 1-bit, {DPI} dpi)")


if __name__ == "__main__":
    main()
