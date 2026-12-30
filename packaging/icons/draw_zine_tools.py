"""Draw the Thermal Zine Studio toolbar and its matching desktop launcher icons."""

from pathlib import Path

from PIL import Image, ImageDraw


INK = "#30213e"
PLUM = "#704c82"
LILAC = "#be9bd9"
CREAM = "#fff2db"
PINK = "#fa90b2"
MINT = "#85eccb"
TEAL = "#358d89"
CELL = 20


def studio(d):
    # Three leaves of a concertina zine. The outer leaf carries a halftone field.
    d.polygon([(1, 5), (7, 2), (12, 5), (18, 2), (18, 15), (12, 18), (7, 15), (1, 18)],
              fill=PLUM, outline=INK)
    d.polygon([(2, 6), (7, 3), (7, 13), (2, 16)], fill=CREAM)
    d.polygon([(8, 4), (12, 6), (12, 16), (8, 14)], fill=PINK)
    d.polygon([(13, 6), (17, 4), (17, 14), (13, 16)], fill=MINT)
    d.line([(3, 7), (6, 5)], fill=PLUM)
    d.line([(9, 8), (11, 9)], fill=CREAM)
    d.line([(14, 7), (16, 6)], fill=INK)
    for x, y in [(3, 11), (5, 10), (6, 12), (4, 13), (3, 15), (14, 13), (16, 12)]:
        d.point((x, y), fill=PLUM)


def open_project(d):
    d.polygon([(1, 4), (6, 4), (8, 6), (16, 6), (16, 16), (1, 16)], fill=PINK, outline=INK)
    d.line([(2, 5), (5, 5)], fill=CREAM)
    d.polygon([(3, 8), (6, 5), (14, 5), (14, 13), (3, 13)], fill=CREAM, outline=INK)
    d.line([(8, 7), (12, 7)], fill=LILAC)
    d.polygon([(1, 17), (4, 9), (18, 9), (15, 17)], fill=MINT, outline=INK)
    d.line([(5, 10), (16, 10)], fill=CREAM)
    d.line([(3, 16), (14, 16)], fill=TEAL)


def save_project(d):
    d.polygon([(2, 2), (15, 2), (18, 5), (18, 17), (17, 18), (2, 18)], fill=LILAC, outline=INK)
    d.line([(3, 3), (3, 16)], fill=CREAM)
    d.line([(17, 6), (17, 17), (4, 17)], fill=PLUM)
    d.rectangle((5, 2, 14, 8), fill=TEAL, outline=INK)
    d.rectangle((6, 3, 9, 7), fill=MINT)
    d.rectangle((11, 3, 12, 6), fill=INK)
    d.rectangle((5, 11, 15, 18), fill=CREAM, outline=INK)
    d.rectangle((6, 12, 14, 13), fill=PINK)
    d.line([(7, 15), (12, 15)], fill=PLUM)


def proof(d):
    d.rectangle((2, 2, 13, 16), fill=CREAM, outline=INK)
    d.rectangle((4, 4, 10, 5), fill=LILAC)
    d.line([(4, 7), (7, 7)], fill=PLUM)
    d.line([(4, 13), (6, 13)], fill=PINK)
    d.polygon([(13, 11), (18, 16), (18, 17), (16, 18), (11, 13)], fill=PLUM, outline=INK)
    d.line([(15, 15), (17, 17)], fill=PINK)
    d.ellipse((6, 5, 15, 14), fill=TEAL, outline=INK)
    d.ellipse((7, 6, 13, 12), fill=MINT)
    d.line([(8, 8), (10, 7)], fill=CREAM)
    d.point([(9, 11), (11, 10), (12, 12)], fill=PLUM)


def pages(d):
    # Two folios with the rear thumb tab visible to the right.
    d.rectangle((7, 2, 17, 15), fill=LILAC, outline=INK)
    d.rectangle((14, 5, 18, 9), fill=PINK, outline=INK)
    d.polygon([(3, 5), (10, 5), (14, 9), (14, 18), (3, 18)], fill=CREAM, outline=INK)
    d.polygon([(10, 5), (14, 9), (10, 9)], fill=MINT, outline=INK)
    d.line([(5, 8), (7, 8)], fill=PLUM)
    d.rectangle((5, 11, 11, 12), fill=LILAC)
    d.line([(5, 14), (10, 14)], fill=PLUM)
    d.line([(5, 16), (8, 16)], fill=PLUM)


def plates(d):
    d.rectangle((1, 3, 18, 16), fill=PLUM, outline=INK)
    d.rectangle((4, 4, 15, 15), fill=MINT, outline=INK)
    d.rectangle((11, 6, 13, 8), fill=CREAM)
    d.polygon([(5, 13), (9, 8), (12, 12), (14, 10), (14, 14), (5, 14)], fill=TEAL)
    d.polygon([(5, 14), (9, 12), (11, 13), (14, 11), (14, 14)], fill=PLUM)
    for x in (2, 17):
        for y in (5, 9, 13):
            d.line([(x, y), (x, y + 1)], fill=CREAM)
    d.line([(5, 16), (8, 16)], fill=PINK)


def export_png(d):
    d.polygon([(2, 2), (10, 2), (14, 6), (14, 17), (2, 17)], fill=CREAM, outline=INK)
    d.polygon([(10, 2), (14, 6), (10, 6)], fill=PINK, outline=INK)
    d.rectangle((4, 7, 9, 13), fill=LILAC, outline=PLUM)
    d.line([(5, 11), (7, 9), (8, 10)], fill=CREAM)
    d.polygon([(8, 11), (13, 11), (13, 8), (18, 13), (13, 18),
               (13, 15), (8, 15)], fill=MINT, outline=INK)
    d.line([(9, 14), (13, 14)], fill=TEAL)


def queue(d):
    for x, y, fill in [(7, 2, PINK), (4, 5, LILAC), (1, 8, CREAM)]:
        d.rectangle((x, y, x + 11, y + 9), fill=fill, outline=INK)
    d.rectangle((3, 10, 5, 14), fill=MINT, outline=TEAL)
    d.line([(7, 11), (10, 11)], fill=PLUM)
    d.line([(7, 13), (9, 13)], fill=PLUM)


def enqueue(d):
    queue(d)
    d.polygon([(12, 9), (15, 9), (15, 12), (18, 12), (18, 15), (15, 15),
               (15, 18), (12, 18), (12, 15), (9, 15), (9, 12), (12, 12)],
              fill=MINT, outline=INK)


def print_receipt(d):
    d.rectangle((4, 2, 15, 9), fill=LILAC, outline=INK)
    d.line([(6, 4), (13, 4)], fill=CREAM)
    d.polygon([(1, 9), (4, 6), (15, 6), (18, 9), (18, 15), (1, 15)], fill=PLUM, outline=INK)
    d.polygon([(2, 9), (5, 7), (14, 7), (17, 9)], fill=LILAC)
    d.point((15, 8), fill=MINT)
    d.line([(4, 11), (15, 11)], fill=INK)
    d.polygon([(5, 11), (14, 11), (14, 18), (12, 17), (10, 18),
               (8, 17), (6, 18), (5, 18)], fill=CREAM, outline=INK)
    d.line([(7, 13), (12, 13)], fill=PINK)
    d.line([(7, 15), (10, 15)], fill=PLUM)


def ink(d):
    d.polygon([(10, 1), (12, 5), (15, 9), (16, 12), (15, 15), (12, 18),
               (7, 18), (4, 15), (3, 12), (4, 9), (7, 5)], fill=PLUM, outline=INK)
    d.line([(5, 12), (5, 10), (8, 6)], fill=MINT)
    d.line([(6, 10), (7, 9)], fill=CREAM)
    d.point([(8, 14), (10, 13), (12, 12), (14, 11), (10, 15), (12, 14)], fill=PINK)
    d.line([(8, 16), (11, 16), (13, 14)], fill=LILAC)


def launcher(size):
    # Work on a small pixel grid first so the large dock icon keeps its crisp steps.
    grid = 16 if size == 16 else 24
    tile = Image.new("RGBA", (grid, grid))
    d = ImageDraw.Draw(tile)
    edge = grid - 1
    d.rounded_rectangle((0, 0, edge, edge), radius=3, fill=INK)
    bands = ("#624777", "#69497b", "#714b7d", "#794e7d", "#83527d")
    for y in range(1, edge):
        inset = 2 if y in (1, edge - 1) else 1
        d.line([(inset, y), (edge - inset, y)], fill=bands[y * len(bands) // edge])

    if size == 16:
        # Keep the folds open and the stipple sparse in a taskbar-sized glyph.
        d.polygon([(2, 5), (6, 3), (9, 5), (13, 3), (13, 11), (9, 13),
                   (6, 11), (2, 13)], fill=INK)
        d.polygon([(3, 6), (6, 4), (6, 10), (3, 11)], fill=CREAM)
        d.polygon([(7, 5), (9, 6), (9, 12), (7, 10)], fill=PINK)
        d.polygon([(10, 6), (12, 5), (12, 10), (10, 11)], fill=MINT)
        d.point([(4, 8), (5, 10), (11, 7)], fill=PLUM)
    else:
        glyph = Image.new("RGBA", (CELL, CELL))
        studio(ImageDraw.Draw(glyph))
        tile.alpha_composite(glyph, (2, 1))
    return tile.resize((size, size), Image.Resampling.NEAREST)


if __name__ == "__main__":
    cells = (studio, open_project, save_project, proof, pages, plates, export_png,
             queue, enqueue, print_receipt, ink)
    sheet = Image.new("RGBA", (CELL * len(cells), CELL))
    for column, draw in enumerate(cells):
        tile = Image.new("RGBA", (CELL, CELL))
        draw(ImageDraw.Draw(tile))
        sheet.paste(tile, (column * CELL, 0))
    icons = Path(__file__).resolve().parent
    package = icons.parents[1] / "thermal_studio"
    sheet.save(package / "web/zine-tools.png", optimize=True)

    sizes = (16, 24, 32, 48, 64, 128, 256, 512, 1024)
    frames = {size: launcher(size) for size in sizes}
    frames[256].save(package / "zine_icon.png", optimize=True)
    frames[256].save(icons / "studio.ico", append_images=list(frames.values()),
                     sizes=[(size, size) for size in sizes if size <= 256])
    frames[1024].save(icons / "studio.icns", append_images=list(frames.values()))
