# Build on the target operating system. This specification produces a directory bundle.
from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_data_files

root = Path(SPECPATH)
license_dir = root / "build" / "licenses"
if not license_dir.exists():
    raise SystemExit("Run python scripts/collect_licenses.py before packaging.")

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=collect_dynamic_libs("rawpy"),
    datas=[(str(root / "assets"), "assets"), (str(root / "LICENSE"), "."),
           (str(root / "THIRD_PARTY_NOTICES.md"), "."),
           (str(root / "docs" / "ALGORITHMS.md"), "docs"),
           (str(root / "docs" / "PROTOCOLS.md"), "docs"),
           (str(license_dir), "licenses")] + collect_data_files("pyqtgraph", includes=["colors/maps/*.csv"]),
    hiddenimports=["scipy.fftpack", "PIL.ImageCms", "pyqtgraph.exporters"],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
              "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtQml", "PySide6.QtQuick",
              "matplotlib", "IPython", "pytest", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LensLab", debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          icon=str(root / "assets" / "icons" / "lenslab.ico"))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LensLab")
