# LensLab 0.2 validation

Checked on Windows x64, December 14, 2026. See [measurement protocols](PROTOCOLS.md)
for the experimental conditions required to interpret these outputs.

## Reproduce the automated checks

Use a Python 3.12 virtual environment and the Windows dependency lock. This run
used CPython 3.12.16, PySide6 6.12.0, NumPy 2.5.5, OpenCV 4.14.0.94, Pillow 12.3.0,
SciPy 1.18.1, rawpy 0.28.0, PyQtGraph 0.14.0 and PyInstaller 6.22.3.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q --cov --cov-report=term --cov-report=xml:coverage.xml
.\.venv\Scripts\python.exe scripts\capture_screenshots.py
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

**233 tests passed with 95.08% core line coverage.** The threshold is 85%.
The denominator covers numerical analysis, image I/O, configuration, editing,
library and services. GUI and worker code is exercised separately by the suite
and excluded from the percentage. The dependency check found no conflicts.

The Qt tests run offscreen. They open eleven workspaces, check thread callbacks,
selection, editing, shortcuts, native dialog wiring, compare modes, automatic
alignment, exports, region analysis, plots, session persistence and repeat runs.
Screenshot generation captures live widgets and plots using locally generated
targets. No original photograph, camera benchmark or sensor specification is
represented by those screenshots.

## Numerical regression criteria

These are acceptance criteria on controlled arrays, not tolerances for real equipment.

| Controlled input | What the tests require |
| --- | --- |
| Gaussian edge spread, σ = 0.6, 1, 1.5, 2.5 pixels | MTF50 within 3.5% of √(ln 2 / 2)/(πσ) in both orientations. Withhold crossings beyond Nyquist. |
| Known +1.2 and −0.55 px offsets | Recover both signed lateral shifts within 0.02 px. Reject weak, undersized and axial edges. |
| Half-bright corner cells | Recover one stop of loss. Blur a textured corner and verify reduced regional energy. |
| Nine ray-projected checkerboards with radial and tangential distortion | Reprojection RMS below 0.5 px, recovered k1 within 0.04 of −0.18, focal scale within 4% of 590 px. Reject identical poses. |
| Bayer adapter with visible phase differing from nominal tile | Correct channel offsets and negative black-subtracted samples. Reject unsupported mosaics. |
| Five simulated integration times with five dark and flat repeats each | Recover 0.5 DN/e⁻ within 3%, 3 DN read RMS within 0.06 DN, equivalent 4 e⁻/s mean slope within 4%, and 2% PRNU within 0.05 percentage points. Detect an injected defect and check SNR, headroom and clipping. |
| Repeated polynomial levels | Verify SD and standard error, recover coefficients, and retain flagged samples. |
| Float ramp, bracket, known translation and split-focus pair | Preserve 4,096 distinct output levels, recover simulated radiance, test registration errors only in valid overlap, and check improved detail after stacking. |
| 2,006 database records | Check filtered row count, last page and bulk analysis summary. This is a functional test, not a speed benchmark. |

Tests also cover exposure, noise, clipping, tiny images, EXIF orientation, GPS handling,
hash checks, corrupt and missing sources, cancellations, collision handling, file
moves and rollback, cache invalidation, SQLite compatibility, unrelated database
protection, stable-folder polling and report escaping. The gPhoto2 test uses a
subprocess double to verify capture arguments and separate destinations.

## Real file and packaged application

A [Nikon D3S NEF from the rawpy test corpus](https://github.com/letmaik/rawpy/tree/main/test)
(`iss030e122639.NEF`) was used only as a local fixture. Source checks decoded its
4,284 × 2,844 visible mosaic into four Bayer planes at distinct offsets, read
0.625 s and ISO 3200, and produced a full linear RGB rendering. This tests
one decoder path. It cannot validate photon transfer or dark current on a camera.
No third-party camera file is included in the repository or archive.

The native Windows smoke command opens the real window, imports files, runs
Analyze and loads both Studio scopes. Use a fresh application-data directory
for each invocation so prior library contents cannot mask an import failure.

```powershell
$env:LENSLAB_HOME = Join-Path $PWD '.runtime\verify-raster'
.\dist\LensLab\LensLab.exe --smoke-test .runtime\synthetic-targets
```

The source application exited 0 with four synthetic JPEGs. The packaged app
exited 0 on separate runs with four JPEGs and one Nikon NEF. Logs recorded
analysis success and Studio scope loading. The ZIP passed the Python zipfile
integrity test and the archive hash matched the SHA-256 sidecar. The package
contains the native Qt platform plugin, LibRaw DLL, plot color maps, measurement
guide, Python license and dependency notices. PyInstaller warnings concerned
optional OpenGL and a SciPy hidden import. The exercised workflows succeeded.

## Verification boundaries

No physical tethered camera, calibrated optical bench, real controlled sensor
series, external timing reference, clean second PC, network-share stress run
or native macOS/Linux package was tested. The portable Windows build is unsigned.
External gPhoto2 availability and device support depend on the host system.
For real measurements use the acquisition checks in the guide, inspect residuals
and repeat with independent data before making any accuracy claim.
