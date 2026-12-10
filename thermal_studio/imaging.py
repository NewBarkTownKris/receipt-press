"""Prepare a one-bit raster on the TM-T70II's 180 dpi, 80 mm roll grid."""

import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError


DPI = 180
HEAD_DOTS = 512
MAX_HEIGHT = round(2000 * DPI / 25.4)
MAX_SOURCE_PIXELS = 64_000_000
INPUT_FORMATS = ("PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF", "AVIF")


@dataclass(frozen=True)
class Settings:
    scale_percent: int = 100
    darkness: int = 0
    contrast: int = 100
    threshold: int = 128
    mode: str = "photo"
    rotation: int = 0
    auto_levels: bool = True


def _check_dimensions(image: Image.Image) -> None:
    if min(image.size) < 1 or image.width * image.height > MAX_SOURCE_PIXELS:
        raise ValueError("Resize the source image to between 1 pixel and 64 megapixels.")


def _upright(image: Image.Image) -> Image.Image:
    if image.getexif().get(274, 1) != 1:
        return ImageOps.exif_transpose(image)
    return image


def _opaque(image: Image.Image) -> Image.Image:
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        paper = Image.new("RGB", rgba.size, "white")
        paper.paste(rgba, mask=rgba.getchannel("A"))
        return paper
    if image.mode.startswith("I;16"):
        return image.convert("I").point(lambda value: value / 257).convert("L")
    return image


def load_image(path: str | Path) -> Image.Image:
    """Load the first frame, apply camera orientation and flatten alpha onto white."""
    try:
        with Image.open(path) as source:
            if source.format not in INPUT_FORMATS:
                raise UnidentifiedImageError
            _check_dimensions(source)
            return _opaque(_upright(source)).convert("RGB")
    except UnidentifiedImageError as exc:
        raise ValueError("Choose a readable PNG, JPEG, WebP, BMP, TIFF, GIF or AVIF image.") from exc
    except Image.DecompressionBombError as exc:
        raise ValueError("Resize the source image to 64 megapixels or smaller.") from exc


def _ordered(grey: Image.Image) -> Image.Image:
    # Arrange 16 luminance thresholds in a repeating 4 x 4 Bayer matrix.
    ranks = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
    repeats = (grey.width + 3) // 4
    rows = [(bytes(8 + 16 * rank for rank in row) * repeats)[:grey.width] for row in ranks]
    strip = b"".join(rows)
    tiles = strip * (grey.height // 4) + b"".join(rows[:grey.height % 4])
    thresholds = Image.frombytes("L", grey.size, tiles)
    return ImageChops.subtract(grey, thresholds).point([0] + [255] * 255, "1")


def _tones(grey: Image.Image, settings: Settings) -> Image.Image:
    if settings.auto_levels:
        grey = ImageOps.autocontrast(grey, cutoff=0.5)
        # Very fine marks may all fall in the clipped tail of an otherwise blank form.
        low, high = grey.getextrema()
        if low < high and (low, high) != (0, 255):
            grey = ImageOps.autocontrast(grey)
    if settings.contrast == 100 and settings.darkness == 0:
        return grey
    # Contrast adjusts the slope around middle grey. Gamma shifts midtones.
    # The two endpoints always remain solid black and unmarked paper.
    contrast = settings.contrast / 100
    gamma = 2 ** (settings.darkness / 50)
    curve = [0]
    for value in range(1, 255):
        level = 1 / (1 + ((255 - value) / value) ** contrast)
        curve.append(round(255 * level ** gamma))
    return grey.point(curve + [255])


def render(image: Image.Image, settings: Settings = Settings()) -> Image.Image:
    """Scale once at dot resolution, adjust tones, then halftone and center on the roll."""
    _check_dimensions(image)
    for value, low, high, label in (
        (settings.scale_percent, 10, 100, "Scale"),
        (settings.darkness, -100, 100, "Darkness"),
        (settings.contrast, 50, 200, "Contrast"),
        (settings.threshold, 0, 255, "Threshold"),
    ):
        if not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{label} must be between {low} and {high}.")
    if settings.rotation not in (0, 90, 180, 270):
        raise ValueError("Choose a clockwise rotation of 0, 90, 180 or 270 degrees.")
    if settings.mode not in ("photo", "ordered", "threshold"):
        raise ValueError("Choose photo, ordered or threshold rendering.")

    image = _upright(image)
    sideways = settings.rotation in (90, 270)
    source_width, source_height = image.size[::-1] if sideways else image.size
    width = round(HEAD_DOTS * settings.scale_percent / 100)
    height = max(1, round(width * source_height / source_width))
    if height > MAX_HEIGHT:
        raise ValueError("This receipt exceeds 2 metres. Reduce the width, rotate the image or crop the source.")
    size = (height, width) if sideways else (width, height)
    grey = _opaque(image).convert("L").resize(size, Image.Resampling.LANCZOS, reducing_gap=3)
    if settings.rotation:
        grey = grey.rotate(-settings.rotation, expand=True)
    grey = _tones(grey, settings)

    if settings.mode == "photo":
        dots = grey.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    elif settings.mode == "ordered":
        dots = _ordered(grey)
    else:
        dots = grey.point(lambda value: 0 if value < settings.threshold else 255, "1")
    if width == HEAD_DOTS:
        return dots
    paper = Image.new("1", (HEAD_DOTS, height), 255)
    paper.paste(dots, ((HEAD_DOTS - width) // 2, 0))
    return paper
