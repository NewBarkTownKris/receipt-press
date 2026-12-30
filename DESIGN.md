---
name: Thermal Zine Studio
description: A vaporwave desktop publishing window for one-bit receipt zines.
colors:
  ink: "#261f37"
  muted: "#52465f"
  chassis: "#d6cee1"
  panel: "#e6dfed"
  field: "#fffcff"
  edge: "#51445f"
  mint: "#adf3dc"
  focus: "#5a2776"
  mat: "#302e3e"
typography:
  display:
    fontFamily: "Silkscreen, Tahoma, sans-serif"
    fontSize: "26px"
    fontWeight: 400
    lineHeight: 1.12
  body:
    fontFamily: 'Tahoma, "Segoe UI", "DejaVu Sans", sans-serif'
    fontSize: "14px"
    lineHeight: 1.4
  folio:
    fontFamily: '"DejaVu Sans Mono", Consolas, monospace'
    fontSize: "12px"
    lineHeight: "16px"
rounded:
  square: "0"
spacing:
  control-gap: "5px"
  pane-gap: "7px"
components:
  command:
    backgroundColor: "{colors.chassis}"
    textColor: "{colors.ink}"
    rounded: "{rounded.square}"
    padding: "5px 11px"
  primary-command:
    backgroundColor: "{colors.mint}"
    textColor: "{colors.ink}"
    rounded: "{rounded.square}"
    padding: "5px 11px"
  field:
    backgroundColor: "{colors.field}"
    textColor: "{colors.ink}"
    rounded: "{rounded.square}"
    padding: "5px 8px"
  folio-label:
    typography: "{typography.folio}"
    textColor: "#c8f5e7"
  status:
    textColor: "{colors.muted}"
    padding: "2px 8px"
---

# Design System: Thermal Zine Studio

## Overview

**Creative North Star: The dusk publishing desk**

Thermal Zine Studio frames a bright white receipt in a lilac Windows 9.x–inspired editing window. A violet-to-rose grid with two pixel stars spans the title rail between the studio name and the file commands. Inside the window, the dot pattern defines the edge of the work surface and the paper shows exactly where the artwork begins.

- Square beveled commands and recessed fields.
- A dark proof mat with numbered white folios.
- Original folded-zine pictograms and a pixel-lettered title.

## Colors

The masthead runs from ink violet (#372651) to dusty rose (#8a456f). The grid uses fine rose rows and slanted mint columns. A larger warm star and a smaller mint star sit inside the grid, clear of the file controls. The proof mat uses a fine dot at 12px intervals. Keep mint for the primary output command and distinguish the inspector groups with pale teal (#baded9) for Pages and lilac (#d8c3e4) for Images.

## Typography

Silkscreen sets the studio name at 26px on wide displays, 20px on compact desktops, 18px on phones and 16px at 440px and below. Tahoma and its local fallbacks carry controls and body copy. Inspector section headings use 15px bold. The proof strip and folio numbers use 12px monospace on desktop. The artwork has its own bundled print faces.

The bundled regular Silkscreen webfont credits original designer Jason Kottke and the Silkscreen Project Authors. It ships under the SIL Open Font License 1.1. [Font project](https://github.com/googlefonts/silkscreen) · [Bundled license](thermal_studio/web/zine-silkscreen-LICENSE.txt)

## Layout

Desktop places the proof and an independently scrolling inspector between a top project rail and a bottom output strip. The inspector width is `clamp(320px, 32vw, 420px)`. At 720px and below, proof and inspector share two rows. A short landscape screen (540–720px wide and up to 490px high) recovers the two columns. Shorter screens under 540px wide scroll as a document.

The Whole zine / All pages view fits the folios together in reading order. Zooming into the strip exposes the dots. The 1200 × 760 desktop overview was captured directly in Chromium with Playwright, using the standalone editor at `/` with the bundled five-page Night Shift project in that fitted view. [Desktop capture](distribution/desktop-overview.png) · [Sample project](zines/night-shift.zine.json)

## Elevation & Depth

A 1px light top-left edge and shaded bottom-right edge raise command faces. Pressing a command reverses the bevel. Editable fields have a darker inset edge. Paper casts a soft shadow on the mat, while the queue dialog casts a deeper one across the editor.

## Shapes

Tool pictograms use a 20px square grid and a folded concertina zine as the studio mark. The original Pillow drawing source builds the toolbar sprite, PNG launcher, Windows ICO and macOS ICNS. It includes a dedicated 16px launcher drawing. Preserve the stepped pixels when scaling these assets. [Icon source](packaging/icons/draw_zine_tools.py) · [Toolbar sprite](thermal_studio/web/zine-tools.png)

## Components

- **Commands and fields.** Keep visible command labels alongside their pictograms where they fit. At phone widths the Open and Save controls become 44px squares and retain their text as accessible names. Use labeled native inputs, selects and disclosures for settings.
- **Proof.** Give each overview canvas a page number and accessible name. Keep proof and inspector keyboard-focusable. Use the 2px dashed focus outline in violet on light surfaces and mint on the title rail and proof mat.
- **Status and queue.** Pair the colored status light with text in a polite live region. Use a labeled native dialog for the local queue. The primary face marks Export PNG in the editor and Print queue in the dialog.
- **Plates.** The six bundled photographs are Jack Delano’s November 1942 views of Chicago railroad yards, from the Library of Congress public-domain FSA/OWI negatives. Keep the plate credit available beside its source selector. The register identifies each image, crop and original record. [Photograph register](zines/SOURCES.md)
- **Printed output.** Queue printing displays the saved artwork on white. A folio measures 512 × 720 dots, or about 72.25 × 101.6mm at 180 dpi. Whole-zine PNG export stacks folios at the same native width. The queue instructs the maker to select actual size (100%) in the printer dialog to preserve those dimensions.

## Do's and Don'ts

### Do

- **Do** keep project commands at the top and output commands adjacent to the proof status.
- **Do** preserve the high-contrast white page when adding tools around the proof.

### Don't

- **Don't** use the pixel display face for editable text.
- **Don't** include the star grid, mat, folio captions or other editor chrome in exported or printed artwork.
