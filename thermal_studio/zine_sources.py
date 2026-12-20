"""Resolve the six bundled plates and the images embedded in a portable zine."""

import base64
import binascii
import io
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .imaging import load_image


PLATES = Path(__file__).with_name("zine_assets")
FORMATS = {"data:image/jpeg;base64": "JPEG", "data:image/png;base64": "PNG",
           "data:image/webp;base64": "WEBP"}
ASSET_BYTES = 1024 * 1024
TOTAL_BYTES = 8 * ASSET_BYTES


def asset_loader(project):
    """Create a bounded image lookup. Project strings never become arbitrary paths or URLs."""
    if not isinstance(project, dict) or not isinstance(project.get("assets"), dict):
        raise ValueError("The zine must include an assets object.")
    assets = project["assets"]
    if len(assets) > 32:
        raise ValueError("Use up to 32 uploaded images per zine.")
    embedded = {}
    total = 0
    for key, uri in assets.items():
        if not isinstance(key, str) or not re.fullmatch(r"upload-[A-Za-z0-9_-]{1,56}", key):
            raise ValueError("Invalid uploaded image ID.")
        if not isinstance(uri, str) or len(uri) > 4 * ((ASSET_BYTES + 2) // 3) + 24:
            raise ValueError("Each embedded image must be at most 1 MiB.")
        header, _, payload = uri.partition(",")
        if header not in FORMATS or not payload:
            raise ValueError("Embed images as PNG, JPEG or WebP data URLs.")
        try:
            raw = base64.b64decode(payload, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("The embedded image data is unreadable.") from exc
        total += len(raw)
        if len(raw) > ASSET_BYTES or total > TOTAL_BYTES:
            raise ValueError("Use up to 1 MiB per embedded image and 8 MiB across the zine.")
        embedded[key] = (raw, FORMATS[header])

    @lru_cache(maxsize=2)
    def resolve(key):
        if isinstance(key, str) and re.fullmatch(r"frame-0[1-6]", key):
            return load_image(PLATES / f"{key}.jpg")
        if not isinstance(key, str) or key not in embedded:
            raise ValueError("A panel references an unknown image.")
        raw, expected_format = embedded[key]
        try:
            with Image.open(io.BytesIO(raw), formats=[expected_format]) as source:
                if source.width * source.height > 4_000_000:
                    raise ValueError("Embedded images must be at most 4 megapixels.")
            return load_image(io.BytesIO(raw), preserve_alpha=True)
        except (OSError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
            raise ValueError("An embedded image could not be decoded.") from exc

    return resolve
