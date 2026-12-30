# Receipt Press

Receipt Press prepares images for the **Epson TM-T70II** on an 80 mm roll. Use the Linux desktop app or host the browser editor for phones, tablets and PCs on your LAN. Both use the same 512-dot renderer, 1-bit PNG export and CUPS print path.

## Use a browser

Open the host's Receipt Press URL and choose an image from your device, drop a file onto the editor, or try the tone test strip. Set the print width, rotate or straighten the image, and adjust its tones. Switch between the original and the processed preview to compare. **Save PNG** exports the processed dots. **Print** sends those dots to the queue configured on the server. Clients only need a browser.

Host the editor on a trusted network. Anyone who can reach it can use its printer. Each browser gets its own editing session. Images can be up to 32 MiB and 64 megapixels. The server removes temporary images after 30 minutes of inactivity or when it shuts down.

## Thermal Zine Studio

Thermal Zine Studio turns photographs and type into pocket-sized, 512-dot publications. Each of its five page layouts includes public-domain railway photographs credited in the [photograph register](zines/SOURCES.md). Replace any plate with your own image, adjust its crop and halftone, and edit the printed wording in **Headers, footers & labels**. Save a portable project or export a one-bit page or strip. See the [templates, finished prints and Epson settings](zines/README.md).

### Download the desktop studio

Choose the installer for your computer or download the CD image for Windows x64, both Mac architectures and Linux x86-64. The desktop studio works offline and includes its Python runtime, image renderer, Qt WebEngine, templates, photographs and typefaces. [Downloads and updates](https://github.com/NewBarkTownKris/receipt-press/releases/latest) · [Installation, settings and printing guide](distribution/README.md)

**Build from source.** Use Python 3.12 on each target OS and architecture. Install the pinned build tools with `python -m pip install -r packaging/desktop-requirements.txt playwright==1.66.1`, then freeze the app with `python -m PyInstaller packaging/zine-desktop.spec`. On Windows (Inno Setup 6) or macOS, run `python packaging/installers.py --smoke-test`. On Linux, run `xvfb-run -a python packaging/build_linux_installer.py --smoke-test`. Collect the four resulting installers in one Linux directory and run `python packaging/build_disc.py PATH_TO_INSTALLERS` with `genisoimage` and `isoinfo` installed. The verified ISO is written beside the installers. [Native build environments and offline checks](.github/workflows/zine-desktop.yml)

Choose **Current page** or **Whole zine**. **Export PNG** saves a 512-dot-wide, one-bit image. **Add to queue** keeps a snapshot on this computer so you can keep editing. When the batch is ready, open **Print queue** and choose your printer in the system dialog.

![Five numbered zine pages on the studio’s proofing surface, beside the page and image controls](distribution/desktop-overview.png)

### Host the existing browser edition

From the repository root, start the standalone app:

```sh
docker compose -f compose.zine.yaml up --build -d
```

Open [Thermal Zine Studio on this computer](http://127.0.0.1:8788/). Each visitor can export PNGs and keep a print queue in their browser.

For phones and other PCs, set `THERMAL_ZINE_LAN_IP` to the host’s LAN address before starting Compose. Set `THERMAL_ZINE_HOSTNAME` if people will use a DNS name and `THERMAL_ZINE_PORT` to choose another published port. For a reverse proxy on the same host, keep the default loopback binding, set `THERMAL_ZINE_HOSTNAME` to the studio’s name and have the proxy forward the original `Host` header. Serve the studio at the root of that host.

To run it directly from a Python 3.11+ checkout:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install 'Pillow>=11.3,<14'
.venv/bin/python -m thermal_studio.web_server --zine-only
```

The integrated Receipt Press editor also opens Thermal Zine Studio at `/zine` with the same templates and controls.

## Host the Receipt Press image editor

### Run with Docker Compose

From the checkout, set the web host’s LAN IP and the CUPS destination. This example publishes port 8787 on one LAN address. Replace the example values before running it.

```sh
export RECEIPT_PRESS_LAN_IP=192.0.2.10
export RECEIPT_PRESS_CUPS_SERVER=printserver.local:631
export RECEIPT_PRESS_QUEUE=Epson-TM-T70II
docker compose up --build -d
```

Open `http://<web-host-LAN-IP>:8787/` on your home network. If using a hostname in the browser, also set `RECEIPT_PRESS_HOSTNAME` to that name before starting Compose. The default listener is loopback when no LAN IP is supplied. The container uses the CUPS client and needs network access to the configured queue. No USB passthrough or desktop display is required.

On TrueNAS SCALE with Docker-based Apps, use **Apps → Discover Apps → ⋮ → Install via YAML**. TrueNAS can build the app from a Git checkout by setting the service's `build.context` to `https://github.com/NewBarkTownKris/receipt-press.git#<full-commit-sha>`. If CUPS is on the same NAS and restricts its clients to loopback or the LAN, use host networking, bind the web server to the NAS LAN IP, and use `127.0.0.1:631` for CUPS. [TrueNAS custom app installation](https://apps.truenas.com/managing-apps/installing-custom-apps/)

### Run the web service from source

From a Linux checkout with Python 3.11 or newer, run the following commands. The headless service uses Pillow and the system CUPS client.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install 'Pillow>=11.3'
.venv/bin/python -m thermal_studio.web_server
```

Open `http://127.0.0.1:8787` on that computer. To serve other devices, replace `192.0.2.10` in the example below with the server’s LAN address, then open that address on port 8787 from your phone or PC.

```sh
.venv/bin/python -m thermal_studio.web_server --bind 192.0.2.10 --port 8787 --allowed-host 192.0.2.10
```

Configure the server’s Epson destination under **Connect a printer** below. The `/healthz` endpoint checks the web service without consuming paper.

## Run the desktop app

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
- In the web editor, select **Tone & detail → Invert tones** to turn light lettering on a dark background into dark lettering on white paper. You can then adjust darkness, contrast and dithering as usual.
- **Black & white threshold** works well for lettering and logos. Increase **Threshold** to pick up paler marks.
- **Fit receipt** shows the whole image. Use **+**, **−** or **Ctrl + mouse wheel** to zoom, then drag or scroll to inspect detail.
- **Print image** submits the prepared dots directly to the configured queue. **Save PNG** exports the same bitmap. The **Open image** menu includes a short tone test strip for comparing your preview with paper.

## Calibrate from a paper strip

Open the [TM-T70II calibration chart](calibration/tm-t70ii-calibration.png) in Receipt Press. To preserve its one-bit samples, set **Print width** to **100%**, **Angle** to **0°**, **Black & white threshold** to **128**, **Darkness** to **0**, **Contrast** to **100%**, and **Auto levels** off. In the web editor, also turn **Invert tones** off. On paper, measure the 50 mm ruler and inspect the 1-, 2-, and 3-dot line pairs. If the ruler is off, check print scaling before judging tones.

Each sample repeats a shaded image and three gray `e8` pairs. Below them, the upper band contains the tone strip's eleven gray steps and the lower band is its continuous ramp. Leave **Auto levels** off to reproduce the comparisons.

- **Photographs.** In the **Photo dither** (Floyd–Steinberg) rows, compare darkness −25, 0, and +25 at 100% contrast. Look for visible shadow detail and highlights that still mark the paper. Then compare contrast 75%, 100%, and 140% at darkness 0. Choose the strip with distinct steps and a smooth ramp.
- **Illustrations.** Compare the **Ordered dither** (4×4 Bayer) samples with the photo samples at the same settings. Look for distinct fills, clean edges, and a dot pattern that suits the drawing. Use the darkness and contrast sweeps for your chosen mode.
- **Text and line art.** Compare thresholds 96, 128, and 176 at darkness 0 and contrast 100%. Choose the lowest value that preserves the strokes you need and keeps the holes in the `8` open. The highest cutoff also picks up the gray specks under the letters, showing the tradeoff on a noisy scan.

Record the mode and numbers from your preferred sample. If you pick darkness and contrast from different strips, confirm the combination on one of your usual images before adopting it as a preset.

To regenerate the PNG, run the [Python generator](thermal_studio/calibration.py) from the repository root with Python 3.11+ and Pillow 11.3+. Add `--image path/to/photo.jpg` to replace the shaded sphere with a crop of your own photo in every sample.

```sh
python -m thermal_studio.calibration -o calibration/tm-t70ii-calibration.png
```

## Test

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests
```

The tests exercise the desktop workflow, image rendering, ESC/POS encoding and web sessions. GitHub Actions also builds the container and checks the upload, rotation and PNG download workflows in desktop and phone-sized Chromium viewports. Test runs use simulated print submissions.
