# Thermal Zine Studio

Design a receipt-sized zine, save an editable project, and export a one-bit PNG or print through your computer’s printer dialog. The desktop app works offline. Each installer includes Python, Pillow, Qt, the embedded web engine, fonts, archival photographs and five editable templates.

**Updates and source code** are on GitHub. Choose the latest desktop release to update an existing installation. [Download updates](https://github.com/NewBarkTownKris/receipt-press/releases/latest) · [Thermal Zine Studio repository](https://github.com/NewBarkTownKris/receipt-press)

## Install

On the CD, open the folder for your operating system. If you downloaded a single installer from GitHub, start with that file. For updates, save your open project and quit the app before installing.

| System | Steps |
| --- | --- |
| Windows 10 (1809 or newer) or Windows 11, x64 | In `Windows`, open the `.exe` installer. Complete the setup for your user account, then launch **Thermal Zine Studio** from Start. To uninstall, use **Installed apps** or **Apps & features**. |
| macOS 14.4 or newer | In **Apple menu → About This Mac**, look for **Chip** (Apple silicon, `arm64`) or **Processor** (Intel, `x86_64`). Open the matching `.dmg` in `macOS`, drag **Thermal Zine Studio.app** to **Applications** (or your personal `~/Applications`), then eject the disk image and launch the app from Applications. |
| Linux x86-64, Ubuntu 22.04 or compatible desktop | Extract the `.tar.xz` from `Linux` into a writable folder. Open a terminal inside the extracted **Thermal Zine Studio** folder and run `./install.sh` as your regular user. Launch **Thermal Zine Studio** from the applications menu. |

The app uses your operating system’s graphical desktop and printer services. To print, add the printer you want to use in your operating system first. PNG export works without a printer.

Windows setup is unsigned, and the Mac app is ad-hoc signed. If macOS asks for first-launch approval, follow [Apple’s guide to opening downloaded apps](https://support.apple.com/en-us/102445). On Windows N editions, if the app reports a missing Media Foundation DLL, install the Media Feature Pack for your Windows version and restart. [Microsoft’s Media Feature Pack guide](https://support.microsoft.com/en-us/windows/experience/platform-variants/media-feature-pack-list-for-windows-n-editions)

## Make your first zine

1. Under **Pages**, choose a **Template**. Start with a photographic essay, negative collage, experimental typography, contact sheet or collectible receipt. For a finished five-page example, use **Open project** and choose the bundled `night-shift.zine.json`.
2. Edit the title and page text. Expand **Headers, footers & labels** to change the branding or clear a label. The token `{folio}` expands to the page number and count. On the collectible receipt, `{serial}` inserts its generated ID.
3. Under **Images**, choose an **Editing panel**. Pick an **Image source** or **Upload** your own. Use **Image framing** to rotate in quarter turns and move the crop with horizontal and vertical focus. The caption and tone controls belong to the selected panel.
4. Use **Add page**, **Move earlier**, **Move later** or **Remove page** to arrange up to 12 pages. **Save project** writes editable JSON with page order, text, settings and uploaded images. Keep that file for future edits.
5. Under **Output**, choose **Current page** to inspect one page or **Whole zine** to see every page in order. **Zoom** changes only the on-screen view. **Export PNG** saves the current page or one continuous strip at 512 dots wide.

## Choose image settings

| Halftone | When to use it |
| --- | --- |
| Floyd–Steinberg | Photographs and gradual changes in tone. Try this first for faces, steam and shadow detail. |
| Ordered · 4 × 4 Bayer | Illustrations and flat fills when a regular dot pattern suits the image. |
| Black & white threshold | Clean logos, type and line art. Raise **Threshold** to turn more gray pixels black. Lower it if small letter openings fill in. |
| Shaded document | Photographed text or drawings on unevenly lit paper. Sauvola sets a local threshold in each 31 × 31-dot neighborhood. Selecting it starts the panel at darkness 0, contrast 100% and Auto levels off. |

**Darkness** shifts midtones toward black or white. **Contrast** controls the separation between light and dark tones. **Auto levels** stretches the panel’s tonal range. **Invert tones** reverses light and dark before halftoning. Change one setting at a time and inspect small letters or highlights at high zoom.

An uploaded PNG stays byte-for-byte original when it fits the 1 MiB per-image, 4-megapixel and 8 MiB total image budgets. Larger images may be resized and compressed. **Save project** retains the editable source. **Export PNG** produces the final black-and-white dots.

## Print at the designed size

1. Choose **Current page** or **Whole zine**, then **Add to queue**. Each queue item is a snapshot of the output at that moment. Later edits apply to future queue items.
2. Open **Print queue**, review the items, then choose **Print queue…** to select an installed printer or an available PDF destination. Queue items stay in the local profile until you remove them.
3. Select the correct paper in the system dialog. Each 512 × 720-dot zine page is designed at 180 dpi, about **72.25 × 101.6 mm**. For an 80 mm Epson TM-T70II with the 512-dot head, use the 80 mm roll and **Actual size / 100%**. Allow sufficient paper length for the selected output. On other printers, choose the paper size and scaling appropriate to their printable width.

The CD root includes `SHA256SUMS.txt` for checking the installer files. To create a physical CD from the downloaded ISO, use your recording software’s **Burn disc image** command.
