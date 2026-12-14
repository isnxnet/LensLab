# Measurements and interpretation

This page covers the photographic Analyze, Compare, Tools and Edit workflows.
For the float32 Studio, Optical Lab, Sensor and Experiments workspaces see the
[measurement protocols](PROTOCOLS.md), also available under Help.

All analysis is local. Algorithms take NumPy arrays independently of Qt. Results include
algorithm version, actual analysis dimensions, original dimensions and representation.
The default maximum analysis dimension is 1600 pixels; smaller images are not enlarged.
Changing this dimension changes detail/noise measurements. Compare the same settings,
similar image dimensions, the same scene regions, and consistent processing.

## Image representation and color

Pillow applies EXIF orientation before display. Readable embedded ICC profiles are
converted through LittleCMS to sRGB; invalid profiles fall back to an RGB conversion.
Untyped RGB is treated as sRGB. Transparency is composited over RGB (128,128,128).
Grayscale is expanded to RGB. Single-channel 16-bit images are divided by 257 with no
per-image auto contrast; Pillow may already reduce multi-channel high-bit-depth TIFFs
when decoding. Floating-point images are clipped to display code range 0–255.
Standard recipe export writes an sRGB ICC profile and 8-bit channels. Studio
has a separate high-precision processing and rendering path.

rawpy reads ARW, CR2, CR3, NEF, RAF and DNG when supported by its installed LibRaw/camera
version. Browsing uses an embedded JPEG/bitmap when available, with camera or embedded
orientation and source dimensions. Detailed analysis/export uses demosaicing, camera
white balance, no auto brightening, sRGB primaries and an sRGB-like transfer curve
(`gamma=(2.4,12.92)`). Both representations are display referred. They do not expose
sensor-linear noise, full-well capacity or sensor dynamic range. RAW EXIF fields
unreadable by Pillow remain unavailable; no camera metadata is invented.

## Exposure

Display luminance is `Y = 0.2126 R + 0.7152 G + 0.0722 B` on **nonlinear display code
values**, 0–255. This is a useful histogram coordinate, not physical scene luminance.
Histograms contain 256 bins. Combined RGB counts all three channels, so its total is
three times the pixel count. Log mode plots `log(1 + count)`.

Default clipping thresholds are `Y <= 2` and `Y >= 253`; settings change both measurements
and overlays. Per-channel clipping is measured independently. Near-black and near-white
use `Y <= 10` and `Y >= 245`. Percentiles are 1,5,25,50,75,95,99. Tonal spread is P99−P01
in code units, **not camera dynamic range**. RMS contrast is `std(Y)/255`.

Dark subjects, silhouettes, bright backgrounds and specular highlights can intentionally
trigger these thresholds. There is no automatic under/overexposure verdict.

## Detail and focus

- Laplacian variance: variance of the 3×3/default OpenCV discrete Laplacian on float Y.
- Tenengrad: mean of squared 3×3 Sobel X/Y gradients, `mean(Gx² + Gy²)`.
- Edge density: fraction of pixels selected by Canny, thresholds 50 and 150.
- Local contrast: standard deviation of `Y − GaussianBlur(Y, sigma=3)`.
- Frequency detail: demeaned, Hann-windowed image, at most 512 px per dimension; FFT
  energy outside normalized radius 0.15 divided by total spectral energy.
- Center detail: Laplacian variance in the center half-width/half-height region.
- Corners: four quarter-width/quarter-height patches. Uniformity is the smaller divided
  by the larger of center and mean-corner detail.
- Regional map: configurable 2–16 divisions per axis; each cell reports Laplacian variance.
  Focus peaking marks gradient magnitudes above max(30, the 92nd percentile).

Noise, sharpening halos, resolution and naturally textured scenes increase these values.
Smooth sky can score low even when perfectly focused. A single score does not establish
focus or identify the cause of blur. Motion-versus-defocus classification is deferred.
Heatmap colors are scaled within each image, so compare numerical values across images.

## Noise estimate and confidence

Partition the image into up to 32×32 patches and discard a two-pixel border. Reject
patches whose mean Y is not strictly between 5 and 250, or whose smoothed Sobel gradient
90th percentile is at least 2.5 code units. Smoothing uses Gaussian sigma 2; gradients
are divided by 8. On accepted patches, estimate diagonal-Haar residual noise using
`[[1,-1],[-1,1]]/2`, whose squared coefficients sum to one. The robust sigma estimate is
`median(abs(residual − median(residual))) / 0.67448975`. Aggregate patch estimates with
their median. Chroma sigma averages Cr and Cb estimates from OpenCV YCrCb.

Confidence is:

```
min(1, patch_count/12)
* min(1, patch_count/max(total_patches*0.2, 1))
* 1/(1 + std(patch_estimates)/max(median_sigma,1))
```

Below the configurable threshold (default 0.15), or without suitable patches, sigma/SNR
are unavailable. Noise maps darken excluded regions. SNR, when sigma > 0.05, is
`20 log10(mean accepted-patch Y / sigma)`. It is a processed-image estimate, not a
camera sensor specification. Fine stochastic texture can pass flatness tests; JPEG
compression, resampling and denoising also affect results. Confidence is a heuristic
evidence indicator, not a calibrated probability of correctness.

## Color

A preview of at most 256×256 pixels is median-cut quantized to 3–12 palette colors.
Fractions reflect that preview. Hue has 36 bins weighted by HSV saturation; saturation
has 256 bins. Colorfulness uses the Hasler/Süsstrunk opponent-color form:
`sqrt(std(R−G)² + std((R+G)/2−B)²) + 0.3*sqrt(mean(R−G)² + mean((R+G)/2−B)²)`.
Warm hues are OpenCV H <35 or >165; cool hues are 75<H<140, weighted by saturation.
This visual balance does not recover calibrated illuminant color temperature.

## Optional technical review score

Each available component is clamped to 0–100:

| Component | Formula | Default weight |
| --- | --- | --- |
| Sharpness | `100*ln(1+LaplacianVariance)/ln(1001)` | 3 |
| Clipping | `100−2*(shadow_percent+highlight_percent)` | 2 |
| Noise | `100−6*estimated_luma_sigma` | 2 |
| Contrast | `100*(P99−P01)/180` | 1 |
| Resolution | `100*source_megapixels/12` | 1 |

The score is the weighted average of available enabled components, rounded to one
decimal. Missing noise is omitted and weights renormalized. Zero disables a component;
all weights zero disables the score. Low contrast and clipping are often intentional.
These formulas are workflow heuristics, not calibrated image-quality models.

Review suggestions trigger at highlight clipping >2%, shadow clipping >5%, Laplacian
variance <40, estimated sigma >5, resolution <2 MP, or center/corner uniformity <0.3
with center detail >40. Suggestions never assign ratings, reject photos or delete files.

## Similarity and controlled lens tests

Exact duplicates use streamed SHA-256 hashes. Import records size and nanosecond mtime;
refresh sources before duplicate review after editing files outside LensLab. Perceptual
duplicates use ImageHash's 64-bit pHash and a BK-tree Hamming-distance radius (default 6).
Groups are connected components; not every pair in a group must meet the threshold.
Simple/smooth scenes can collide, so visually inspect every group. Burst grouping also
requires capture timestamps within 3 seconds and adjacent pHash distance at most 12.
Suggestions rank analyzed group members by the configured score; unavailable scores
are not manufactured.

SSIM uses 11×11 Gaussian local statistics (sigma 1.5), C1=(.01*255)², C2=(.03*255)²,
on Y. Difference/SSIM require automatic or user-confirmed alignment and aspect ratios within 0.02;
the second preview is resized to the first, at most 1600 px. No automatic registration
or perspective correction is performed. Corresponding ROIs use normalized coordinates
in previews; Analyze ROIs instead load the full source before standardizing the crop.

Vignetting compares mean center (normalized radial distance <.15) and corners (>.85),
and ten radial annuli. Falloff is a **display-code percentage**, not exposure stops.
Use an evenly illuminated uniform target. The experimental fringing overlay marks
magenta/cyan pixels near Canny edges and can flag naturally colored subjects. It is
not a calibrated chromatic-aberration estimate. Optical Lab provides separate
checkerboard calibration and projected color displacement measurements.

## Editing, exports and reports

Exposure linearizes sRGB, multiplies by `2**stops`, clips and encodes back. Remaining
brightness/contrast, highlight/shadow masks, saturation/vibrance and gamma operate on
display-referred float32 values. Temperature/tint are simple channel multipliers, not
RAW white-balance calibration. Sharpening uses an unsharp mask. Noise reduction blends
Gaussian-smoothed Lab luminance/chroma; it is not texture-aware RAW denoising. Crop
coordinates refer to the oriented original before saved rotations/flips.

Interactive edits use at most a 1600 px preview with a 180 ms debounce and generation
guards. Full-resolution export repeats the same recipe but spatial filtering radii
remain in output pixels, so sharpening/denoising can look different at different scales.
Original files are never overwritten by export. Collision-safe atomic publication
prevents partial outputs. Batch cancellation preserves already completed outputs.
Renames/moves are explicit confirmed original-file operations. Completed moves/renames
remain applied after cancellation; there is no filesystem undo journal.

HTML reports embed preview, histogram, regional map, palette and readable EXIF, omitting
GPS and source paths. Private notes are included only because the user explicitly exports
that photo's report. PDF reports are raster pages with a preview, histogram, numerical
measurements, notes and limitations; they currently omit the HTML metadata table/palette
and map. JSON numerical exports include available metadata, which can contain GPS and
source paths; review before sharing. EXIF export preservation cannot retain arbitrary
maker notes, XMP/IPTC or metadata that Pillow cannot read.
