# Third-party dependencies

Original LensLab code is licensed under MIT. Dependencies retain their own licenses;
the MIT license does not relicense bundled Qt, LibRaw, codecs, fonts, or numerical libraries.
This inventory was checked against installed distribution metadata and upstream notices
on November 28, 2026. `requirements-lock-windows-py312.txt` records the verified environment.

| Direct runtime dependency | Purpose | Upstream license / considerations |
| --- | --- | --- |
| [Python](https://docs.python.org/3/license.html) 3.11+ | Runtime, SQLite, file operations | PSF license; included standard-library components have additional notices |
| [PySide6 / Shiboken6](https://doc.qt.io/qtforpython-6/licenses.html) | Native Qt interface | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only in the installed PySide6 metadata; commercial Qt terms are a separate option. Qt modules and bundled components have their own notices. LensLab uses the LGPL-available Core, Gui, Widgets and graph-related modules. |
| [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt) | Arrays and numerical computations | BSD-3-Clause; installed metadata also lists 0BSD, MIT, Zlib and CC0-1.0 for bundled components |
| [opencv-python-headless](https://github.com/opencv/opencv-python) / [OpenCV](https://github.com/opencv/opencv/blob/4.x/LICENSE) | Filters, gradients, color conversions | OpenCV Apache-2.0; wheel packaging MIT; bundled libraries/codecs carry additional terms in LICENSE-3RD-PARTY.txt. Headless avoids a second Qt runtime. |
| [Pillow](https://pillow.readthedocs.io/en/stable/about.html#license) | Image I/O, EXIF, ICC conversion, raster PDF | MIT-CMU (PIL/Pillow); bundled codecs and LittleCMS have additional notices |
| [SciPy](https://github.com/scipy/scipy/blob/main/LICENSE.txt) | Perceptual-hash transforms and scientific support | BSD-3-Clause; numerical runtime libraries have additional notices |
| [PyQtGraph](https://github.com/pyqtgraph/pyqtgraph/blob/master/LICENSE.txt) | Interactive graphs | MIT; uses PySide6, not PyQt |
| [ImageHash](https://github.com/JohannesBuchner/imagehash) | 64-bit perceptual hashes | BSD-2-Clause |
| [platformdirs](https://github.com/tox-dev/platformdirs/blob/main/LICENSE) | Platform data/cache directories | MIT |
| [rawpy](https://github.com/letmaik/rawpy) | RAW previews and rendering | MIT wrapper; [LibRaw](https://github.com/letmaik/rawpy/blob/main/LICENSE.LibRaw) has LGPL-2.1 / CDDL terms. Official rawpy wheels distribute the LGPL LibRaw variant without GPL demosaic packs. Check the actual wheel's notices and enabled build features. |

Transitive Python runtime dependencies include PyWavelets (MIT), colorama (BSD-3-Clause),
and the PySide6 component wheels and Shiboken6 (Qt terms above). Some PySide6 versions
install WebEngine/PDF component wheels, but LensLab does not import them and the
PyInstaller specification excludes them. NumPy/SciPy/OpenCV/rawpy wheels can include
OpenBLAS, compiler/OpenMP runtimes, image codecs and other native components; preserve
the wheel's full notices rather than relying only on this table.

| Development / build dependency | License |
| --- | --- |
| pytest, pytest-cov, pytest-qt | MIT |
| coverage.py | Apache-2.0 |
| PyInstaller | GPL-2.0-or-later with the bootloader/distribution exception; some files Apache-2.0. [Upstream exception](https://www.pyinstaller.org/en/stable/license.html) allows distributing bundled applications under their own applicable licenses. Dependency obligations still apply. |
| setuptools | MIT |
| packaging, pyinstaller-hooks-contrib | Apache-2.0 / BSD-2-Clause (see installed files) |
| altgraph | MIT |
| pefile | MIT |
| pywin32-ctypes | BSD-3-Clause |
| pluggy, iniconfig | MIT |
| Pygments | BSD-2-Clause |
| typing_extensions | PSF-2.0 |

## Packaged distribution

`python scripts/collect_licenses.py` copies the installed license/notice files and a
version inventory into `build/licenses`. `LensLab.spec` includes that directory and
this document in the directory-based application bundle.

Complete LGPLv3/GPLv3 texts from the Free Software Foundation are included in
`assets/licenses` and copied into the collected notices. The LibRaw LGPL text is
collected from rawpy's `LICENSE.LibRaw` even though its filename has no `.txt` extension.
The verified rawpy runtime reports LibRaw 0.22.2. Source repositories and versions are
recorded alongside those texts; wheel-provided notices remain included as supplied.

When distributing Qt or LibRaw binaries under LGPL, preserve the relevant license and
copyright notices and satisfy the applicable source, modification, replacement/relinking,
and installation-information obligations. Retain access to matching upstream source;
include any modifications and any required offers. Keeping shared libraries in a
directory distribution is useful, but does not by itself establish compliance. Review
the exact wheels and destination distribution's obligations before release.

Windows Segoe UI fonts are loaded from the operating system for headless rendering
when needed; they are **not redistributed**. The SVG/ICO application icon and synthetic
test targets are original LensLab assets. Screenshots show labeled synthetic targets.
No third-party photographs are bundled.
