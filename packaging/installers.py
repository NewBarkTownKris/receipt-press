"""Build and exercise offline native Windows and Mac desktop installers."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from archive_desktop import APP, COMPANIONS, DIST, ROOT


def smoke(executable, cwd):
    subprocess.run([sys.executable, ROOT / "tests/desktop_smoke.py", executable],
                   cwd=cwd, check=True, timeout=240)


def add_companions(folder):
    for path in COMPANIONS:
        shutil.copy2(path, folder / path.name)


def bundle_windows_runtime(folder):
    import pefile  # Installed with PyInstaller on Windows.

    qt = folder / "_internal/PySide6"
    if not (qt / "QtWebEngineProcess.exe").is_file():
        raise RuntimeError("Missing the Qt WebEngine executable")
    modules = [path for path in folder.rglob("*") if path.suffix.lower() in {".dll", ".exe", ".pyd"}]
    included = {path.name.lower() for path in modules}
    system = Path(os.environ["SystemRoot"]) / "System32"
    crt = set()
    import_tables = [pefile.DIRECTORY_ENTRY[key] for key in
                     ("IMAGE_DIRECTORY_ENTRY_IMPORT", "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT")]
    for path in modules:
        with pefile.PE(str(path), fast_load=True) as binary:
            binary.parse_data_directories(directories=import_tables)
            for imp in getattr(binary, "DIRECTORY_ENTRY_IMPORT", []) + getattr(binary, "DIRECTORY_ENTRY_DELAY_IMPORT", []):
                name = imp.dll.decode("ascii").lower()
                if name.startswith(("vcruntime", "msvcp", "concrt", "vcomp")):
                    crt.add(name)
                elif name not in included and not name.startswith(("api-ms-", "ext-ms-")) and not (system / name).is_file():
                    raise RuntimeError(f"{path.name} requires missing DLL {name}")

    # The Qt wheel ships its redistributable MSVC runtime beside the renderer.
    # Supply the same runtime to the executable and its embedded Python DLLs.
    for name in sorted(crt):
        source = qt / name
        if not source.is_file():
            raise RuntimeError(f"Missing Qt redistributable runtime {name}")
        for directory in (folder, folder / "_internal"):
            shutil.copy2(source, directory / name)
    print("Bundled MSVC runtime:", ", ".join(sorted(crt)), flush=True)


def windows_installer(output, workspace, version, test):
    folder = workspace / APP
    shutil.copytree(DIST / APP, folder)
    add_companions(folder)
    bundle_windows_runtime(folder)

    compiler = shutil.which("iscc") or Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe"
    script = workspace / "install.iss"
    script.write_text(rf"""[Setup]
AppId=io.github.newbarktownkris.ThermalZineStudio
AppName={APP}
AppVersion={version}
AppPublisher=NewBarkTownKris
AppUpdatesURL=https://github.com/NewBarkTownKris/receipt-press/releases/latest
DefaultDirName={{localappdata}}\Programs\{APP}
PrivilegesRequired=lowest
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={{app}}\{APP}.exe
SetupIconFile={ROOT / 'packaging/icons/studio.ico'}
OutputDir={output.parent}
OutputBaseFilename={output.stem}
Compression=lzma2/ultra64
SolidCompression=yes
DisableProgramGroupPage=yes

[Files]
Source: "{folder}\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{{userprograms}}\{APP}"; Filename: "{{app}}\{APP}.exe"; WorkingDir: "{{app}}"
""", encoding="utf-8-sig")
    subprocess.run([compiler, "/Qp", script], check=True)
    if test:
        installed = workspace / "installed"
        flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
        subprocess.run([output, *flags, f"/DIR={installed}"], check=True, timeout=180)
        try:
            smoke(installed / (APP + ".exe"), workspace)
        finally:
            subprocess.run([installed / "unins000.exe", *flags], check=True, timeout=180)
        if (installed / (APP + ".exe")).exists():
            raise RuntimeError("Uninstall left the executable behind")


MACHO_MAGIC = {bytes.fromhex(number) for number in
               ("feedface", "cefaedfe", "feedfacf", "cffaedfe", "cafebabe", "cafebabf", "bebafeca", "bfbafeca")}


def audit_mac_bundle(bundle):
    # PyInstaller rewrites @rpath references into Contents/Frameworks. Reject links
    # into the runner's Python, Homebrew or build tree before shipping the app.
    frameworks = bundle / "Contents/Frameworks"
    binaries = []
    for path in bundle.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as source:
            if source.read(4) in MACHO_MAGIC:
                binaries.append(path)
    if not binaries:
        raise RuntimeError("App bundle contains no Mach-O binaries")
    for start in range(0, len(binaries), 50):
        deps = subprocess.check_output(["otool", "-L", *binaries[start:start + 50]], text=True)
        for line in deps.splitlines():
            if not line.startswith("\t"):
                current = Path(line.split(" (architecture")[0].rstrip(":"))
                continue
            name = line.strip().split(" (compatibility version")[0]
            if name.startswith(("/usr/lib/", "/System/Library/")):
                continue
            if name.startswith("@rpath/"):
                dest = frameworks / name.removeprefix("@rpath/")
            elif name.startswith("@loader_path/"):
                dest = current.parent / name.removeprefix("@loader_path/")
            elif name.startswith("@executable_path/"):
                dest = bundle / "Contents/MacOS" / name.removeprefix("@executable_path/")
            else:
                raise RuntimeError(f"{current.name} links to external library {name}")
            if not dest.exists() or not dest.resolve().is_relative_to(bundle.resolve()):
                raise RuntimeError(f"{current.name} cannot resolve {name} inside the app")
    print(f"Checked library references in {len(binaries)} bundled binaries", flush=True)


def mac_installer(output, workspace, test):
    stage = workspace / "contents"
    stage.mkdir()
    app_name = APP + ".app"
    bundle = stage / app_name
    subprocess.run(["ditto", DIST / app_name, bundle], check=True)
    audit_mac_bundle(bundle)
    add_companions(stage)
    (stage / "Applications").symlink_to("/Applications", target_is_directory=True)
    subprocess.run(["hdiutil", "create", "-srcfolder", stage, "-volname", APP, "-fs", "HFS+",
                    "-format", "ULMO", output], check=True)
    if test:
        mount = workspace / "disk"
        mount.mkdir()
        subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, output], check=True)
        installed = workspace / app_name
        try:
            subprocess.run(["ditto", mount / app_name, installed], check=True)
        finally:
            subprocess.run(["hdiutil", "detach", mount], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", installed], check=True)
        smoke(installed / "Contents/MacOS" / APP, workspace)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", action="store_true", help="Install the packaged app and test it locally")
    args = parser.parse_args()
    with (ROOT / "pyproject.toml").open("rb") as source:
        version = tomllib.load(source)["project"]["version"]
    if sys.platform == "win32" and platform.machine().lower() in {"amd64", "x86_64"}:
        suffix = "windows-x86_64.exe"
    elif sys.platform == "darwin" and platform.machine() in {"arm64", "x86_64"}:
        suffix = f"macos-{platform.machine()}.dmg"
    else:
        parser.error("Build this installer on an x64 Windows machine or a supported Mac.")
    release = DIST / "release"
    release.mkdir(exist_ok=True, parents=True)
    name = f"thermal-zine-studio-{version}-{suffix}"
    with tempfile.TemporaryDirectory(dir=release) as temp:
        workspace = Path(temp)
        output = workspace / name
        if sys.platform == "win32":
            windows_installer(output, workspace, version, args.smoke_test)
        else:
            mac_installer(output, workspace, args.smoke_test)
        output.replace(release / name)
    print(release / name)


if __name__ == "__main__":
    main()
