"""Generate a native-dot TM-T70II calibration PNG with Receipt Press's renderer."""

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .imaging import DPI, HEAD_DOTS, Settings, load_image, render
from .printer import prepare_receipt
from .tone_strip import tone_strip


MARGIN = 16
PANEL_WIDTH = 152
PANEL_HEIGHT = 68
COLUMNS = (MARGIN, (HEAD_DOTS - PANEL_WIDTH) // 2, HEAD_DOTS - MARGIN - PANEL_WIDTH)
SUBJECT_SIZE = (71, 42)
DARKNESS = (-25, 0, 25)
CONTRAST = (75, 100, 140)
THRESHOLDS = (96, 128, 176)


def font(size, bold=False):
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def shaded_sphere():
    """A lit sphere and cast shadow make changes to continuous midtones visible."""
    width, height = SUBJECT_SIZE
    pixels = []
    for y in range(height):
        for x in range(width):
            shadow = math.exp(-((x - 41) / 20) ** 2 - ((y - 35) / 4) ** 2)
            level = 225 - 46 * x / width - 86 * shadow
            nx, ny = (x - 31) / 18, (20 - y) / 18
            radius_squared = nx * nx + ny * ny
            if radius_squared <= 1:
                nz = math.sqrt(1 - radius_squared)
                light = max(0, -.52 * nx + .59 * ny + .62 * nz)
                level = 25 + 205 * light + 25 * light ** 18
            pixels.append(round(min(255, max(0, level))))
    return Image.frombytes("L", SUBJECT_SIZE, bytes(pixels))


def comparison_source(strip, photo=None):
    # A full-head source at 100% gives all panels the same native dot grid.
    # Only the grayscale inputs are resized. Halftoned samples are copied 1:1.
    source = Image.new("L", (HEAD_DOTS, PANEL_HEIGHT), 255)
    subject = shaded_sphere() if photo is None else ImageOps.fit(
        photo.convert("L"), SUBJECT_SIZE, method=Image.Resampling.LANCZOS
    )
    source.paste(subject, (0, 0))
    draw = ImageDraw.Draw(source)
    letters = font(20)
    for index, level in enumerate((80, 120, 168)):
        draw.text((73 + 26 * index, 6), "e8", font=letters, fill=level, anchor="lt")
    for y in (30, 36):
        for x in range(76, PANEL_WIDTH - 1, 7):
            draw.point((x + (2 if y == 36 else 0), y), fill=156)

    # Take the actual eleven swatches (inside their outline) and the ramp
    # from tone_strip, preserving hard steps and continuous tones respectively.
    steps = strip.crop((15, 100, 497, 101)).resize((PANEL_WIDTH, 11), Image.Resampling.NEAREST)
    ramp = strip.crop((14, 160, 498, 161)).resize((PANEL_WIDTH, 11), Image.Resampling.BILINEAR)
    source.paste(steps, (0, 44))
    source.paste(ramp, (0, 57))
    return source


def make_chart(photo=None):
    """Build a one-bit, Epson-prepared chart. An optional PIL image replaces the sphere."""
    strip = tone_strip()
    source = comparison_source(strip, photo)
    header_height, section_heading_height, footer_height = 150, 64, 64
    row_height = 21 + PANEL_HEIGHT + 12
    height = header_height + 3 * section_heading_height + 5 * row_height + footer_height
    page = Image.new("1", (HEAD_DOTS, height), 255)
    ink = ImageDraw.Draw(page)
    right = HEAD_DOTS - MARGIN
    small, label, heading = font(15), font(16, bold=True), font(24, bold=True)

    def text(x, y, value, face=small, anchor="lt"):
        ink.text((x, y), value, font=face, fill=0, anchor=anchor)

    def section(top, title, method, cue):
        ink.line((MARGIN, top, right - 1, top), fill=0, width=2)
        text(MARGIN, top + 8, title, heading)
        text(right, top + 12, method, label, anchor="rt")
        text(MARGIN, top + 38, cue)
        return top + section_heading_height

    def sample_row(top, mode, field, values):
        for x, value in zip(COLUMNS, values, strict=True):
            if field == "darkness":
                caption = f"Darkness {value:+d}" if value else "Darkness 0"
            elif field == "contrast":
                caption = f"Contrast {value}%"
            else:
                caption = f"Threshold {value}"
            text(x, top, caption, label)
            settings = Settings(mode=mode, auto_levels=False, **{field: value})
            dots = render(source, settings)
            page.paste(dots.crop((0, 0, PANEL_WIDTH, PANEL_HEIGHT)), (x, top + 21))
        return top + row_height

    text(MARGIN, 9, "RECEIPT PRESS", label)
    text(right, 9, "TM-T70II  /  512 DOTS  /  180 DPI", small, anchor="rt")
    text(MARGIN, 32, "Thermal calibration", font(33, bold=True))
    text(MARGIN, 72, "Width 100%   ·   Angle 0°   ·   Auto levels off")
    text(MARGIN, 93, "Each row varies one setting from darkness 0, contrast 100%.")

    # Tick positions are rounded once from physical units, not accumulated.
    ink.line((MARGIN, 130, MARGIN + round(50 * DPI / 25.4), 130), fill=0)
    for mm in range(0, 51, 10):
        x = MARGIN + round(mm * DPI / 25.4)
        ink.line((x, 121 if mm in (0, 50) else 125, x, 134), fill=0)
    text(right, 120, "50 mm", label, anchor="rt")

    y = header_height
    for mode, title, method, cue in (
        ("photo", "Photographs", "Floyd–Steinberg", "Look for smooth midtones and separate steps near black."),
        ("ordered", "Illustrations", "Ordered · 4 × 4 Bayer", "Keep flat fills distinct and thin strokes continuous."),
    ):
        y = section(y, title, method, cue)
        y = sample_row(y, mode, "darkness", DARKNESS)
        y = sample_row(y, mode, "contrast", CONTRAST)
    y = section(y, "Text & line art", "Black & white threshold",
                "Keep pale letters legible, counters open and paper clean.")
    y = sample_row(y, "threshold", "threshold", THRESHOLDS)

    ink.line((MARGIN, y, right - 1, y), fill=0, width=2)
    text(MARGIN, y + 10, "Native line pairs", label)
    # Use the native 1-, 2- and 3-dot patterns, independent of tone/dither choice.
    reference = render(strip, Settings(mode="threshold", auto_levels=False))
    for index, x in enumerate(COLUMNS):
        left = 14 + 164 * index
        bars = reference.crop((left, 241, left + 66, 255))
        page.paste(bars, (x, y + 35))
        text(x + 74, y + 35, "1 dot" if index == 0 else f"{index + 1} dots")
    return prepare_receipt(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, default=Path("tm-t70ii-calibration.png"),
                        help="output PNG path (default: %(default)s)")
    parser.add_argument("--image", type=Path, help="use a center crop of this photo in every sample")
    args = parser.parse_args()
    if args.image and args.image.resolve() == args.output.resolve():
        parser.error("Choose a different path for the output and the source image.")
    try:
        photo = load_image(args.image) if args.image else None
        page = make_chart(photo)
        page.save(args.output, format="PNG", dpi=(DPI, DPI))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"{args.output}  ({page.width} × {page.height} dots, 1-bit, {DPI} dpi)")


if __name__ == "__main__":
    main()
