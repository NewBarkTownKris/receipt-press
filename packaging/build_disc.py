"""Make and verify a release CD from four finished desktop installers on Linux.

Requires genisoimage and isoinfo (Ubuntu package: genisoimage).
"""

import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parents[1]
CAPACITY = 750_000_000
PACKAGES = (
    ("Windows", "windows-x86_64.exe"),
    ("macOS", "macos-arm64.dmg"),
    ("macOS", "macos-x86_64.dmg"),
    ("Linux", "linux-x86_64.tar.xz"),
)


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify(image, contents, digests):
    names = {"/" + path.relative_to(contents).as_posix() for path in contents.rglob("*")}
    for namespace in ("-J", "-R"):
        inspect = ["isoinfo", namespace, "-i", str(image)]
        listing = subprocess.check_output([*inspect, "-f"], text=True).splitlines()
        if set(listing) != names:
            raise ValueError(f"Disc directory listing differs from source files ({namespace}).")
        for relative, expected in digests.items():
            with subprocess.Popen([*inspect, "-x", "/" + relative], stdout=subprocess.PIPE) as readback:
                actual = hashlib.file_digest(readback.stdout, "sha256").hexdigest()
                if readback.wait() != 0 or actual != expected:
                    raise ValueError(f"Disc readback failed for {relative} ({namespace}).")


def build(source, output, version):
    source = source.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        disc = work / "disc"
        disc.mkdir()
        hashes = {}
        for platform, suffix in PACKAGES:
            filename = f"thermal-zine-studio-{version}-{suffix}"
            package = source / filename
            if not package.is_file() or not package.stat().st_size:
                raise ValueError(f"Missing or empty installer: {package}")
            folder = disc / platform
            folder.mkdir(exist_ok=True)
            (folder / filename).symlink_to(package)
            hashes[f"{platform}/{filename}"] = digest(package)
        readme = disc / "README.md"
        readme.write_bytes((ROOT / "distribution/README.md").read_bytes())
        hashes[readme.name] = digest(readme)
        manifest = disc / "SHA256SUMS.txt"
        manifest.write_text("".join(f"{hashes[name]}  {name}\n" for name in sorted(hashes)), encoding="ascii")
        hashes[manifest.name] = digest(manifest)

        image = work / "studio.iso"
        subprocess.run([
            "genisoimage", "-quiet", "-follow-links", "-iso-level", "3", "-r", "-J",
            "-V", "THERMAL_ZINE_STUDIO", "-o", str(image), str(disc),
        ], check=True)
        size = image.stat().st_size
        if size > CAPACITY:
            raise ValueError(f"CD needs {size:,} bytes; capacity is {CAPACITY:,}.")
        verify(image, disc, hashes)
        image.replace(output)
    print(f"{output} ({size:,} bytes, {CAPACITY - size:,} bytes free)")


def main():
    with (ROOT / "pyproject.toml").open("rb") as metadata:
        version = tomllib.load(metadata)["project"]["version"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing the four versioned native packages")
    parser.add_argument("-o", "--output", type=Path, help="ISO path (default: beside the native packages)")
    args = parser.parse_args()
    output = args.output or args.source / f"thermal-zine-studio-{version}-desktop-cd.iso"
    if output.suffix.lower() != ".iso":
        parser.error("Choose an output filename ending in .iso.")
    try:
        build(args.source, output, version)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
