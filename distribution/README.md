# Thermal Zine Studio for desktop

Design, export and print a zine on your own computer. The desktop download includes the five editable templates, archival photographs, fonts and rendering engine. Once extracted, the app works offline.

## Open the app

Choose the archive for your operating system and processor from the [desktop releases](https://github.com/NewBarkTownKris/receipt-press/releases/latest).

| Platform | Launch |
| --- | --- |
| Windows x64 | Extract the entire ZIP to a folder. Open **Thermal Zine Studio.exe** and keep its accompanying files in that folder. |
| macOS 14.4+ | Choose Apple silicon or Intel to match your Mac. Extract the ZIP, move **Thermal Zine Studio.app** to Applications, then open it. |
| Linux x86-64 | Extract the `.tar.gz` with your archive manager or `tar -xzf`. Open **Thermal Zine Studio** inside the extracted app folder. The build targets Ubuntu 22.04 and compatible graphical desktop environments. |

The Windows download is unsigned and the Mac download is ad-hoc signed without Apple notarization. Your system may ask you to review the app on first launch. [Apple’s guide to opening downloaded apps](https://support.apple.com/en-us/102445)

## Make and print a zine

1. Choose a template or use **Open project** to try the included five-page `night-shift.zine.json`. Replace photographs in **Images**, then set the crop, rotation and halftone for each panel. **Save project** writes an editable JSON file with your uploaded images.
2. Select **Whole zine** to see all pages together in reading order. Zoom in to inspect the dots, or select **Current page** to work on one page. **Export PNG** saves the selected page or the continuous whole-zine strip at its native 512-dot width.
3. Use **Add to queue** to keep a copy of that output. Subsequent edits leave the queued copy intact. Queued items stay in this app’s local profile across launches until you remove them.
4. Open **Print queue**, review the items, and choose **Print queue…**. Choose any printer installed on your computer or a PDF destination offered by your operating system. Printing or canceling leaves the queue available for another copy.

For an Epson TM-T70II with the 180 dpi head, select the 80 mm roll and print at actual size (100%). Each zine page has 512 × 720 dots and should measure about 72.2 × 101.6 mm. Use the printer driver’s paper-length setting to accommodate a whole strip.

## Run from source

From a checkout with Python 3.11+, install the project into a virtual environment and launch the desktop entry point.

| Platform | Commands |
| --- | --- |
| Windows | `py -m venv .venv`, then `.venv\Scripts\python -m pip install .` and `.venv\Scripts\python -m thermal_studio.zine_desktop` |
| macOS and Linux | `python3 -m venv .venv`, then `.venv/bin/python -m pip install .` and `.venv/bin/python -m thermal_studio.zine_desktop` |

The app starts its renderer on this computer’s loopback interface and closes it when you quit. Its desktop print queue uses the operating system’s printer picker. The [photograph register](https://github.com/NewBarkTownKris/receipt-press/blob/main/zines/SOURCES.md) credits the public-domain images used in the templates.

To build a native release on the target operating system, use Python 3.12 with the dependencies in `packaging/desktop-requirements.txt`. Run `python -m PyInstaller --noconfirm packaging/zine-desktop.spec`, then `python packaging/archive_desktop.py`. The archive is written to `dist/release/`.
