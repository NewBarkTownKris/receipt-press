# Receipt Press

Receipt Press is a Linux desktop app for preparing images for the **Epson TM-T70II** on an 80 mm roll. Drop in a photo, logo or scanned page, adjust it at the printer’s native 512-dot width, and print the bitmap shown in the preview. It also exports a 1-bit PNG at 180 dpi.

## Run

From a checkout, using Python 3.11 or newer, install the app in a virtual environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/receipt-press
```

To open an image directly, pass its path to `receipt-press`. If PySide6 and Pillow are already available in your system Python, you can also run `python3 -m thermal_studio` from the checkout.

## Connect a printer

Printing requires the CUPS client (`lp`) and a queue that accepts raw jobs for an Epson TM-T70II with a 180 dpi head. To find the queue name on a CUPS server, run `lpstat -h printserver.local:631 -p` with your server address.

Create `~/.config/receipt-press/printer.ini` (or `$XDG_CONFIG_HOME/receipt-press/printer.ini` if set). Replace the example values with your own.

```ini
[printer]
server = printserver.local:631
queue = Epson-TM-T70II
name = Print server
```

For a local CUPS queue, omit `server`. The optional `name` is a display label. Preview and PNG export work before you configure a printer.

## Prepare an image

- **Print width** sets the physical size. At 100% the image spans about 72.2 mm. Smaller images stay centered and retain their proportions.
- **Rotate left** and **Rotate right** turn the image 90°. To straighten a scan, enter an **Angle** in 0.1° increments. Positive angles turn clockwise. The app fits the entire rotated image to the selected print width.
- **Photo dither** preserves gradients. For a faded scan, enable **Auto levels** and raise **Darkness** until the midtones look right. **Ordered dither** gives shaded illustrations a regular dot pattern.
- **Black & white threshold** works well for lettering and logos. Increase **Threshold** to pick up paler marks.
- **Fit receipt** shows the whole image. Use **+**, **−** or **Ctrl + mouse wheel** to zoom, then drag or scroll to inspect detail.
- **Print image** submits the prepared dots directly to the configured queue. **Save PNG** exports the same bitmap. The **Open image** menu includes a short tone test strip for comparing your preview with paper.

## Test

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests
```

The tests exercise the desktop workflow, image rendering, and ESC/POS encoding. Print submission is mocked.
