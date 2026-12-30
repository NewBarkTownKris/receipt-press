"""Prepare a one-bit raster on the TM-T70II's 180 dpi, 80 mm roll grid."""

import math
from dataclasses import dataclass
from itertools import accumulate
from operator import sub
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError


DPI = 180
HEAD_DOTS = 512
MAX_HEIGHT = round(2000 * DPI / 25.4)
MAX_SOURCE_PIXELS = 64_000_000
INPUT_FORMATS = ("PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF", "AVIF")
MODE_NAMES = ("photo", "ordered", "threshold", "sauvola")


@dataclass(frozen=True)
class Settings:
    scale_percent: int = 100
    darkness: int = 0
    contrast: int = 100
    threshold: int = 128
    mode: str = "photo"
    rotation: float = 0.0
    auto_levels: bool = True
    invert: bool = False


def _check_dimensions(image: Image.Image) -> None:
    if min(image.size) < 1 or image.width * image.height > MAX_SOURCE_PIXELS:
        raise ValueError("Resize the source image to between 1 pixel and 64 megapixels.")


def _upright(image: Image.Image) -> Image.Image:
    if image.getexif().get(274, 1) != 1:
        return ImageOps.exif_transpose(image)
    return image


def _opaque(image: Image.Image, background: str = "white") -> Image.Image:
    if image.has_transparency_data:
        rgba = image if image.mode == "RGBA" else image.convert("RGBA")
        paper = Image.new("RGB", rgba.size, background)
        paper.paste(rgba, mask=rgba.getchannel("A"))
        return paper
    if image.mode.startswith("I;16"):
        return image.convert("I").point(lambda value: value / 257).convert("L")
    return image


def _pixels(image: Image.Image, mode: str, invert: bool) -> Image.Image:
    # Black beneath alpha becomes white paper after inversion.
    image = _opaque(image, "black" if invert else "white")
    if image.mode != mode:
        image = image.convert(mode)
    return ImageOps.invert(image) if invert else image


def load_image(path: str | Path, *, preserve_alpha: bool = False) -> Image.Image:
    """Load the first frame upright, flattening transparency unless requested."""
    try:
        with Image.open(path) as source:
            if source.format not in INPUT_FORMATS:
                raise UnidentifiedImageError
            _check_dimensions(source)
            image = _upright(source)
            if preserve_alpha and image.has_transparency_data:
                return image.convert("RGBA")
            return _opaque(image).convert("RGB")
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


def _sauvola(grey: Image.Image) -> Image.Image:
    """Threshold each dot against the mean and deviation in its 31-dot neighborhood."""
    width, height = grey.size
    radius = 15
    window = 2 * radius + 1
    area = window * window
    pixels = grey.tobytes()

    def row(y):
        offset = min(max(y, 0), height - 1) * width
        return pixels[offset:offset + width]

    def horizontal_sums(columns):
        padded = [columns[0]] * radius + columns + [columns[-1]] * radius
        prefix = list(accumulate(padded, initial=0))
        return map(sub, prefix[window:], prefix)

    # Slide column sums down the image. Replicate the nearest edge pixels where
    # the neighborhood extends beyond the panel.
    sums = [0] * width
    squares = [0] * width
    for y in range(-radius, radius + 1):
        for x, value in enumerate(row(y)):
            sums[x] += value
            squares[x] += value * value

    result = bytearray(len(pixels))
    for y in range(height):
        neighborhoods = zip(row(y), horizontal_sums(sums), horizontal_sums(squares))
        for x, (value, total, total_squared) in enumerate(neighborhoods):
            mean = total / area
            deviation = math.sqrt(total_squared * area - total * total) / area
            threshold = mean * (1 + 0.2 * (deviation / 128 - 1))
            # A uniformly black neighborhood has threshold zero. Keep solid ink black.
            if value and value >= threshold:
                result[y * width + x] = 255
        leaving, entering = row(y - radius), row(y + radius + 1)
        for x, (old, new) in enumerate(zip(leaving, entering)):
            sums[x] += new - old
            squares[x] += new * new - old * old
    return Image.frombytes("L", grey.size, bytes(result)).convert("1", dither=Image.Dither.NONE)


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


def _fit_rotated(image: Image.Image, settings: Settings, mode: str, *, invert: bool = False) -> Image.Image:
    """Fit the entire clockwise-rotated source inside the selected print width."""
    _check_dimensions(image)
    if not isinstance(settings.rotation, (int, float)) or not math.isfinite(settings.rotation):
        raise ValueError("Choose a finite rotation angle in degrees.")
    if not isinstance(settings.scale_percent, (int, float)) or not 10 <= settings.scale_percent <= 100:
        raise ValueError("Scale must be between 10 and 100.")
    angle = settings.rotation % 360
    image = _upright(image)
    width = round(HEAD_DOTS * settings.scale_percent / 100)
    quarter_turn = angle % 90 == 0
    if quarter_turn:
        sideways = angle in (90, 270)
        box_width, box_height = image.size[::-1] if sideways else image.size
    else:
        radians = math.radians(angle)
        cosine, sine = abs(math.cos(radians)), abs(math.sin(radians))
        box_width = cosine * image.width + sine * image.height
        box_height = sine * image.width + cosine * image.height
    height = max(1, round(width * box_height / box_width))
    if height > MAX_HEIGHT:
        raise ValueError("This receipt exceeds 2 metres. Reduce the width, rotate the image or crop the source.")
    if quarter_turn:
        size = (height, width) if sideways else (width, height)
    else:
        scale = width / box_width
        # Reduce to print resolution before rotating. Rotating a full-size narrow
        # scan diagonally could otherwise allocate a huge, mostly blank square.
        size = (max(1, round(scale * image.width)), max(1, round(scale * image.height)))

    # Invert before rotation so the extra canvas around a straightened scan stays white.
    image = _pixels(image, mode, invert)
    fitted = image.resize(size, Image.Resampling.LANCZOS, reducing_gap=3)
    if quarter_turn:
        return fitted.rotate(-angle, expand=True) if angle else fitted
    fitted = fitted.rotate(-angle, Image.Resampling.BICUBIC, expand=True, fillcolor="white")
    # Pillow rounds the expanded bounds to whole pixels on both sides.
    if fitted.size != (width, height):
        fitted = fitted.resize((width, height), Image.Resampling.LANCZOS)
    return fitted


def _center_on_paper(image: Image.Image) -> Image.Image:
    if image.width == HEAD_DOTS:
        return image
    paper = Image.new(image.mode, (HEAD_DOTS, image.height), "white")
    paper.paste(image, ((HEAD_DOTS - image.width) // 2, 0))
    return paper


def original_on_paper(image: Image.Image, settings: Settings) -> Image.Image:
    """Color proof at the same orientation, size and position as the printed image."""
    return _center_on_paper(_fit_rotated(image, settings, "RGB"))


def _halftone(grey: Image.Image, settings: Settings) -> Image.Image:
    for value, low, high, label in (
        (settings.darkness, -100, 100, "Darkness"),
        (settings.contrast, 50, 200, "Contrast"),
        (settings.threshold, 0, 255, "Threshold"),
    ):
        if not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{label} must be between {low} and {high}.")
    if settings.mode not in MODE_NAMES:
        raise ValueError("Choose photo, ordered, threshold or shaded document rendering.")

    grey = _tones(grey, settings)
    if settings.mode == "photo":
        return grey.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    if settings.mode == "ordered":
        return _ordered(grey)
    if settings.mode == "sauvola":
        return _sauvola(grey)
    return grey.point(lambda value: 0 if value < settings.threshold else 255, "1")


def render_panel(image: Image.Image, size: tuple[int, int], settings: Settings, *,
                 x: int = 50, y: int = 50, rotation: int = 0) -> Image.Image:
    """Rotate and position a crop before screening at a zine frame's exact dot size."""
    _check_dimensions(image)
    grey = _pixels(_upright(image), "L", settings.invert)
    if rotation:
        grey = grey.rotate(-rotation, expand=True)
    fitted = ImageOps.fit(grey, size, method=Image.Resampling.LANCZOS, centering=(x / 100, y / 100))
    return _halftone(fitted, settings)


def render(image: Image.Image, settings: Settings = Settings()) -> Image.Image:
    """Fit and rotate at dot resolution, adjust tones, then halftone on the roll."""
    grey = _fit_rotated(image, settings, "L", invert=settings.invert)
    return _center_on_paper(_halftone(grey, settings))
