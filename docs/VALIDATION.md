# LensLab validation record

Verified November 28, 2026, on Windows 11 x64. This record distinguishes automated
synthetic/contract tests from real camera-file and native application checks.

## Environment

- Python 3.12.14, using the project `.venv`.
- PySide6 6.12.0, NumPy 2.5.5, OpenCV headless 4.14.0.94, Pillow 12.3.0.
- SciPy 1.18.1, PyQtGraph 0.14.0, ImageHash 4.3.2, rawpy 0.28.0.
- pytest 9.2.0, pytest-qt 4.5.0, pytest-cov 7.1.0, PyInstaller 6.22.3.
- Full installed versions: `requirements-lock-windows-py312.txt`.
- `pip check`: no broken requirements found.

The machine's `python` command resolves to an inaccessible Windows Store alias. A
project virtual environment was created with the available bundled CPython runtime.
Use `.venv\Scripts\python.exe` or the built application in this checkout.

## Automated suite

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov --cov-report=term --cov-report=xml:coverage.xml
```

**Result: 207 passed; 98.27% measured core line coverage** (1,501 statements, 26 uncovered).
The configured minimum is 85%. Coverage includes numerical analysis, image I/O, configuration,
editing, library and services; GUI/workers are not included in that percentage. There are
19 pytest-qt GUI workflow cases. GUI tests verify worker callbacks execute on the GUI thread.

The suite checks clipping and histograms, blur/detail responses, noise responses on flat
synthetic regions, texture rejection, palettes, deterministic scores and configurable
weights, SSIM, radial falloff, fringing candidates, tiny/narrow images, metadata/GPS and
EXIF orientation, all output formats, source protection, atomic failure cleanup,
collisions, failed/cancelled batches, rename rollback, verified moves, SQLite search,
filters/albums/cascades/version safety, unrelated-database rejection, caching, settings,
and generated scientific reports. GUI flows cover all seven workspaces, editing history,
presets/crops, full-source analysis, ROI overlays, comparison synchronization, laboratory
ROIs, clickable column sorting, text-safe shortcuts, native dialogs and actual output files.

RAW unit tests cover decoder-adapter contracts using controlled doubles, including
embedded JPEG/bitmap orientation, fallback decoding, source dimensions and options.
These tests are not evidence of support for every camera model.

## Native source application

The real window was launched using the Windows Qt platform (no offscreen override),
with an isolated `LENSLAB_HOME` and four generated JPEG targets:

```powershell
.\.venv\Scripts\python.exe main.py --smoke-test .runtime\synthetic-targets
```

**Exit code 0.** Log: `Smoke verification complete: 4 photos; analysis=True`.
This exercises folder import, EXIF, hashing, database persistence, thumbnail workers,
window construction, image display and numerical analysis, followed by a clean close.

Actual Qt screenshots were generated with `scripts/capture_screenshots.py` and visually
inspected. They use clearly labeled synthetic images. A Windows offscreen-platform
font enumeration problem was found and fixed by registering existing system fonts;
no Windows font files are copied into the project or distribution.

## Real RAW file

A development-only fixture from
[rawpy's public test directory](https://github.com/letmaik/rawpy/tree/main/test),
`RAW_CANON_40D_SRAW_V103.CR2`, was downloaded into ignored `.runtime`. Upstream attributes
it to [rawsamples.ch](https://www.rawsamples.ch), under CC BY-NC-SA 4.0 in its test
README. It is used solely for local decoder verification and is **not bundled** in
LensLab, screenshots, tests or the packaged distribution.

Observed source checks:

- Camera EXIF: Canon EOS 40D.
- Full rendered dimensions: 1944 × 1296.
- Embedded preview loaded and labeled as display referred.
- Full RAW decode succeeded with the configured camera white balance and transfer curve.
- Numerical analysis completed at 1000 × 667; the measured result was finite and cached.

The embedded preview's aspect ratio differs slightly from the rendered source; detailed
analysis uses full decoding. ARW/CR3/NEF/RAF/DNG real camera samples have not been exercised.

## Windows package

`LensLab.spec` builds an actual directory distribution under `dist/LensLab`, including
Qt plugins, rawpy libraries, the application icon, algorithm documentation and collected
dependency notices. Build warnings include optional PyQtGraph OpenGL and SciPy imports
not used by the 2D plotting/FFT workflow. Build success alone is not runtime evidence.

Final executable checks used the native Windows Qt platform with separate, isolated
application-data directories:

| Executable check | Result |
| --- | --- |
| `LensLab.exe --smoke-test .runtime\synthetic-targets` | Exit 0; 4 imported JPEG photos; analysis=True |
| `LensLab.exe --smoke-test .runtime\RAW_CANON_40D_SRAW_V103.CR2` | Exit 0; 1 imported RAW photo; analysis=True |

The packaged Qt `qwindows.dll` platform plugin, rawpy extension/LibRaw DLL and license
inventory were verified present. These checks exercise the executable's own bundled
dependencies, including image loading, thumbnails, pHash/FFT and numerical analysis;
they do not run through the source Python environment. Dependency notice collection
was corrected to include extensionless/non-`.txt` license files such as `LICENSE.LibRaw`,
plus complete LGPLv3/GPLv3 texts. License assets were copied into the final bundle after
the code smoke checks; the verified executable code was unchanged.

## Boundaries

No performance claims or benchmarks are made. The suite is synthetic and local, not a
field evaluation of photographic quality. No human artistic-quality labels, exhaustive
RAW camera corpus, clean separate-machine install, macOS/Linux release, network-share
filesystem stress test, or calibrated optical laboratory test has been performed.
Advanced/incomplete behavior is listed in README.md and IMPLEMENTATION_PLAN.md.
