"""Archive the native PyInstaller build and optionally test the extracted download."""

import argparse
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
APP = "Thermal Zine Studio"
COMPANIONS = (
    ROOT / "distribution/README.md",
    ROOT / "zines/SOURCES.md",
    ROOT / "zines/night-shift.zine.json",
)


def make_archive(output):
    folder = DIST / APP
    if sys.platform == "darwin":
        app = folder.with_suffix(".app")
        # ditto preserves executable modes and framework symlinks in Finder ZIPs.
        subprocess.run(["ditto", "-c", "-k", "--keepParent", app, output], check=True)
        with ZipFile(output, "a", compression=ZIP_DEFLATED) as archive:
            for source in COMPANIONS:
                archive.write(source, source.name)
    elif sys.platform == "win32":
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            for source in folder.rglob("*"):
                if source.is_file():
                    archive.write(source, source.relative_to(DIST))
            for source in COMPANIONS:
                archive.write(source, f"{APP}/{source.name}")
    else:
        with tarfile.open(output, "w:gz", compresslevel=5) as archive:
            archive.add(folder, arcname=APP)
            for source in COMPANIONS:
                archive.add(source, arcname=f"{APP}/{source.name}")


def smoke_test(archive):
    with tempfile.TemporaryDirectory(prefix="zine-download-") as temp:
        unpacked = Path(temp)
        if sys.platform == "darwin":
            subprocess.run(["ditto", "-x", "-k", archive, unpacked], check=True)
            executable = unpacked / (APP + ".app") / "Contents/MacOS" / APP
        elif sys.platform == "win32":
            with ZipFile(archive) as bundle:
                bundle.extractall(unpacked)
            executable = unpacked / APP / (APP + ".exe")
        else:
            with tarfile.open(archive, "r:gz") as bundle:
                bundle.extractall(unpacked, filter="data")
            executable = unpacked / APP / APP
        subprocess.run(
            [sys.executable, ROOT / "tests/desktop_smoke.py", executable],
            cwd=unpacked, check=True, timeout=240,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", action="store_true", help="exercise the extracted desktop app")
    args = parser.parse_args()
    system = {"win32": "windows", "darwin": "macos", "linux": "linux"}[sys.platform]
    cpu = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(cpu, cpu)
    with (ROOT / "pyproject.toml").open("rb") as metadata:
        version = tomllib.load(metadata)["project"]["version"]
    suffix = "tar.gz" if system == "linux" else "zip"
    name = f"thermal-zine-studio-{version}-{system}-{arch}.{suffix}"
    release = DIST / "release"
    release.mkdir(parents=True, exist_ok=True)
    # Publish a complete archive, even when a local rebuild is interrupted.
    with tempfile.TemporaryDirectory(dir=release) as temp:
        output = Path(temp) / name
        make_archive(output)
        if args.smoke_test:
            smoke_test(output)
        output.replace(release / name)
    print(release / name)


if __name__ == "__main__":
    main()
