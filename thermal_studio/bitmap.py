"""Prepare the native one-bit receipt bitmap used by previews and exports."""

from PIL import Image

from .imaging import HEAD_DOTS, MAX_HEIGHT


# One set bit fires one dot. These byte pairs in packed image data can also
# look like real-time commands to the printer's receive logic. Match
# AvoidDisturbingData in Epson's rastertotmtr driver by setting one extra dot.
_CONTROL_PAIRS = (
    (b"\x10\x04", b"\x30\x04"),
    (b"\x10\x05", b"\x30\x05"),
    (b"\x10\x14", b"\x30\x14"),
    (b"\x1b\x3d", b"\x3b\x3d"),
)


def prepare_receipt(image: Image.Image) -> Image.Image:
    """Return the final printable bitmap for preview, export and submission."""
    if image.mode != "1" or image.width != HEAD_DOTS or not 1 <= image.height <= MAX_HEIGHT:
        raise ValueError(f"Expected a 1-bit, {HEAD_DOTS}-dot-wide receipt up to {MAX_HEIGHT} rows.")
    packed = image.tobytes("raw", "1;I")
    safe = packed
    for original, replacement in _CONTROL_PAIRS:
        safe = safe.replace(original, replacement)
    if safe == packed:
        return image
    return Image.frombytes("1", image.size, safe, "raw", "1;I")
