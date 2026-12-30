"""Build and verify the offline x86-64 Linux desktop installer."""

import argparse
import io
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

from archive_desktop import APP, COMPANIONS, DIST, ROOT


def check_runtime(app):
    lib = app / "_internal"
    qt = lib / "PySide6/Qt"
    # These are application dependencies even when the build host also has
    # them. Graphics-driver libraries and glibc must match the target OS.
    required = [
        next(lib.glob("libpython3*.so*"), lib / "missing-python"),
        lib / "libcups.so.2", lib / "libnss3.so", lib / "libxcb-cursor.so.0",
        lib / "libxkbcommon-x11.so.0", qt / "libexec/QtWebEngineProcess",
        qt / "plugins/printsupport/libcupsprintersupport.so",
        qt / "plugins/platforms/libqxcb.so", qt / "lib/libQt6WebEngineCore.so.6",
    ]
    for path in required:
        if not path.is_file():
            raise RuntimeError(f"Missing bundled dependency: {path}")
    env = {**os.environ, "LD_LIBRARY_PATH": f"{lib}:{qt / 'lib'}"}
    for path in required:
        result = subprocess.run(["ldd", path], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, check=True)
        if "not found" in result.stdout:
            raise RuntimeError(f"Unresolved dependencies for {path}:\n{result.stdout}")


def archive(app, version, output):
    install = Path(__file__).with_name("install-linux.sh").read_text().replace("@VERSION@", version).encode()
    with output.open("wb") as dest, subprocess.Popen(
        ["xz", "--stdout", "-T2", "--block-size=64MiB", "--x86", "--lzma2=preset=7"],
        stdin=subprocess.PIPE, stdout=dest,
    ) as compressor:
        with compressor.stdin, tarfile.open(mode="w|", fileobj=compressor.stdin) as tar:
            tar.add(app, APP, recursive=False)
            companions = {source.name: source for source in COMPANIONS}
            for entry in sorted(app.iterdir()):
                if entry.name not in companions and entry.name != "install.sh":
                    tar.add(entry, f"{APP}/{entry.name}")
            for name, source in companions.items():
                tar.add(source, f"{APP}/{name}")
            script = tarfile.TarInfo(f"{APP}/install.sh")
            script.mode = 0o755
            script.size = len(install)
            tar.addfile(script, io.BytesIO(install))
        if compressor.wait():
            raise RuntimeError("xz could not finish compressing the Linux installer")


def smoke_test(installer):
    with tempfile.TemporaryDirectory(prefix="zine-linux-install-") as temp:
        work = Path(temp)
        home = work / "test user"
        home.mkdir()
        env = {**os.environ, "HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share"),
               "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache")}
        with tarfile.open(installer, "r:xz") as tar:
            tar.extractall(work, filter="data")
        script = work / APP / "install.sh"
        menu = home / ".local/share/applications/io.github.newbarktownkris.ThermalZineStudio.desktop"
        launcher = home / ".local/bin/thermal-zine-studio-desktop"
        for _ in range(2):
            subprocess.run(["sh", script], env=env, check=True)
        if not menu.is_file() or not launcher.resolve(strict=True).is_relative_to(home):
            raise RuntimeError("The installer did not create a per-user launcher")
        subprocess.run([sys.executable, ROOT / "tests/desktop_smoke.py", launcher],
                       env=env, check=True, timeout=240)
        subprocess.run(["sh", script, "--uninstall"], env=env, check=True)
        if launcher.is_symlink() or menu.exists():
            raise RuntimeError("The uninstaller did not remove its launchers")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64":
        parser.error("Build the Linux installer on x86-64 Linux.")
    with (ROOT / "pyproject.toml").open("rb") as config:
        version = tomllib.load(config)["project"]["version"]
    check_runtime(DIST / APP)
    releases = DIST / "release"
    releases.mkdir(exist_ok=True)
    name = f"thermal-zine-studio-{version}-linux-x86_64.tar.xz"
    with tempfile.TemporaryDirectory(dir=releases) as temp:
        staged = Path(temp) / name
        archive(DIST / APP, version, staged)
        if args.smoke_test:
            smoke_test(staged)
        staged.replace(releases / name)
    print(releases / name)


if __name__ == "__main__":
    main()
