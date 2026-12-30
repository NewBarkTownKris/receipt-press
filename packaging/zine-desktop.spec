# -*- mode: python ; coding: utf-8 -*-
import sys
import tomllib
from importlib.metadata import distribution
from pathlib import Path

packaging_dir = Path(SPECPATH).resolve()
root = packaging_dir.parent
name = "Thermal Zine Studio"
with (root / "pyproject.toml").open("rb") as metadata:
    version = tomllib.load(metadata)["project"]["version"]

asset_patterns = (
    "thermal_studio/zine_icon.png",
    "thermal_studio/web/zine*",
    "thermal_studio/zine_templates/*.json",
    "thermal_studio/zine_assets/*.jpg",
    "thermal_studio/zine_fonts/*.ttf",
    "thermal_studio/zine_fonts/LICENSE.txt",
)
datas = [(str(root / pattern), str(Path(pattern).parent)) for pattern in asset_patterns]
datas.append((str(packaging_dir / "licenses"), "licenses"))
for dependency in ("Pillow", "PyInstaller"):
    package = distribution(dependency)
    for entry in package.files:
        if "licenses" in entry.parts:
            datas.append((str(package.locate_file(entry)), "licenses/" + dependency))

analysis = Analysis(
    [str(packaging_dir / "start_zine_desktop.py")],
    pathex=[str(root)],
    datas=datas,
    excludes=[
        "thermal_studio.printer", "thermal_studio.window", "cups", "tkinter",
        "PySide2", "PyQt5", "PyQt6", "IPython", "numpy", "matplotlib", "pytest",
    ],
)
if sys.platform == "linux":
    # Qt's print dialog uses the host's CUPS installation and printer settings.
    analysis.binaries = [item for item in analysis.binaries if not Path(item[0]).name.startswith("libcups.so")]
exe = EXE(
    PYZ(analysis.pure), analysis.scripts, [],
    exclude_binaries=True, name=name, console=False, upx=False,
    icon=str(packaging_dir / "icons/studio.ico") if sys.platform == "win32" else None,
)
folder = COLLECT(exe, analysis.binaries, analysis.datas, name=name, upx=False)
if sys.platform == "darwin":
    app = BUNDLE(
        folder, name=name + ".app", icon=str(packaging_dir / "icons/studio.icns"),
        bundle_identifier="io.github.newbarktownkris.ThermalZineStudio",
        version=version,
        info_plist={
            "CFBundleShortVersionString": version,
            "LSApplicationCategoryType": "public.app-category.graphics-design",
            "LSMinimumSystemVersion": "14.4",
        },
    )
