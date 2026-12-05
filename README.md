![LensLab. A private desktop studio for photography. Illustrated with a lens aperture.](docs/readme-masthead.svg)

[Workspaces](#workflow) · [Install](#install) · [Export](#export) · [Toolkit](#technical-reference)

## 01 / About

Organize your library, measure exposure and sharpness, compare frames, and make
non-destructive edits. Your originals stay where they are. Everything runs locally,
with no account, API key, or network connection required at runtime.

<a name="workflow"></a>

## 02 / Workspaces

### 01 · Library

![LensLab Library workspace showing the photo grid and library sidebar](docs/screenshots/library.png)

Drop files or folders into LensLab to import them in place. Browse a grid or details
view with adjustable thumbnails and a filmstrip. Search filenames, tags, notes, and
metadata. Filter by date, camera, lens, album, rating, ISO, focal length, file type,
or detected issue. Rate, favorite, or flag a selection in bulk. Add tags and private
notes to the current photo, and group photos in virtual albums from the Photo menu.

Use **Refresh sources** after moving or changing files outside the app. It discovers
new files, flags missing originals, and recognizes byte-identical moves within known
roots. Explicit relinking verifies SHA-256 before carrying over your organization.

### 02 · Analyze & compare

![LensLab Analyze workspace showing a generated mountain scene, RGB histogram, and technical measurements](docs/screenshots/analysis.png)

*Generated test target.*

Read RGB, luminance, hue, and saturation histograms on linear or logarithmic scales.
Inspect clipping, zebras, false color, focus peaking, detail and noise maps, and
experimental fringing. Hover to sample RGB or HEX. Click the status sample or a
palette swatch to copy HEX.

Drag a region of interest (ROI) to measure a full-source crop. Reselect the photo or
choose **Analyze selection** to restore global measurements. Analysis uses standardized
previews by default, with an optional full-resolution pass that uses more memory.

Compare up to four photos with synchronized zoom and pan, matching regions of interest,
and a metadata and measurements table. View a single photo before and after editing.
Split, overlay, difference, and SSIM comparisons require alignment confirmation.
Composite views require compatible aspect ratios. Side-by-side views preserve each
photo’s shape.

### 03 · Edit & review

![LensLab Edit workspace showing a photo preview and non-destructive adjustment controls](docs/screenshots/editing.png)

Adjust exposure, tones, color, and detail with individual resets, undo and redo, and
saved presets you can apply to multiple photos. To crop, enable **Select crop on
original**, drag a region, then choose **Apply crop**. Rotation and flips are saved
with the edit recipe. Export renders from the full source.

Use **Tools** to review exact and perceptual duplicates, group bursts, convert files,
preview renames, move selected photos to a review folder, and extract crops, channels,
or RAW previews. You choose which photos to keep or move.

Use **Statistics** to explore filtered distributions, settings usage, storage, and
relationships such as aperture versus detail or ISO versus noise. Export charts as
PNG and the underlying data as CSV.

<details>
<summary>Viewer, settings, and keyboard shortcuts</summary>

The viewer supports EXIF orientation, full-source loading on demand, preset zoom,
drag-to-pan, preview rotation, and thirds, golden-ratio, grid, and crosshair guides.
Double-click to zoom. Settings cover themes, accents, folders, cache limits, analysis
thresholds, grid and palette sizes, RAW preview preferences, coordinate units, and
export quality. LensLab remembers the last library, window size, panel widths, and
sidebar preference.

| Keys | Action |
| --- | --- |
| `Ctrl+O` / `Ctrl+Shift+O` | Import files / folder |
| `Ctrl+F` / `Ctrl+A` | Search / select all |
| `←` / `→` | Previous / next photo |
| `Space` / `Esc` | Open / close full-screen preview |
| `F` / `Z` | Fit / toggle 100% zoom |
| `0`–`5` | Set rating |
| `P` / `X` | Accept / reject |
| `C` / `H` | Compare / histogram |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Undo / redo adjustment |
| `Ctrl+E` | Export copies |

Photo shortcuts are disabled in text fields, spin boxes, and combo boxes. Find the
list in the app under **Help → Keyboard shortcuts**.

</details>

<a name="install"></a>

## 03 / Install

Use 64-bit **Python 3.11 or newer**. Windows 11 with Python 3.12 is the verified setup.
Run these commands from the repository root.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

After setup, you can double-click `Start-LensLab.bat`. If you have a built Windows
distribution, run `dist\LensLab\LensLab.exe` and keep its directory together.
The packaged app runs without a separate Python installation.

<details>
<summary>Launch options and macOS/Linux setup</summary>

Open a specific library and import a folder at launch. The library and import paths
are both optional.

```powershell
.\.venv\Scripts\python.exe main.py --library "D:\Photos\portfolio.sqlite" "D:\Photos\Session"
```

On macOS or Linux, use the virtual environment’s Python directly. Native interaction
and packaging on these platforms are unverified. Linux may require Qt/XCB system libraries.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

</details>

<a name="export"></a>

## 04 / Export

| Media | Formats and options |
| --- | --- |
| Import | JPEG, PNG, TIFF, BMP, and WebP, including grayscale and transparency. RAW support for ARW, CR2, CR3, NEF, RAF, and DNG depends on LibRaw support for the camera and file. |
| Photos | JPEG, PNG, TIFF, and WebP in 8-bit sRGB. Set quality for JPEG/WebP, resize by width, height, percentage, or maximum dimension, and add a filename suffix or text/image watermark. |
| Data | Metadata in JSON, CSV, or TXT. Measurements and palettes in JSON or CSV. |
| Reports | Self-contained HTML with preview, histogram, metadata, palette, and detail map. Raster PDF with preview, histogram, measurements, notes, and limitations. |
| Contact sheets | Multipage PDF or numbered PNG/JPEG pages. |

RAW browsing prefers embedded previews. Detailed analysis and export demosaic the
source to rendered RGB, and the Analyze workspace labels the representation in use.

**Before sharing.** Photo exports strip metadata by default. You can choose what to
keep and remove specific EXIF fields. Keeping GPS requires confirmation. HTML and PDF
reports omit GPS and source paths and can include private notes. Numerical JSON
can contain local paths and metadata. Maker notes, XMP/IPTC, and RAW EXIF unreadable
by Pillow may be lost on export.

Exports protect originals, refuse unexpected filename collisions, and publish each
completed file atomically. Cancelling keeps files already exported. Source renames and
moves require confirmation. Moves create and verify the destination before removing the
old path. File operations have no filesystem undo journal or permanent-delete command.
Clearing caches leaves source files intact.

<a name="technical-reference"></a>

## 05 / Toolkit

`Python` `PySide6` `OpenCV` `NumPy` `SQLite`

[Measurements and algorithms](docs/ALGORITHMS.md) · [Validation record](docs/VALIDATION.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

<details>
<summary>Measurement limits</summary>

- The configurable technical score helps review exposure, detail, and noise. Metric
  tooltips explain how to interpret individual measurements. Intentional dark or bright
  scenes and smooth subjects can trigger suggestions. Noise estimates may be unavailable
  or mistake fine texture for noise. Confidence scores are heuristic.
- Vignetting needs an evenly lit uniform target. Fringing is an experimental overlay.
  Use controlled aperture, ISO, or focal-length series with consistent regions of
  interest to interpret differences. LensLab has no calibrated checkerboard distortion,
  reliable motion-versus-defocus classification, automatic registration, or vectorscope.
- Tagged color profiles are converted when readable. Alpha is composited over gray,
  and floating-point or high-bit-depth input is reduced to display code values.
  Sensor-linear RAW noise and dynamic range, wide-gamut or high-bit-depth editing,
  and alpha-preserving export are outside the current implementation.
- Editing and comparison use scaled previews. Export and Analyze ROIs use full sources.
  Sharpening and smoothing use pixel-based radii, so they can look different at export
  resolution. Compare analysis results measured at the same resolution.
- Library rows are held in memory, while decoded images and icons are bounded.
  Cancellation takes effect between files or stages. Filesystem watching, finding
  moved files outside imported roots, hierarchical collections, and pagination for
  very large libraries remain future work.

</details>

<details>
<summary>Architecture and local storage</summary>

LensLab is built with Python and PySide6, uses OpenCV and NumPy for local image
processing, and stores library data and edit recipes in SQLite. Runtime processing
requires no external AI models or paid services.

| Path | Responsibility |
| --- | --- |
| `main.py`, `lenslab/app.py`, `lenslab/config.py` | Entry point, Qt startup, CLI, logging, smoke verification, and settings |
| `lenslab/core/`, `lenslab/analysis/` | Image/RAW/EXIF I/O, atomic files, caching, workers, and numerical analysis |
| `lenslab/library/`, `lenslab/editing/` | SQLite schema and repository, background import, edit recipes, and bounded undo/redo |
| `lenslab/services/` | Analysis caching, exports, batches, duplicate detection, statistics, and reports |
| `lenslab/ui/`, `tests/` | Native views, widgets, controllers, dialogs, and test coverage across the app |

Qt workers handle scans, decoding, thumbnails, analysis, and batches. Main-thread
callbacks update widgets, and generation guards discard stale results. SQLite uses
WAL, foreign keys, parameterized queries, and a connection per transaction. Cache
keys include source path, size, nanosecond modification time, settings, and algorithm
version. Disk thumbnails and in-memory icons have their own limits.

The default library, settings, and rotating logs live in the platform’s user data
directory, normally `%LOCALAPPDATA%\LensLab` on Windows. Set `LENSLAB_HOME` to use a
different data root with its own cache. Back up the library with the app closed.
If another connection is active, retain the SQLite WAL files.

</details>

---

LensLab is distributed under the [MIT license](LICENSE). Dependencies retain their
own terms, including Qt and LibRaw LGPL obligations. The repository includes the
[original README](docs/ORIGINAL_README.md) for reference.
