"""Send a prepared TM-T70II bitmap through the configured CUPS queue."""

import configparser
import os
import re
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from . import APP_NAME
from .bitmap import prepare_receipt
from .imaging import DPI


BAND_ROWS = 256  # Epson rastertotmtr's maximum band height.


@dataclass(frozen=True)
class PrinterDestination:
    queue: str
    server: str
    name: str


def load_destination() -> PrinterDestination:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if not config_home.is_absolute():
        config_home = Path.home() / ".config"
    path = config_home / "receipt-press" / "printer.ini"
    config = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8") as source:
            config.read_file(source)
    except FileNotFoundError as exc:
        raise ValueError(f"Create {path} with a [printer] section and queue = YOUR_EPSON_QUEUE. "
                         "For a remote CUPS queue, also set server = HOST:PORT.") from exc
    except (OSError, UnicodeError, configparser.Error) as exc:
        raise ValueError(f"Could not read the printer configuration at {path}: {exc}") from exc
    queue = config.get("printer", "queue", fallback="").strip()
    if not queue or queue.startswith("-") or re.search(r"[\s/#\x00-\x1f\x7f]", queue):
        raise ValueError(f"Set queue in the [printer] section of {path} to the Epson CUPS queue name.")
    server = config.get("printer", "server", fallback="").strip()
    if server.startswith("-") or re.search(r"[\s\x00-\x1f\x7f]", server):
        raise ValueError(f"Set server in {path} to the CUPS hostname with optional port, or leave it blank.")
    name = config.get("printer", "name", fallback="").strip()
    return PrinterDestination(queue, server, name or server or queue)


def encode_receipt(image: Image.Image) -> bytes:
    """Encode a receipt as consecutive 1:1 Epson raster graphics bands."""
    dots = prepare_receipt(image).tobytes("raw", "1;I")
    row_bytes = image.width // 8
    # Select the printer, initialize it and set motion units to its native dpi.
    job = bytearray(b"\x1b=\x01\x1b@\x1dP" + bytes([DPI, DPI]))
    for top in range(0, image.height, BAND_ROWS):
        rows = min(BAND_ROWS, image.height - top)
        size = rows * row_bytes
        job.extend(b"\x1b$\x00\x00")  # Left edge of the printable area.
        job.extend(b"\x1d8L" + struct.pack("<I", size + 10))
        # Function 112, monochrome, horizontal and vertical scale 1, color 1.
        job.extend(b"0p0\x01\x011" + struct.pack("<HH", image.width, rows))
        job.extend(dots[top * row_bytes : top * row_bytes + size])
        job.extend(b"\x1d(L\x02\x0002")  # Function 50 prints this band and advances.
    job.extend(b"\x1bJ\x00\x1dVB\x00")  # Feed to the cutter and make one partial cut.
    return bytes(job)


def print_receipt(image: Image.Image) -> str:
    """Submit once and return the CUPS job identifier."""
    data = encode_receipt(image)
    destination = load_destination()
    command = ["lp"]
    if destination.server:
        command.extend(["-h", destination.server])
    command.extend([
        "-d", destination.queue, "-n", "1",
        "-t", APP_NAME, "-o", "raw", "-o", "job-sheets=none,none", "-",
    ])
    try:
        result = subprocess.run(
            command, input=data, capture_output=True, timeout=30, check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Install the CUPS client tools to print from this computer.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"{destination.name} took too long to confirm the job. Check the queue before printing again."
        ) from exc
    if result.returncode:
        detail = result.stderr.decode(errors="replace").strip() or "CUPS reported an error."
        raise RuntimeError(f"Check the Epson queue on {destination.name}. {detail}")
    job_id = re.search(rf"(?<!\S){re.escape(destination.queue)}-\d+(?=\s|$)",
                       result.stdout.decode(errors="replace"), re.IGNORECASE)
    if not job_id:
        raise RuntimeError(f"CUPS returned no job ID. Check {destination.name} before printing again.")
    return job_id.group()
