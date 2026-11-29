# LensLab

**A private, native photography analysis and management studio.** Import a referenced
photo library, inspect technical characteristics, compare shots, organize a selection,
make non-destructive adjustments, and export photographs or measured reports.

Python + PySide6, with local OpenCV/NumPy processing and SQLite persistence. No accounts,
API keys, paid services, network connection or external AI models are used at runtime.

![LensLab analysis workspace](docs/screenshots/analysis.png)

Actual application screenshot showing a labeled, procedurally generated test target.
It is not a mockup or a third-party photograph. More screenshots:
[Library](docs/screenshots/library.png) · [Editing](docs/screenshots/editing.png).

## Install and launch

Use 64-bit **Python 3.11 or newer**. Windows 11 / Python 3.12 is the verified environment.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Where `python` is configured, the equivalent is:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Windows users can subsequently double-click `Start-LensLab.bat`. A built directory
distribution runs from `dist\LensLab\LensLab.exe` without a separate Python installation;
keep the entire directory together. Open a library or import paths on launch:

```powershell
.\.venv\Scripts\python.exe main.py --library "D:\Photos\portfolio.sqlite" "D:\Photos\Session"
```

The source also targets macOS/Linux, but native interaction and packaging there have
not been validated. Linux may require distribution-provided Qt/XCB system libraries.
RAW camera support depends on the installed LibRaw version.

## Photography workflow

1. **Library:** import files or recursive folders, or drop local paths into the window.
   Originals stay in place. Use grid/details, adjustable thumbnails, Ctrl/Shift selection,
   search, sorting and filters. Search matches filenames, tags, notes and metadata.
2. **Organize:** rate 0–5, favorite, accept/reject/review, and save tags/private notes.
   Ratings, favorites and flags apply to selected photos; tags/notes apply to the current
   photo. Create virtual albums from the sidebar and add members from the Photo menu.
3. **Analyze:** inspect RGB/luminance/hue/saturation histograms, linear/log counts,
   clipping, zebras, false color, focus peaking, sharpness/noise maps and experimental
   fringing. Metric tooltips explain interpretation. Hover to sample RGB/HEX; click
   the status sample or a palette swatch to copy HEX.
4. Drag an **ROI** to measure a full-source crop. Global cached results stay intact.
   Reselect a photo or run Analyze selection to restore global measurements. Optional
   full-resolution analysis uses more memory; standardized previews are the default.
5. **Compare:** select up to four photos. Use synchronized zoom/pan, two/four views,
   corresponding ROIs, or one photo's before/after recipe. Confirm alignment for split,
   opacity overlay, difference and SSIM. Incompatible aspect ratios are refused for
   composites; side-by-side views preserve each source's shape.
6. **Edit:** adjust exposure/tones/color/detail with individual resets, undo/redo,
   rotation/flips and presets. To crop, enable Select crop on original, drag, then Apply
   crop. Presets can be applied to multiple selected photos. Export renders full sources.
7. **Tools:** review exact/perceptual duplicates and bursts, inspect suggested candidates,
   and manually select what to retain or move. Conversion, rename previews, verified
   review-folder moves, contact sheets, crops/channels/RAW previews and reports are wired.
   Nothing is automatically rejected or deleted.
8. **Statistics:** explore filtered distributions, settings usage, storage, aperture/detail
   and ISO/noise relationships. Library filters include dates, camera, lens, album, rating,
   ISO, focal length, file type and detected issue. Export CSV or interactive charts as PNG.

Use **Refresh sources** after external changes. Refresh discovers new files, flags missing
sources, and recognizes byte-identical renamed/moved files found under known roots. Explicit
relinking verifies SHA-256 before retaining a missing photo's organization. The latest library,
window size, main panel widths, sidebar preference and settings persist between sessions.

## Implemented capabilities

| Workspace | Features |
| --- | --- |
| Library | Referenced-file SQLite library, incremental recursive import, drag/drop, lazy cached thumbnails, grid/details, filmstrip, multi-selection, ratings/favorites/flags, tags/notes, virtual albums, search/filtering |
| Viewer | EXIF orientation, wheel zoom, drag pan, fit/100%/preset zoom, full-source loading on demand, full-screen previous/next, preview rotation, double-click zoom, pixel sampling, thirds/golden/grid/crosshair |
| Analysis | RGB/luminance clipping and percentiles, Laplacian/Tenengrad/Canny/local/FFT detail, configurable regional grid, robust flat-region luma/chroma noise with confidence, HSV/palette/colorfulness, explainable weighted technical score |
| Compare | Two/four views, synchronized viewing, before/after, split/overlay/difference, metadata/measurement table, SSIM with alignment acknowledgement, corresponding ROIs |
| Edit | Exposure, brightness, contrast, highlights/shadows, saturation/vibrance/gamma, visual temperature/tint, unsharp masking, basic Lab noise smoothing, grayscale, crop, rotation/flips, undo/redo, saved/batch presets |
| Tools | Indexed pHash groups, SHA-256 exact duplicates, bursts and manual review; confirmed rename/move, contact sheets, extraction, reports, source relinking, storage/cache inspection |
| Statistics & lab | Filtered interactive distributions and CSV/PNG export; controlled aperture/ISO/focal-length series, consistent ROI, uniform-target vignetting and experimental fringing |
| Settings | Dark/light, accent, folders, thumbnail/cache limits, resolution/grid/palette/noise confidence, clipping, quality weights, RAW preview preference, coordinate units and export quality |

## Formats, exports and privacy

- Raster input: JPEG/JPG, PNG, TIFF/TIF, BMP, WebP, including grayscale and transparency.
- RAW input: ARW, CR2, CR3, NEF, RAF and DNG **when LibRaw supports that camera/file**.
  Browsing prefers embedded JPEG/bitmap previews; detailed analysis/export demosaics a
  rendered RGB image. The analyzed representation is labeled.
- Photo output: JPEG, PNG, TIFF, WebP, always **8-bit sRGB**. Configure JPEG/WebP quality,
  resize by width/height/percentage/maximum dimension, filename suffix, metadata policy,
  additional EXIF fields to remove, and text/image watermarks.
- Metadata: JSON/CSV/TXT. Numerical analysis: JSON/CSV. Palette: JSON/CSV.
- Reports: self-contained HTML with preview, histogram, metadata, palette and detail map;
  raster PDF with preview, histogram, measurements, notes and limitations. Contact sheets
  support multi-page PDF or numbered PNG/JPEG pages.

Exports protect originals, refuse unexpected collisions and publish complete files atomically.
Cancellation retains completed outputs. Source renames/moves require confirmation. Moves
exclusively create and verify the destination before removing the old path. A permanent-delete
feature and filesystem undo journal are not implemented.

Metadata is removed by default. Preserving GPS requires confirmation. HTML/PDF reports omit
GPS/source paths, while numerical JSON includes available metadata and local paths: inspect it
before sharing. Exported reports include private notes. Arbitrary maker notes, XMP/IPTC and RAW
EXIF unreadable by Pillow are not round-tripped. Clearing caches never removes source files.

## Scientific limits and remaining work

[ALGORITHMS.md](docs/ALGORITHMS.md) documents every formula, threshold, quality weight,
color conversion, confidence heuristic and experimental procedure. The technical score is
a configurable review aid, not artistic quality. Dark/bright scenes and smooth subjects
can intentionally trigger suggestions. Noise estimates may be unavailable or confuse fine
stochastic texture with noise; confidence is not a calibrated probability.

Incomplete or experimental capabilities are explicit:

- Sensor-linear RAW noise/dynamic range, high-bit-depth/wide-gamut editing and alpha-preserving
  export are not implemented. Tagged profiles are converted when readable; alpha composites
  over gray. Floating/high-bit-depth sources are reduced to display code values.
- Calibrated checkerboard distortion, reliable motion-versus-defocus classification,
  automatic image registration, and a vectorscope are not implemented.
- Vignetting requires an evenly illuminated uniform target. Fringing is an experimental
  candidate overlay. Aperture/ISO/lens relationships require controlled conditions and
  do not establish causation across unrelated scenes.
- Filesystem watching, discovery of moved files outside imported roots, hierarchical
  collections and paginated very-large-library views remain on the roadmap.
- Editing and comparison ROIs use scaled previews. Export and Analyze ROIs use full sources.
  Spatial filter radii remain pixel based, so sharpening/smoothing can look different at export
  resolution. Default standardized and full-resolution measurements should not be mixed casually.
- Cancellation occurs between files/stages; a native decode/filter already running cannot be
  interrupted safely. All row metadata is in memory, while decoded images/icons are bounded.
  No performance benchmarks are claimed.
- Real RAW validation covers a Canon CR2 fixture, not every listed camera/format.
  Non-Windows native interaction and packaged releases have not been tested.

## Architecture and local storage

```text
main.py                    source entry point
lenslab/app.py             Qt startup, CLI, logging, smoke verification
lenslab/config.py          persisted settings and platform directories
lenslab/core/              image/RAW/EXIF I/O, atomic files, cache, worker pool
lenslab/analysis/          independent numerical measurements and diagnostics
lenslab/library/           SQLite schema, repository, models, background scanner
lenslab/editing/           adjustment recipes and bounded undo/redo
lenslab/services/          caching, exports, batches, duplicates, statistics, reports
lenslab/ui/views/          seven native workspaces
lenslab/ui/widgets/        viewer, lazy photo model/delegate, inspector
lenslab/ui/controllers/    workflow/output/experiment coordination
lenslab/ui/dialogs/        filters, export, full-screen, duplicate review
tests/                     synthetic, persistence, safety, adapter and GUI tests
```

Qt workers handle scanning, decoding, thumbnails, analysis and batches. Main-thread callbacks
update widgets; generation guards discard obsolete results. SQLite uses WAL, foreign keys,
parameterized queries and a connection per transaction. Cache keys account for source path,
size, nanosecond mtime, settings and algorithm version. Disk thumbnails have a size budget and
the in-memory icon cache is bounded. Edit recipes are separate from originals.

Platformdirs selects user-writable data/cache directories, normally `%LOCALAPPDATA%\LensLab`
on Windows. The default library, settings and rotating logs live there. `LENSLAB_HOME` overrides
the data root and places its cache underneath it for isolated/portable testing. Back up a
library with the app closed; retain SQLite WAL files if another connection is active.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| Ctrl+O / Ctrl+Shift+O | Import files / folder |
| Ctrl+F / Ctrl+A | Search / select all |
| Left / Right | Previous / next photo |
| Space / Escape | Full-screen preview / close it |
| F / Z | Fit / toggle 100% |
| 0–5 | Rating |
| P / X | Accept / reject |
| C / H | Compare / histogram |
| Ctrl+Z / Ctrl+Shift+Z | Undo / redo adjustment |
| Ctrl+E | Export copies |

Photo shortcuts are disabled inside text/spin/combo inputs, preserving native text editing.
Help → Keyboard shortcuts also lists them inside the app.

## Testing and verification

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q --cov --cov-report=term-missing
```

The verified suite currently passes **207 tests with 98.27% core coverage**. Coverage is
enforced at 85% over numerical, image I/O, editing, library, service and configuration modules;
GUI code has separate pytest-qt workflow tests. Tests generate gradients, checkerboards,
clipping, blur/noise and vignetting, and verify meaningful responses, EXIF/GPS, persistence,
filters, duplicate indexing, source safety, cache invalidation, batch failures/cancellation,
metadata policies, reports and GUI outputs. [VALIDATION.md](docs/VALIDATION.md) records the
environment, source/package smoke checks, real RAW validation and limitations.

```powershell
$env:LENSLAB_HOME = "$PWD\.runtime\smoke"
$env:QT_QPA_PLATFORM = 'offscreen' # omit for native Windows platform verification
.\.venv\Scripts\python.exe main.py --smoke-test
```

The smoke mode opens the real window, waits for queued work, and analyzes the first imported
photo when present. `scripts/capture_screenshots.py` creates labeled test targets and captures
actual Qt widgets. Normal startup creates your own empty library. The lock file is the tested
Windows/Python 3.12 environment, including development packages; portable installation uses
the general requirement ranges.

## Packaging

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

Or run the build steps directly after installing development requirements:

```powershell
.\.venv\Scripts\python.exe scripts\create_icon.py
.\.venv\Scripts\python.exe scripts\collect_licenses.py
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm LensLab.spec
```

The result is `dist\LensLab\LensLab.exe` plus `_internal`. Build on the target OS; PyInstaller
does not cross-compile. Assets, Qt plugins, RAW libraries and installed dependency notices
are collected. Unused Qt WebEngine/PDF modules are excluded. Optional PyQtGraph OpenGL and
SciPy hidden-import warnings can appear; validate the actual executable, not just the build
exit code. Single-file packaging and code signing are not configured.

Original code uses [MIT](LICENSE). Dependencies retain their own terms; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), particularly Qt/LibRaw LGPL distribution
obligations. No third-party photographs or Windows fonts are bundled. The prior short README
is preserved in [docs/ORIGINAL_README.md](docs/ORIGINAL_README.md); pre-existing source-file
deletions were left alone. [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) tracks the work
and explicitly deferred features.
