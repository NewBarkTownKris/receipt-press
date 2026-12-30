# Night Shift · Yard Work

A five-page issue for **Thermal Zine Studio** built from six of Jack Delano’s public-domain photographs of the Illinois Central Railroad yards in Chicago in November 1942. Follow a locomotive into the yard, look out through the tower windows and step inside the roundhouse. Each template starts from a grayscale scan and makes a fresh halftone at the size of the printed panel. The [photograph register](SOURCES.md) identifies each negative, its crop and the Library of Congress rights statement.

[Open the five-page project](night-shift.zine.json) · [Full-length print PNG](examples/night-shift.png)

![Five finished layouts, in order: photographic essay, negative collage, experimental typography, contact sheet and collectible receipt](preview.jpg)

| Page | Editable project | Finished PNG |
| --- | --- | --- |
| Photographic essay | [Template](../thermal_studio/zine_templates/photographic-essay.json) | [PNG](examples/photographic-essay.png) |
| Negative collage | [Template](../thermal_studio/zine_templates/negative-collage.json) | [PNG](examples/negative-collage.png) |
| Experimental typography | [Template](../thermal_studio/zine_templates/experimental-typography.json) | [PNG](examples/experimental-typography.png) |
| Contact sheet | [Template](../thermal_studio/zine_templates/contact-sheet.json) | [PNG](examples/contact-sheet.png) |
| Collectible receipt | [Template](../thermal_studio/zine_templates/collectible-receipt.json) | [PNG](examples/collectible-receipt.png) |

## Edit an issue

1. Launch Thermal Zine Studio on your computer or open the browser edition. Start with a template or open a saved project. Under **Page text**, open **Headers, footers & labels** to change the wording printed on this page. You can replace the archive name, clear a footer, or rename a contact-sheet frame. Reset an individual label to restore its template wording. Include `{folio}` to print the current page number and page count, or `{serial}` on a collectible receipt to print its generated accession code.
2. Select a slot and choose a bundled frame or upload a photo. The project keeps the original PNG, including transparency and metadata, when it fits the 1 MiB per-image, 4-megapixel and 8 MiB project image limits. Under **Image framing**, rotate the image or move the crop across its width or height to bring the subject into the frame. Receipt Press crops the continuous-tone image before halftoning it at the panel’s exact dot size.
3. Under **Halftone**, try **Floyd–Steinberg** for the steam and roundhouse shadows, **Ordered · 4 × 4 Bayer** for the run of control levers, or **Black & white threshold** for a silhouette against a tower window. Choose **Shaded document** for lettering on unevenly lit paper. It sets a local threshold in a 31 × 31-dot window and starts the selected panel at darkness 0, contrast 100% and Auto levels off. You can still adjust its tones or invert it.
4. Add or rearrange pages to build an issue of up to 12 pages. Save the project JSON to keep the text, page order, panel settings and embedded copies of your uploads. Bundled plates are referenced by ID. Reopen the JSON to make another edition.
5. Choose **Whole zine** to preview all pages together in reading order. Export the continuous strip as a PNG, or choose **Current page** to export a single folio. Both outputs use the dots shown in the preview.

Projects from earlier releases still open. Slots that reference a built-in frame now use the corresponding archive photograph. Uploaded images are embedded in the project and keep their original contents.

## Generate from Python

From the repository root with Python 3.11+ and Pillow 11.3+, render the complete issue or just its second page:

```sh
python -m thermal_studio.zine zines/night-shift.zine.json -o night-shift.png
python -m thermal_studio.zine zines/night-shift.zine.json --page 2 -o negative.png
```

The CLI and WebUI use the same layout and panel renderer. For a reusable starting point, copy any template JSON above. Edit the text fields or each panel's `settings`. The `mode` values are `photo`, `ordered`, `threshold` and `sauvola` (Shaded document). To adjust a panel’s crop, add a `framing` object alongside its `settings`, such as `{"x": 50, "y": 0, "rotation": 90}` for a clockwise quarter-turn and a top-centered crop. Coordinates are whole percentages of the available crop travel. The default is centered at zero rotation.

For custom printed labels, add a `labels` object to the page. For example, `"labels": {"header_left": "RIVER STREET PRESS", "footer_left": "", "footer_right": "Issue 7 · {folio}"}` customizes a photographic essay. Omit a key to use the template default. Save a project from the editor to see the names of the fields you customized. On a collectible receipt, the punch marks encode the eight hexadecimal digits printed on the stub. They disappear if you clear the stub code or replace it with ordinary text.

## Print on an Epson TM-T70II

Use the **80 mm roll** and the **180 dpi, 512-dot** profile used by Receipt Press. Each page is **512 × 720 dots**, about **72.2 × 101.6 mm** of image on paper. The five-page issue is **512 × 3,600 dots**, or **508 mm** before feed and cut.

- In the desktop or standalone browser studio, select **Current page** or **Whole zine**, then **Add to queue**. Review the snapshots in **Print queue** and choose the Epson in the print dialog. Select the loaded paper and use 100% or actual size. In a browser, turn off printed headers and footers. **Export PNG** saves the same dots as a file.
- When printing directly from integrated Receipt Press, select one page for a single cut or the whole strip for an accordion zine. Fold at the page boundaries, every 101.6 mm of image, alternating fold direction.
- If reopening an exported PNG in the image editor, set width **100%**, rotation **0°**, mode **Black & white threshold**, threshold **128**, darkness **0**, and contrast **100%**. Turn **Auto levels** and **Invert tones** off. These settings preserve the halftone dots already in the file.
- For a new roll, use the [calibration chart](../calibration/tm-t70ii-calibration.png). Check the 50 mm ruler first. If shadow detail fills in, reduce darkness on that panel in the editable project and export again.
