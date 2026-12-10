"""Printable tone and resolution reference."""

from PIL import Image, ImageDraw, ImageFont

from .imaging import HEAD_DOTS


def tone_strip():
    """A short printable reference for shadows, highlights and small detail."""
    image = Image.new("L", (HEAD_DOTS, 304), 255)
    draw = ImageDraw.Draw(image)
    try:
        title = ImageFont.truetype("DejaVuSans-Bold.ttf", 36)
        label = ImageFont.truetype("DejaVuSans.ttf", 18)
        small = ImageFont.truetype("DejaVuSans.ttf", 15)
    except OSError:
        title = label = small = ImageFont.load_default()
    draw.text((12, 6), "Tone test strip", font=title, fill=0)
    draw.text((14, 57), "Shadows", font=label, fill=0)
    draw.text((498, 57), "Highlights", font=label, fill=0, anchor="rt")
    for step in range(11):
        left = 14 + step * 44
        draw.rectangle((left, 88, left + 43, 138), fill=round(step * 25.5))
    draw.rectangle((14, 88, 497, 138), outline=0)
    for x in range(484):
        draw.line((14 + x, 149, 14 + x, 173), fill=round(255 * x / 483))
    draw.line((14, 193, 497, 193), fill=0, width=2)
    draw.text((14, 207), "Fine lines", font=label, fill=0)
    for index, width in enumerate((1, 2, 3)):
        x = 14 + index * 164
        for dx in range(0, 154, width * 2):
            draw.rectangle((x + dx, 240, x + dx + width - 1, 265), fill=0)
        draw.text((x, 274), f"{width} dot" if width == 1 else f"{width} dots",
                  font=small, fill=0)
    return image.convert("RGB")
